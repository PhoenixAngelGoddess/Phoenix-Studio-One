"""大肥鱼回复、语音与舞台调度。Copyright (c) 2026 git源宝."""
import asyncio
import itertools
import logging
import random
import re
import time

from brain import fill
from events import PLATFORMS, user_key
import phoenix_bridge

log = logging.getLogger("pipe")

TYPE_NAMES = {"enter": "进房", "follow": "关注", "danmaku": "弹幕", "gift": "礼物", "guard": "上舰",
              "superchat": "醒目留言", "like": "点赞", "manual": "手动"}
PRIORITY = {"manual": 0, "superchat": 0, "guard": 0, "gift": 1, "danmaku": 2, "follow": 2, "enter": 3, "like": 4}
_seq = itertools.count(1)


def describe(ev):
    name, kind = ev.get('name', ''), ev.get('type', '')
    if kind in ('danmaku', 'manual'):
        return '{}：{}'.format(name, ev.get('text', ''))
    if kind == 'gift':
        if ev.get('value_known') is False:
            amount = str(ev['coins']) + '抖币' if ev.get('coins') else '价值未知'
        else:
            amount = str(ev['value']) + '元' if ev.get('value') else '免费'
        return f"{name} 送出 {ev.get('gift', '')} ×{ev.get('num', 1)}（{amount}）"
    if kind == 'guard':
        return f"{name} 开通 {ev.get('guard', '舰长')} ×{ev.get('num', 1)}个月"
    if kind == 'superchat':
        return f"{name} 醒目留言 ¥{ev.get('price', 0)}：{ev.get('text', '')}"
    return name + ' ' + TYPE_NAMES.get(kind, kind)


class Pipeline:
    def __init__(self, app):
        from event_policy import Admission, EventWindows
        self.app = app
        self.admission, self.windows = Admission(), EventWindows()
        self.jobs, self.tasks = [], []
        self.merging = self.windows.pending
        self.last_seen = self.admission.cooldowns
        for name in ('has_job', 'skip_current', 'node_done'):
            setattr(self, name, asyncio.Event())
        self.synth_q, self.play_q = (asyncio.Queue(1) for _ in range(2))
        self.current = self.node_token = None
        self.paused = self.generating = self.synthesizing = False

    @property
    def cfg(self):
        return self.app.cfg

    def start(self):
        if any(not task.done() for task in self.tasks):
            return
        workers = {'events': self._ticker, 'reply': self._gen_worker,
                   'voice': self._synth_worker, 'stage': self._play_worker}
        self.tasks = [asyncio.create_task(worker(), name='dafeiyu-' + name) for name, worker in workers.items()]

    def skip(self):
        self.skip_current.set()
        self.node_done.set()
        self.app.player.skip()
        self.app.push("performance_stop", {})

    def track_nodes(self, action):
        self.node_token = None
        if not action or not action.get("nodes"):
            return action
        import uuid
        self.node_token = uuid.uuid4().hex
        self.node_done.clear()
        return dict(action, node_token=self.node_token)

    async def wait_nodes(self, action, started):
        elapsed = time.monotonic() - started
        limit = action["duration"]
        if any(not ws.closed for ws in self.app.stage_clients):
            limit += 8 + len(action["nodes"])
        try:
            await asyncio.wait_for(self.node_done.wait(), max(0, limit - elapsed))
        except asyncio.TimeoutError:
            pass
        finally:
            self.node_token = None

    async def wait_playback(self, seconds):
        try:
            await asyncio.wait_for(self.skip_current.wait(), seconds)
        except asyncio.TimeoutError:
            pass

    # ---------- 事件入口 ----------
    def _display_name(self, name):
        value = str(name or '').strip()
        options = self.cfg['filter']
        masked = not value or '*' in value or re.fullmatch('bili_[0-9]+', value)
        if masked and options.get('rename_default', True):
            value = '新朋友'
        return value[:max(1, int(options.get('name_max_len', 12))) ]

    def _reject(self, ev):
        return self.admission.check(ev, self.cfg)

    def match_fixed(self, text):
        from event_policy import fixed_reply
        return fixed_reply(text, self.cfg.get('fixed_replies', []))

    def detect_emotion(self, text):
        return ""

    def on_event(self, ev):
        event = dict(ev)
        event['raw_name'] = event.get('raw_name', event.get('name', ''))
        event['name'] = self._display_name(event['raw_name'])
        kind = event['type']
        source = event.get('platform', 'bilibili')
        if kind == 'danmaku':
            rule = self.match_fixed(event.get('text'))
            if rule is not None:
                event['fixed_rule'] = rule
        rejected = '已暂停' if self.paused else self._reject(event)
        self.app.push('event', dict(type=kind, tname=TYPE_NAMES.get(kind, kind), platform=source,
            platform_name=PLATFORMS.get(source, source), skip=rejected, test=bool(event.get('test')),
            desc=describe(event) + ('（命中固定回复）' if event.get('fixed_rule') else '')))
        if rejected:
            return
        self.app.idle.interrupt()
        if kind == 'danmaku' and self.cfg.get('music', {}).get('enabled', True):
            from music import song_query
            query = song_query(event.get('text', ''))
            if query:
                try:
                    self.app.music.enqueue(query, event)
                except ValueError as error:
                    self.app.push('log', dict(level='warn', msg=str(error)))
                return
        seconds = float(self.cfg['events'][kind].get('merge_window') or 0)
        if not self.windows.add(event, seconds):
            self._enqueue(event)

    def _flush_merge(self, key, m):
        self._enqueue(self.windows.finish(m, self.cfg))

    async def _ticker(self):
        while True:
            for batch in self.windows.due():
                self._enqueue(self.windows.finish(batch, self.cfg))
            await asyncio.sleep(.1)

    def _enqueue(self, ev, text=None):
        if not ev.get('idle_auto'):
            self.app.idle.interrupt()
        entry = dict(ev=dict(ev), id=next(_seq), text=text, type=ev['type'],
                     ts=time.time(), prio=PRIORITY.get(ev['type'], 3))
        self.jobs.append(entry)
        capacity = max(1, int(self.cfg['filter'].get('max_queue', 6)))
        while len(self.jobs) > capacity:
            index = max(range(len(self.jobs)), key=lambda i: (self.jobs[i]['prio'], -self.jobs[i]['ts']))
            removed = self.jobs.pop(index)
            self.app.push('log', dict(level='warn', msg='队列已满，丢弃：' + describe(removed['ev'])))
        self._push_queue()
        self.has_job.set()

    def say(self, text, emotion='', trigger_text=None):
        event = dict(type='manual', name='', text=text, emotion=emotion)
        event['trigger_text'] = text if trigger_text is None else trigger_text
        self._enqueue(event, text)

    def clear(self):
        self.jobs[:] = []
        self.windows.pending.clear()
        self.has_job.clear()
        self._push_queue()

    def _push_queue(self):
        labels = []
        for job in sorted(self.jobs, key=lambda item: (item['prio'], item['ts'])):
            body = (job['text'] or job['ev'].get('music_query', '')) if job['type'] == 'manual' else describe(job['ev'])
            labels.append('[' + TYPE_NAMES.get(job['type'], job['type']) + '] ' + body)
        self.app.push('queue', {'items': labels})

    # ---------- 工作线 ----------
    async def _gen_worker(self):
        while True:
            await self.has_job.wait()
            if not self.jobs:
                self.has_job.clear()
                continue
            self.jobs.sort(key=lambda item: (item['prio'], item['ts']))
            job = self.jobs.pop(0)
            if not self.jobs:
                self.has_job.clear()
            self._push_queue()
            self.generating = True
            try:
                item = await self._render_job(job)
                if item is not None:
                    await self.synth_q.put(item)
            except Exception as error:
                self.app.push('stage_hint_stop', {})
                self.app.push('log', dict(level='error', msg='生成回复失败：' + str(error)))
            finally:
                self.generating = False

    async def _render_job(self, job):
        event = job['ev']
        if event.get('music_query'):
            if event['music_epoch'] != self.app.music.epoch or not self.app.idle.valid(event):
                return None
            try:
                song = await self.app.idle.work(self.app.music.resolve(event['music_query']), event)
                if song is None or event['music_epoch'] != self.app.music.epoch:
                    return None
                item = {key: event.get(key) for key in ('music_epoch', 'idle_auto', 'idle_epoch')}
                item.update(id=job['id'], kind='music', song=song, requested_by=event.get('name', ''))
                if not self.app.idle.valid(item):
                    return None
                self.app.push('reply', dict(text=f"准备播放《{song['name']}》 {song['artist']}", src='网易云点歌',
                    platform=event.get('platform', ''), platform_name=PLATFORMS.get(event.get('platform'), '手动')))
                return item
            except Exception as error:
                self.app.music.error = str(error)
                self.app.music.push()
                raise
        budget = float(self.cfg['filter'].get('max_wait', 60)) * (3 if job['prio'] == 0 else 1)
        if time.time() - job['ts'] > budget:
            self.app.push('log', dict(level='warn', msg='等待超时，放弃：' + describe(event)))
            return None
        if not self.current and self.play_q.empty():
            hint = self.app.actions.match(self.cfg.get('actions', []), event.get('text', ''), commit=False)
            self.app.push('stage_hint', {'action': hint})
        rule = event.get('fixed_rule')
        emotion = event.get('emotion', '')
        if job['text'] is not None:
            text, source = job['text'], '手动'
        elif rule:
            choices = [line.strip() for line in rule['reply'].splitlines() if line.strip()]
            text, source = fill(random.choice(choices), event), '固定回复'
            emotion = rule.get('emotion', '')
        else:
            started = time.monotonic()
            text, source, emotion = await self.app.brain.reply(self.cfg, self.cfg['events'][job['type']], event)
            source = f'{source} {time.monotonic() - started:.1f}s'
        if not text:
            self.app.push('stage_hint_stop', {})
            return None
        item = dict(id=job['id'], type=job['type'], text=text, src=source, emotion=emotion,
                    platform=event.get('platform', ''), platform_name=PLATFORMS.get(event.get('platform'), '手动'),
                    desc='' if job['type'] == 'manual' else describe(event),
                    trigger_text=event.get('trigger_text', event.get('text', '')))
        self.app.push('reply', item)
        return item

    async def _synth_worker(self):
        while True:
            item = await self.synth_q.get()
            self.synthesizing = True
            try:
                if not self.app.idle.valid(item):
                    continue
                if item.get('kind') == 'music':
                    if item['music_epoch'] != self.app.music.epoch:
                        continue
                    result = await self.app.idle.work(self.app.music.prepare(item['song']), item)
                    if result is None or item['music_epoch'] != self.app.music.epoch or not self.app.idle.valid(item):
                        continue
                    item['pcm'], item['sr'] = result
                else:
                    action = self.app.actions.choose(self.cfg.get('actions', []), item.get('trigger_text', ''), item['text'], item.get('type', ''))
                    item['action'] = action
                    item['pcm'] = None
                    if self.cfg['tts'].get('enabled', True) and not (action and action.get('audio')):
                        started = time.monotonic()
                        try:
                            item['pcm'], item['sr'] = await self.app.engine.synth(self.cfg['tts'], item['text'])
                            item['synth_s'] = round(time.monotonic() - started, 1)
                            # Phoenix：把语音转成口型时间轴，供凤凰女神舞台跟随
                            item['mouth'] = phoenix_bridge.pcm_levels(item['pcm'], item['sr'])
                        except Exception as error:
                            self.app.push('log', dict(level='error', msg='语音合成失败：' + str(error)))
                await self.play_q.put(item)
            except Exception as error:
                if item.get('kind') == 'music':
                    self.app.music.error = str(error)
                    self.app.music.push()
                self.app.push('log', dict(level='error', msg=str(error)))
            finally:
                self.synthesizing = False
                self.synth_q.task_done()

    async def _play_worker(self):
        loop = asyncio.get_running_loop()
        while True:
            item = await self.play_q.get()
            if not self.app.idle.valid(item):continue
            if item.get('kind')=='idle_action':
                self.current=item;self.skip_current.clear()
                try:
                    await self.app.prepare_stage(item['action'])
                    if not self.app.idle.valid(item) or self.skip_current.is_set():continue
                    action = self.track_nodes(item['action'])
                    started = time.monotonic()
                    self.app.push('custom_action',{'action':action,'idle_auto':True})
                    if action.get('nodes'):
                        await self.wait_nodes(action, started)
                    else:
                        await self.wait_playback(min(float(item['action'].get('duration') or 5),float(item['action']['max_seconds'])))
                except Exception as exc:
                    self.app.idle.last_error='待机动作播放失败，请检查动作视频'
                    self.app.push('log',{'level':'error','msg':self.app.idle.last_error})
                finally:
                    self.current=None;self.app.push('performance_stop',{})
                continue
            if item.get('kind')=='music':
                if item['music_epoch']!=self.app.music.epoch:continue
                self.current=item;self.skip_current.clear()
                try:await self.app.music.play(item)
                except Exception as exc:
                    self.app.music.error='歌曲播放失败，请检查音频输出设备';self.app.music.push()
                    self.app.push('log',{'level':'error','msg':self.app.music.error})
                finally:self.current=None
                continue
            self.current = item
            self.skip_current.clear()
            pcm = item.get("pcm")
            action = item.get("action")
            try:
                await self.app.prepare_stage(action)
                if self.skip_current.is_set():
                    continue
                action = self.track_nodes(action)
                started = time.monotonic()
                await self.app.start_speech({"text": item["text"], "id": item["id"], "synth_s": item.get("synth_s"),
                                    "platform": item.get("platform", ""), "platform_name": item.get("platform_name", ""),
                                    "action": action, "audio_available": pcm is not None,
                                    "dur": round(len(pcm) / item["sr"], 2) if pcm is not None else None})
                if self.skip_current.is_set():continue
                if item.get("pcm") is not None:
                    # Phoenix：语音开始前推口型时间轴，与本地播放同步
                    self.app.push("phoenix_speech", phoenix_bridge.speech_payload(item))
                    a = self.cfg["audio"]
                    await loop.run_in_executor(None, self.app.player.play_blocking, item["pcm"], item["sr"],
                                               a.get("device", ""), float(a.get("volume", 80)),self.skip_current)
                elif action and action.get("nodes"):
                    pass  # The stage acknowledges the final node below.
                elif action and action.get("audio"):
                    await self.wait_playback(min(float(action.get("duration") or action.get("max_seconds", 30)), float(action.get("max_seconds", 30))))
                else:
                    await self.wait_playback(min(8, 1 + len(item["text"]) * 0.2))
                if action and action.get("nodes") and not self.skip_current.is_set():
                    await self.wait_nodes(action, started)
            except Exception as e:
                self.app.push("log", {"level": "error", "msg": f"播放失败：{e}"})
            finally:
                self.current = None
                self.app.push("speak_end", {"id": item["id"]})
