"""Phoenix Studio One 本地应用入口。

基于「大肥鱼直播室」（https://github.com/gityuanbao/big-fat-fish-live-room ，MIT，
Copyright (c) 2026 git源宝）二次开发，保留原版权声明。
二次开发部分：Copyright (c) 2026 Phoenix Studio.
"""
import asyncio
import collections
import ctypes
import json
import logging
import os
import sys
import time
import uuid

from aiohttp import web, WSMsgType
from app_runtime import EventHub, InterfaceLog, local_requests, find_edge, open_ui, port_in_use

APP_NAME = "Phoenix Studio One"
APP_VERSION = "1.1.0"
UPSTREAM_VERSION = "0.7.2"

import config
import obs
from bili import BiliLive, QrLogin
from douyin import DouyinLive, room_url
from events import EventDeduper, PLATFORMS, PLATFORM_READY
import webchat
from brain import Brain
from music import Music, register_music_routes
from chat_api import PRESETS as AI_PRESETS, validate as validate_ai, settings as ai_settings
from action_library import ActionLibrary, validate_library
from speech_api import validate as validate_speech, merge_settings as speech_settings
from studio_api import register_studio_routes
from pipeline import Pipeline
from tts import SpeechEngine, Player

def configure_logging():
    from pathlib import Path
    from logging.handlers import RotatingFileHandler
    Path(config.LOG_DIR).mkdir(parents=True, exist_ok=True)
    sink = RotatingFileHandler(Path(config.LOG_DIR) / 'app.log', maxBytes=4 * 1024 * 1024,
                               backupCount=3, encoding='utf-8')
    logging.basicConfig(level=logging.INFO, handlers=[sink, logging.StreamHandler()],
                        format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    logging.getLogger('aiohttp.access').setLevel(logging.WARNING)


log = logging.getLogger('app')


def platform_settings(cfg, platform):
    """12 个网页平台共用一份配置：是否启用 + 直播间号。"""
    entry = cfg.setdefault("platforms", {}).setdefault(platform, {})
    entry.setdefault("enabled", False)
    entry.setdefault("room_id", "")
    return entry


class App:
    def __init__(self):
        from idle_performance import IdlePerformance
        self.cfg, self.loop = config.load(), None
        self.tasks, self.connection_tasks = [], set()
        self.ws, self.history = set(), collections.deque(maxlen=300)
        self.status, self.stage_clients, self.stage_waiters = {}, {}, {}
        self.stage_drag = self.stage_drag_owner = None
        self.hub = EventHub(self)
        self.brain, self.simulator_brain = (Brain(reuse_connections=True) for _ in range(2))
        self.actions, self.simulator_actions = (ActionLibrary() for _ in range(2))
        self.engine, self.player = SpeechEngine(reuse_connections=True), Player()
        self.obs, self.qr = obs.ObsController(), QrLogin()
        notify = lambda message: self.push('log', dict(msg=message, level='info'))
        self.bili, self.douyin = BiliLive(self.on_event, notify), DouyinLive(self.on_event, notify)
        self.douyin.on_room = self.remember_douyin_room
        self.web = webchat.WebChatHub(self.on_event, self.push)
        self.live_stats = {platform: dict(received=0, danmaku=0, last_event=0, last_danmaku=0) for platform in PLATFORMS}
        self.connection_locks = {platform: asyncio.Lock() for platform in PLATFORMS}
        self.deduper, self.pipe = EventDeduper(), Pipeline(self)
        self.music, self.idle = Music(self), IdlePerformance(self)
        self.ui_logger = InterfaceLog(self)
        logging.getLogger().addHandler(self.ui_logger)

    # ---------- 推送到界面 ----------
    def push(self, kind, data):
        self.hub.publish(kind, data)

    async def prepare_stage(self, action=None):
        await self.stage_barrier('stage_prepare', {'action':action}, 30 if self.cfg.get('stage',{}).get('gait_manifest') else 9)

    async def start_speech(self, payload):
        # The stage acknowledges its first decoded action frame before sound starts.
        await self.stage_barrier('speak', payload, 1.2)

    async def stage_barrier(self, kind, payload, timeout):
        clients={ws for ws,preview in self.stage_clients.items() if not preview and not ws.closed}
        if not clients:clients={ws for ws in self.stage_clients if not ws.closed}
        if not clients:
            if kind=='speak':self.push(kind,payload)
            return
        token=uuid.uuid4().hex
        ready=asyncio.get_running_loop().create_future()
        self.stage_waiters[token]=(ready,clients)
        self.push(kind,dict(payload,token=token))
        try:await asyncio.wait_for(ready,timeout)
        except asyncio.TimeoutError:pass
        finally:self.stage_waiters.pop(token,None)

    def on_event(self, ev):
        ev = dict(ev)
        ev.setdefault("platform", "bilibili")
        ev["platform_name"] = PLATFORMS.get(ev["platform"], ev["platform"])
        if ev["platform"] == "douyin" and ev["type"] in ("guard", "superchat"):
            return
        if not self.deduper.accept(ev):
            return
        if not ev.get('test') and ev['platform'] in self.live_stats:
            stats=self.live_stats[ev['platform']]
            stats['received']+=1;stats['last_event']=time.time()
            if ev.get('type')=='danmaku':stats['danmaku']+=1;stats['last_danmaku']=time.time()
        self.pipe.on_event(ev)

    def remember_douyin_room(self, room):
        self.cfg['douyin'].update(room_id=room,enabled=True)
        config.save(self.cfg)
        self.push('live_room',{'platform':'douyin','room_id':room})

    def connection_status(self):
        bili = ("已连接 " + str(self.bili.room_id)) if self.bili.connected else ("连接中…" if self.bili.client else "未连接")
        status = {"bilibili": {**self.live_stats['bilibili'],"state": bili, "connected": self.bili.connected, "room_id": self.bili.room_id},
                "douyin": {"state": self.douyin.state, "connected": self.douyin.connected,
                           "room_id": self.douyin.room_id, "frames": self.douyin.frames,
                           **self.live_stats['douyin'],"last_message": self.douyin.last_message,
                           "login_state":self.douyin.login_state,"transport_open":bool(self.douyin._sockets)}}
        status.update(self.web.status())
        # Reserved platforms: the slot exists so adapters can land without touching the UI contract.
        for name in PLATFORMS:
            if name not in status:
                status[name] = {**self.live_stats[name], "state": "预留 · 未接入", "connected": False,
                                "room_id": "", "reserved": True}
        return status

    def schedule_connect(self, platform=None):
        task = asyncio.create_task(self.connect(platform))
        self.connection_tasks.add(task)
        task.add_done_callback(self.connection_tasks.discard)

    # ---------- 后台任务 ----------
    async def status_loop(self):
        while True:
            settings = self.cfg['tts']
            ready = await self.engine.alive(settings)
            voice = '待配置'
            if not settings.get('enabled', True):
                voice = '已关闭'
            elif self.engine.lock.locked():
                voice = '合成中'
            elif ready:
                voice = 'API 已配置' if self.engine.backend(settings) == 'api' else '本地备用已就绪'
            connections = self.connection_status()
            chat = self.cfg['ai']
            self.status = dict(platforms=connections, bili=connections['bilibili']['state'],
                login=self.bili.login_name or '未登录', ai='API · ' + str(chat.get('openai_model', '')),
                ai_configured=all(chat.get(key) for key in ('openai_key', 'openai_base', 'openai_model')),
                ai_busy=self.brain.openai.lock.locked(), ai_error=self.brain.openai.last_error,
                engine=voice, speech_error=self.engine.api.last_error, obs=self.obs_status(),
                queue=len(self.pipe.jobs), paused=self.pipe.paused, speaking=self.pipe.current is not None,
                music=self.music.public_state(), idle_performance=self.idle.state())
            self.push('status', {'status': self.status})
            await asyncio.sleep(2)

    async def startup(self):
        self.loop = asyncio.get_running_loop()
        self.pipe.start()
        def schedule(operation, name):
            task = asyncio.create_task(operation, name='phoenix-' + name)
            self.tasks.append(task)
            return task
        schedule(self.status_loop(), 'status')
        schedule(self.idle.run(), 'idle')
        for index, brain in enumerate((self.brain, self.simulator_brain)):
            schedule(brain.warm(self.cfg), 'warm-chat-' + str(index))
        schedule(self.engine.warm(self.cfg['tts']), 'warm-voice')
        if self.cfg.get('music', {}).get('cookie'):
            schedule(self.music.check_login(), 'music-login')
        voice = self.cfg['tts']
        if voice.get('enabled') and voice.get('backend') == 'piper':
            schedule(self.engine.start(voice, lambda message: self.push('log', dict(level='info', msg=message))), 'piper')
        if self.cfg.get('obs', {}).get('auto_connect'):
            detected = obs.detect_obs()
            if detected.get('server_enabled') and detected.get('listening'):
                schedule(self.obs_connect(), 'obs-connect')
        if self.cfg.get('auto_connect'):
            self.schedule_connect()

    def obs_status(self):
        status = obs.detect_obs()
        status.update(self.obs.stream_status())
        return status

    async def obs_connect(self):
        try:
            version = await asyncio.to_thread(self.obs.connect, self.cfg.get("obs", {}))
            self.push("log", {"level": "info", "msg": f"OBS WebSocket 已连接（{version}）"})
            if self.cfg.get("obs", {}).get("auto_setup"):
                await self.obs_setup()
            return True
        except Exception as exc:
            self.obs.last_error = str(exc).splitlines()[0][:180]
            self.push("log", {"level": "warn", "msg": f"OBS 未连接：{str(exc).splitlines()[0][:220]}"})
            return False

    async def obs_setup(self):
        base = f"http://127.0.0.1:{int(self.cfg.get('web_port', 8787))}"
        return await asyncio.to_thread(self.obs.ensure_stage, self.cfg["stage"].get("scene", "凤凰女神直播间"), base + f"/stage?v={APP_VERSION}")

    async def connect(self, platform=None):
        selected = [platform] if platform else list(PLATFORM_READY)
        for source in selected:
            if source not in PLATFORM_READY:
                self.push("log", {"level": "info", "msg": f"{PLATFORMS.get(source, source)}为预留接口，暂未接入弹幕接收"})
                continue
            async with self.connection_locks[source]:
                try:
                    if source == "bilibili":
                        if not self.cfg.get("listen_bilibili") or not self.cfg.get("room_id"):
                            await self.bili.stop()
                            continue
                        await self.bili.start(self.cfg["room_id"], self.cfg.get("bili_cookie", ""))
                    elif source == "douyin":
                        settings = self.cfg["douyin"]
                        if not settings.get("enabled") or not settings.get("room_id"):
                            await self.douyin.stop()
                            continue
                        await self.douyin.start(settings)
                    else:
                        settings = platform_settings(self.cfg, source)
                        if not settings.get("enabled") or not settings.get("room_id"):
                            await self.web.stop(source)
                            continue
                        await self.web.start(source, settings["room_id"])
                except Exception as e:
                    self.push("log", {"level": "error", "msg": f"{PLATFORMS[source]}连接失败：{e}"})

    async def disconnect(self, platform=None):
        for source in ([platform] if platform else PLATFORM_READY):
            if source not in PLATFORM_READY:
                continue
            if source in self.web.chats:
                await self.web.stop(source)
                continue
            async with self.connection_locks[source]:
                await (self.bili.stop() if source == "bilibili" else self.douyin.stop())

    async def shutdown(self):
        from app_runtime import stop_services
        await stop_services(self)


# ---------- HTTP ----------
def build_web(app: App):
    routes = web.RouteTableDef()


    def ok(**kw):
        return web.json_response({"ok": True, **kw})

    def page(name):
        return web.FileResponse(os.path.join(config.WEB_DIR, name), headers={"Cache-Control": "no-cache"})

    async def persist_bili_login(credential):
        app.cfg['bili_cookie'] = credential
        config.save(app.cfg)
        app.schedule_connect(platform='bilibili')

    @routes.get('/api/identity')
    async def identity(_):
        return ok(application='phoenix-studio-one', version=APP_VERSION,
                  product='Phoenix Studio One', owner='Phoenix Studio',
                  upstream=f"大肥鱼直播室 v{UPSTREAM_VERSION}（MIT, git源宝）")

    @routes.get("/")
    async def index(_):
        return page("studio.html")

    @routes.get("/stage")
    async def stage_page(_):
        return page("stage.html")

    @routes.get("/stage-control")
    async def stage_control_page(_):
        raise web.HTTPFound("/#live")

    # 凤凰女神舞台：默认首页画面，与大肥鱼共用同一套 WebSocket 事件
    @routes.get("/phoenix")
    async def phoenix_page(_):
        return page("phoenix/stage-phoenix.html")

    # ---------- 本地语音输入（ASR） ----------
    @routes.get("/api/voice/status")
    async def voice_status(_):
        import voice_input
        return ok(**voice_input.status(app.cfg.get("voice", {})))

    @routes.post("/api/voice/listen")
    async def voice_listen(request):
        import voice_input
        body = await request.json() if request.can_read_body else {}
        text = await voice_input.listen(app.cfg.get("voice", {}), body.get("seconds"))
        if not text:
            return web.json_response({"ok": False, "error": "没有识别到内容，请靠近麦克风再说一次"}, status=200)
        return ok(text=text)

    @routes.post("/api/voice/say")
    async def voice_say(request):
        """说一句话 → 本机转写 → 本地模型生成回复 → 合成语音并驱动舞台口型。"""
        import voice_input
        body = await request.json() if request.can_read_body else {}
        text = await voice_input.listen(app.cfg.get("voice", {}), body.get("seconds"))
        if not text:
            return web.json_response({"ok": False, "error": "没有识别到内容"}, status=200)
        answer, mood = await app.brain.ai(app.cfg, text)
        app.pipe.say(answer, emotion=mood, trigger_text=text)
        return ok(heard=text, text=answer, emotion=mood)

    @routes.post("/api/stage/action")
    async def stage_action(request):
        data = await request.json()
        action = data.get("action", "idle")
        if action not in ("idle", "talk", "demo"):
            return web.json_response({"ok": False, "error": "不支持的动作"}, status=400)
        app.push("stage_action", {"action": action})
        return ok()

    @routes.post("/api/stage/obs")
    async def stage_obs(_):
        if app.obs.client is None and not await app.obs_connect():
            return web.json_response({"ok": False, "error": app.obs.last_error or "请先打开 OBS 并连接"})
        try:
            base = f"http://127.0.0.1:{int(app.cfg.get('web_port', 8787))}"
            scene = await asyncio.to_thread(app.obs.ensure_stage, app.cfg.get("stage", {}).get("scene", "凤凰女神直播间"), base + f"/stage?v={APP_VERSION}")
            app.cfg.setdefault("stage", {})["enabled"] = True
            app.cfg.setdefault("obs", {})["auto_setup"] = True
            config.save(app.cfg)
            return ok(scene=scene)
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)[:240]})

    @routes.get("/ws")
    async def ws_handler(request):
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        app.ws.add(ws)
        if request.query.get('stage')=='1':
            app.stage_clients[ws]=request.query.get('preview')=='1'
        await ws.send_str(json.dumps({"kind": "hello", "history": list(app.history), "status": app.status}, ensure_ascii=False))
        try:
            async for msg in ws:
                if msg.type == WSMsgType.ERROR:
                    break
                if msg.type == WSMsgType.TEXT:
                    try:
                        data=json.loads(msg.data)
                        if isinstance(data,dict) and data.get('kind')=='stage_drag' and app.stage_clients.get(ws) is True:
                            from stage_layout import number
                            number(data.get('x'),.05,.95,'人物位置');number(data.get('y'),0,.75,'人物位置')
                            if not isinstance(data.get('held'),bool) or not isinstance(data.get('client'),str) or len(data['client'])>64:continue
                            if app.stage_drag_owner not in (None,ws):continue
                            payload={k:data[k] for k in ('client','held','x','y')}
                            payload['dizzy']=data.get('dizzy') is True
                            app.stage_drag_owner=ws if data['held'] else None
                            app.stage_drag=payload if data['held'] else None
                            app.push('stage_drag',payload)
                        if data.get('kind')=='nodes_done' and ws in app.stage_clients and app.pipe.node_token and data.get('token')==app.pipe.node_token:
                            primary=any(not preview and not client.closed for client,preview in app.stage_clients.items())
                            if not primary or not app.stage_clients[ws]:
                                app.pipe.node_done.set()
                        waiter=app.stage_waiters.get(data.get('token')) if isinstance(data,dict) else None
                        if data.get('kind')=='stage_ready' and waiter and ws in waiter[1] and not waiter[0].done():
                            waiter[0].set_result(True)
                    except (ValueError,TypeError,AttributeError):
                        pass
        finally:
            if app.stage_drag_owner is ws:
                app.push('stage_drag',{**app.stage_drag,'held':False})
                app.stage_drag_owner=None;app.stage_drag=None
            app.ws.discard(ws)
            app.hub.detach(ws)
            app.stage_clients.pop(ws,None)
        return ws

    @routes.get("/api/config")
    async def get_config(_):
        from copy import deepcopy
        public = deepcopy(app.cfg)
        public['_logged_in'] = bool(public.pop('bili_cookie', ''))
        for group, secret, indicator in (('ai', 'openai_key', '_openai_logged_in'),
                ('tts', 'key', '_key_configured'), ('obs', 'password', '_password_configured'),
                ('music', 'cookie', '_logged_in')):
            public[group][indicator] = bool(public[group].get(secret))
            public[group][secret] = ''
        return web.json_response(public)

    @routes.post("/api/config")
    async def set_config(request):
        patch = await request.json()
        patch.pop("bili_cookie", None)
        if isinstance(patch.get("music"), dict):
            patch["music"].pop("cookie", None)
            patch["music"].pop("_logged_in", None)
        if isinstance(patch.get("ai"), dict) and not (patch["ai"].get("openai_key") or "").strip():
            patch["ai"].pop("openai_key", None)
        patch = {k:v for k,v in patch.items() if k in config.DEFAULTS and k not in ("schema_version", "bili_cookie")}
        for group, secret in (("tts", "key"), ("obs", "password")):
            if isinstance(patch.get(group), dict):
                if not str(patch[group].get(secret, "") or "").strip(): patch[group].pop(secret, None)
                patch[group] = {k:v for k,v in patch[group].items() if not k.startswith("_")}
        proposed = config.merge(app.cfg, patch)
        if proposed.get("douyin", {}).get("room_id"):
            try:
                room_url(proposed["douyin"]["room_id"])
            except ValueError as e:
                return web.json_response({"ok": False, "error": str(e)}, status=400)
        proposed = config.merge(app.cfg, patch)
        try:
            if "ai" in patch:
                proposed["ai"] = ai_settings(app.cfg["ai"], patch["ai"])
            if "tts" in patch:
                proposed["tts"] = speech_settings(app.cfg["tts"], patch["tts"])
            from idle_performance import validate as validate_idle
            validate_idle(proposed["idle_performance"])
            validate_ai(proposed["ai"])
            if not 0 <= float(proposed['music'].get('volume',60)) <= 100:
                raise ValueError('音乐音量需在0到100之间')
            validate_library(proposed.get("actions", []))
            from stage_layout import validate_stage
            validate_stage(proposed['stage'])
            if not .4 <= float(proposed['stage'].get('roam_speed',.8)) <= 1.8 or not .04 <= float(proposed['stage'].get('roam_range',.18)) <= .22:
                raise ValueError('请使用界面范围内的巡游速度与活动范围')
            validate_speech(proposed["tts"])
            phrases = proposed.get("test_phrases", [])
            if not isinstance(phrases, list) or len(phrases) > 32 or any(not isinstance(v, str) or not v.strip() or len(v) > 500 for v in phrases):
                raise ValueError("最多保存 32 条测试词句，每条 1 到 500 字")
        except (ValueError, TypeError) as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        if proposed["ai"] != app.cfg["ai"]:
            await app.brain.close()
            await app.simulator_brain.close()
        if 'idle_performance' in patch:app.idle.interrupt()
        app.cfg = proposed
        if 'idle_performance' in patch:app.idle.schedule()
        config.save(app.cfg)
        if 'ai' in patch:
            app.tasks += [asyncio.create_task(b.warm(app.cfg)) for b in (app.brain,app.simulator_brain)]
        if "stage" in patch:
            app.push("stage_config", {"stage": app.cfg.get("stage", {})})
        if "actions" in patch:
            app.push("actions_config", {"actions": app.cfg["actions"]})
        return ok()

    @routes.post("/api/ai/key")
    async def set_ai_key(request):
        key = ((await request.json()).get("key") or "").strip()
        app.cfg.setdefault("ai", {})["openai_key"] = key
        await app.brain.close()
        config.save(app.cfg)
        return ok(logged_in=bool(key))

    @routes.get("/api/live/status")
    async def live_status(_):
        return ok(platforms=app.connection_status())

    @routes.post("/api/live/connect")
    async def live_connect(request):
        d = await request.json()
        platform = d.get("platform")
        if platform is not None and platform not in PLATFORMS:
            return web.json_response({"ok": False, "error": "未知平台"}, status=400)
        if platform is not None and platform not in PLATFORM_READY:
            return web.json_response({"ok": False, "reserved": True,
                                      "error": f"{PLATFORMS[platform]}为预留接口，弹幕接收将在后续版本接入"}, status=400)
        selected = [platform] if platform else list(PLATFORM_READY)
        def ready(p):
            if p == "bilibili": return bool(app.cfg.get("listen_bilibili"))
            if p == "douyin": return bool(app.cfg["douyin"].get("enabled"))
            return bool(platform_settings(app.cfg, p).get("enabled"))
        enabled = [p for p in selected if ready(p)]
        if not enabled:
            return web.json_response({"ok": False, "error": "请先启用至少一个直播平台"}, status=400)
        for p in enabled:
            if p == "bilibili": room = app.cfg.get("room_id")
            elif p == "douyin": room = app.cfg["douyin"].get("room_id")
            else: room = platform_settings(app.cfg, p).get("room_id")
            if not room:
                return web.json_response({"ok": False, "error": f"请填写{PLATFORMS[p]}直播间号"}, status=400)
        app.schedule_connect(platform)
        return ok()

    @routes.post("/api/live/open")
    async def live_open(request):
        """打开某个网页平台的直播窗口（可先登录，再连接）。"""
        d = await request.json()
        platform, room = d.get("platform"), (d.get("room") or "").strip()
        if platform not in app.web.chats:
            return web.json_response({"ok": False, "error": "该平台不是网页窗口模式"}, status=400)
        if room:
            platform_settings(app.cfg, platform).update(room_id=room)
            config.save(app.cfg)
        try:
            await app.web.open_page(platform, room)
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)[:200]}, status=400)
        return ok(shown=True)

    @routes.post("/api/live/disconnect")
    async def live_disconnect(request):
        platform = (await request.json()).get("platform")
        if platform is not None and platform not in PLATFORMS:
            return web.json_response({"ok": False, "error": "未知平台"}, status=400)
        await app.disconnect(platform)
        return ok()

    @routes.post("/api/douyin/show")
    async def douyin_show(_):
        return ok(shown=await app.douyin.show())

    @routes.post('/api/douyin/login')
    async def douyin_login(_):
        async with app.connection_locks['douyin']:
            await app.douyin.open_login(app.cfg['douyin'])
        return ok()

    @routes.post("/api/bili/connect")
    async def bili_connect(_):
        app.schedule_connect(platform='bilibili')
        return ok()

    @routes.post("/api/bili/disconnect")
    async def bili_disconnect(_):
        await app.disconnect(platform='bilibili')
        return ok()

    @routes.post("/api/bili/qr")
    async def bili_qr(_):
        from qrcode import QRCode
        from qrcode.image.svg import SvgPathImage
        address, credential = await app.qr.generate()
        code = QRCode(box_size=8, border=4, image_factory=SvgPathImage)
        code.add_data(address)
        code.make(fit=True)
        return ok(key=credential, svg=code.make_image().to_string(encoding='unicode'))

    @routes.post("/api/bili/qrpoll")
    async def bili_qrpoll(request):
        payload = await request.json()
        result, message, credential = await app.qr.poll(payload.get('key'))
        if result == 0 and credential:
            await persist_bili_login(credential)
        return ok(code=result, msg=message)

    @routes.post("/api/bili/cookie")
    async def bili_cookie(request):
        payload = await request.json()
        await persist_bili_login(str(payload.get('cookie') or '').strip())
        return ok()

    @routes.post("/api/bili/logout")
    async def bili_logout(_):
        await persist_bili_login('')
        return ok()

    @routes.post("/api/test_event")
    async def test_event(request):
        event = dict(await request.json())
        platform = event.get('platform', 'bilibili')
        kind = event.get('type')
        if platform not in PLATFORMS or kind not in app.cfg['events']:
            raise ValueError('未知平台或事件类型')
        if platform == 'douyin' and kind in {'guard', 'superchat'}:
            raise ValueError('上舰和醒目留言是B站事件')
        event.update(test=True, ts=time.time(), platform=platform,
                     uid=str(event.get('uid') or 'test-viewer:' + str(event.get('name') or 'anonymous')))
        converters = {'num': (int, 1), 'price': (float, 30), 'value': (float, 0)}
        for field, (convert, fallback) in converters.items():
            if field in event:
                event[field] = convert(event[field] or fallback)
        if kind == 'gift':
            event['paid'] = float(event.get('value') or 0) > 0
        elif kind == 'superchat':
            event['value'] = float(event.get('price', 30))
        app.on_event(event)
        return ok()

    @routes.post("/api/say")
    async def say(request):
        data = await request.json()
        prompt = str(data.get('text') or '').strip()
        if len(prompt) > 1000:
            raise ValueError('测试内容最多 1000 字')
        if not prompt:
            return ok()
        answer, mood = await app.brain.ai(app.cfg, prompt) if data.get('ai') else (prompt, '')
        app.pipe.say(answer, emotion=mood, trigger_text=prompt)
        return ok(text=answer)

    @routes.post("/api/ai/test")
    async def ai_test(request):
        body = await request.json()
        prompt = str(body.get("prompt", "")).strip()
        if not prompt or len(prompt) > 1000:
            raise ValueError("测试问题限 1 到 1000 字")
        cfg = dict(app.cfg, ai=ai_settings(app.cfg["ai"], body.get("settings") or {}))
        tester = Brain()
        try:
            text, emotion = await tester.ai(cfg, prompt)
            return ok(text=text, emotion=emotion, **tester.openai.last_result)
        finally:
            await tester.close()

    @routes.get("/api/ai/presets")
    async def ai_presets(_):
        return ok(presets=AI_PRESETS)

    @routes.post("/api/ai/reset")
    async def ai_reset(_):
        for brain in (app.brain, app.simulator_brain):
            await brain.close()
            brain.openai.history.clear()
        return ok()

    @routes.get("/api/ai/models")
    async def ai_models(_):
        available = await app.brain.openai.list_models(app.cfg['ai'])
        return ok(models=available)

    @routes.post("/api/ai/models")
    async def ai_models_draft(request):
        body = await request.json()
        cfg = ai_settings(app.cfg["ai"], body.get("settings") or {})
        return ok(models=await app.brain.openai.list_models(cfg))

    @routes.get("/api/diagnostics")
    async def diagnostics(_):
        tts_cfg = app.cfg.get("tts", {})
        piper_models = app.engine.list_piper_models(tts_cfg.get("piper_data_dir", ""))
        obs_state = app.obs_status()
        return ok(checks={
            "edge": bool(find_edge()),
            "douyin_profile": os.path.isdir(os.path.join(config.BASE_DIR, "browser-profile", "douyin")),
            "obs": obs_state,
            "deepseek_key": bool(app.cfg.get("ai", {}).get("openai_key")),
            "speech_api_configured": bool(tts_cfg.get("key")),
            "piper_models": piper_models,
            "actions": len(app.cfg.get("actions", [])),
        })

    @routes.post("/api/obs/connect")
    async def obs_connect(_):
        if not await app.obs_connect():
            return web.json_response({"ok": False, "error": app.obs.last_error or "OBS WebSocket 未连接"})
        return ok(status=app.obs_status())

    @routes.post("/api/obs/enable")
    async def obs_enable(request):
        try:
            cfg = app.cfg.get("obs", {})
            path = await asyncio.to_thread(obs.enable_obs_websocket, cfg.get("port", 4455), cfg.get("password", ""))
            return ok(path=path, needs_restart=True)
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)})

    @routes.post("/api/obs/setup")
    async def obs_setup(_):
        if app.obs.client is None and not await app.obs_connect():
            return web.json_response({"ok": False, "error": app.obs.last_error or "OBS WebSocket 未连接"})
        try:
            scene = await app.obs_setup()
            return ok(scene=scene, status=app.obs_status())
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)})

    @routes.post("/api/obs/start")
    async def obs_start(_):
        if app.obs.client is None and not await app.obs_connect():
            return web.json_response({"ok": False, "error": app.obs.last_error or "OBS WebSocket 未连接"})
        try:
            await asyncio.to_thread(app.obs.start_stream)
            return ok(status=app.obs_status())
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)})

    @routes.post("/api/obs/stop")
    async def obs_stop(_):
        try:
            await asyncio.to_thread(app.obs.stop_stream)
            return ok(status=app.obs_status())
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)})

    @routes.get("/api/audio/devices")
    async def devices(_):
        outputs = await asyncio.to_thread(Player.devices)
        return web.json_response(outputs)

    @routes.post("/api/control")
    async def control(request):
        action = (await request.json()).get('action')
        if action in ('pause', 'resume'):
            app.pipe.paused = action == 'pause'
        elif action in ('skip', 'clear'):
            getattr(app.pipe, action)()
        else:
            raise ValueError('未知控制操作')
        return ok()

    @routes.post("/api/quit")
    async def quit_(_):
        async def deferred_stop():
            await asyncio.sleep(.3)
            app.stop_event.set()
        app.tasks.append(asyncio.create_task(deferred_stop()))
        return ok()

    register_studio_routes(routes, app, ok)
    from stage_layout import register_layout_routes
    register_layout_routes(routes,app,ok)
    from idle_performance import register_idle_routes
    register_idle_routes(routes, app, ok)
    register_music_routes(routes, app, ok)
    wapp = web.Application(middlewares=[local_requests], client_max_size=201 * 1024 * 1024)
    wapp.add_routes(routes)
    wapp.router.add_static("/static", config.WEB_DIR)
    # 凤凰女神资产库（Phoenix Studio One）
    wapp.router.add_static("/phoenix-assets", config.PHOENIX_DIR)
    return wapp








async def amain(app):
    app.loop = asyncio.get_running_loop()
    app.stop_event = asyncio.Event()
    host = web.AppRunner(build_web(app), access_log=None, shutdown_timeout=1)
    await host.setup()
    port = int(app.cfg.get('web_port', 8787))
    try:
        await web.TCPSite(host, host='127.0.0.1', port=port, reuse_address=False).start()
        await app.startup()
        address = f'http://127.0.0.1:{port}/?v={APP_VERSION}'
        print(f'{APP_NAME} · Phoenix Studio  {address}', flush=True)
        if app.cfg.get('open_ui', True) and '--no-ui' not in sys.argv:
            open_ui(address)
        await app.stop_event.wait()
    finally:
        try:
            await app.shutdown()
        finally:
            await host.cleanup()


def main():
    configure_logging()
    if sys.platform == 'win32':
        ctypes.windll.kernel32.SetConsoleTitleW(f'{APP_NAME} · Phoenix Studio')
    application = App()
    port = int(application.cfg.get('web_port', 8787))
    if port_in_use(port):
        # Do not open an unrelated service just because it occupies our preferred port.
        import urllib.request
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/identity', timeout=2) as response:
                existing = json.load(response)
            if existing.get('application') != 'phoenix-studio-one':
                raise ValueError('不是 Phoenix Studio One 服务')
        except Exception:
            print(f'端口 {port} 已被占用，请关闭旧版程序或修改 config.json 中的 web_port。')
            return
        open_ui(f'http://127.0.0.1:{port}/?v={APP_VERSION}')
        return
    try:
        asyncio.run(amain(application))
    except KeyboardInterrupt:
        pass
    finally:
        logging.shutdown()


if __name__ == "__main__":
    main()
