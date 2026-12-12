"""Video action library, deterministic keyword rules and safe local media import."""
import asyncio
from pathlib import Path
import re
import subprocess
import time
import uuid

import config

ID = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
MAX_UPLOAD = 200 * 1024 * 1024


def words(value):
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    return [v.strip() for v in re.split(r"[,，\n;；]+", str(value or "")) if v.strip()]


def valid_video_url(url):
    return isinstance(url, str) and (re.fullmatch(r"/media/actions/[a-f0-9]{32}\.webm", url) or url in tuple("/static/stage-media/"+n+".webm" for n in ("idle","talk","welcome","thanks","sing","dance","dance-step","dance-wave","walk","walk-up","walk-down","walk-left","walk-right","turn")))


def validate_library(items):
    if not isinstance(items, list) or len(items) > 100:
        raise ValueError("动作库最多支持 100 个动作")
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("动作配置必须是对象")
        ident = item.get("id", "")
        if not ID.fullmatch(ident) or ident in seen:
            raise ValueError("动作 ID 无效或重复")
        seen.add(ident)
        if not str(item.get("name", "")).strip():
            raise ValueError("请填写动作名称")
        url = str(item.get("url", ""))
        if url and not valid_video_url(url):
            raise ValueError("请使用本机导入或内置的动作视频")
        nodes = item.get("nodes", [])
        if not isinstance(nodes, list) or len(nodes) > 24:
            raise ValueError("每个动作最多可添加 24 个视频节点")
        if nodes:
            if ident in ("idle", "talk") or ident.startswith("dafeiyu_walk") or ident == "dafeiyu_turn":
                raise ValueError("待机、说话和移动使用专用播放器，请在互动动作中添加节点")
            total = 0
            for node in nodes:
                if not isinstance(node, dict) or not valid_video_url(node.get("url")):
                    raise ValueError("每个节点都需要有效的本地视频")
                if not isinstance(node.get("name"), str) or not 1 <= len(node["name"].strip()) <= 40:
                    raise ValueError("节点名称需为 1 到 40 字")
                if node.get("when") not in ("ended", "after"):
                    raise ValueError("请选择节点的切换条件")
                field = "seconds" if node["when"] == "after" else "duration"
                seconds = node.get(field)
                if type(seconds) not in (float, int) or not 0.1 <= seconds <= 301:
                    raise ValueError("节点时长无效，请指定秒数或重新导入视频")
                total += seconds
            if total > 300.001:
                raise ValueError("一个动作的节点总时长不能超过 300 秒")
            item["url"] = nodes[0]["url"]
            item["duration"] = round(total, 3)
            item["max_seconds"] = max(1, min(300, total))
        if item.get("trigger_on", "chat") not in ("chat", "reply", "both"):
            raise ValueError("动作触发来源无效")
        if item.get("match", "contains") not in ("contains", "exact"):
            raise ValueError("动作匹配方式无效")
        if item.get("fit", "avatar") not in ("avatar", "fullscreen"):
            raise ValueError("动作显示方式无效")
        if not 0 <= int(item.get("priority", 0)) <= 100:
            raise ValueError("动作优先级需在 0 到 100 之间")
        if not 0 <= float(item.get("cooldown", 10)) <= 3600:
            raise ValueError("动作冷却需在 0 到 3600 秒之间")
        if not 1 <= float(item.get("max_seconds", 30)) <= 300:
            raise ValueError("动作播放上限需在 1 到 300 秒之间")
        if not 0 <= float(item.get("duration", 0)) <= 301:
            raise ValueError("动作视频时长无效")
        if len(words(item.get("keywords", ""))) > 100:
            raise ValueError("单个动作触发词过多")
        events=item.get('events',[])
        if not isinstance(events,list) or any(e not in ('enter','follow','gift','guard','superchat','like') for e in events):
            raise ValueError('动作事件类型无效')
    for required in ("idle", "talk"):
        if required not in seen:
            raise ValueError("必须保留待机和说话动作")


class ActionLibrary:
    def __init__(self):
        self.last = {}
        self.last_dance = None
        self.import_lock = asyncio.Lock()

    def rotate_dance(self, items, action):
        # Only the shipped generic dance cycles. Explicit/custom clips stay explicit.
        if action.get('nodes') or action.get('id')!='dafeiyu_dance' or action.get('url')!='/static/stage-media/dance.webm':return action
        ids=('dafeiyu_dance','dafeiyu_dance_step','dafeiyu_dance_wave')
        pool=[a for ident in ids for a in items if a.get('id')==ident and a.get('enabled',True) and a.get('url')]
        if not pool:return action
        previous=next((i for i,a in enumerate(pool) if a['id']==self.last_dance),-1)
        chosen=pool[(previous+1)%len(pool)];self.last_dance=chosen['id']
        return dict(chosen,**{k:v for k,v in action.items() if k in ('matched_word','matched_event')})

    def match(self, items, text, source="chat", commit=False):
        now = time.monotonic()
        for item in sorted(items, key=lambda x: -int(x.get("priority", 0))):
            if item.get("id") in ("idle", "talk") or not item.get("enabled", True) or not item.get("url"):
                continue
            if item.get("trigger_on", "chat") not in (source, "both"):
                continue
            haystack = str(text or "").strip().casefold()
            keys = words(item.get("keywords", ""))
            hit = next((k for k in keys if (haystack == k.casefold() if item.get("match") == "exact" else k.casefold() in haystack)), None)
            if not hit:
                continue
            if commit and now - self.last.get(item["id"], -1e9) < float(item.get("cooldown", 10)):
                continue
            if commit:
                self.last[item["id"]] = now
            return dict(item, matched_word=hit)
        return None

    def choose(self, items, chat, reply, event_type="", cooldowns=True):
        for item in sorted(items, key=lambda x: -int(x.get("priority", 0))):
            if event_type and event_type in item.get('events',[]) and item.get('enabled',True) and item.get('url'):
                now=time.monotonic()
                if not cooldowns or now-self.last.get(item['id'],-1e9)>=float(item.get('cooldown',10)):
                    self.last[item['id']]=now
                    return self.rotate_dance(items,dict(item,matched_event=event_type))
            found = self.match([item], chat, "chat", commit=cooldowns) or self.match([item], reply, "reply", commit=cooldowns)
            if found:
                return self.rotate_dance(items,found)
        return None

    @staticmethod
    def media_dir():
        path = Path(config.BASE_DIR) / "media" / "actions"
        path.mkdir(parents=True, exist_ok=True)
        return path

    async def import_video(self, temporary, background, preserve_audio=False):
        if background not in ("green", "opaque", "alpha"):
            raise ValueError("背景类型无效")
        import imageio_ffmpeg
        ident = uuid.uuid4().hex
        target = self.media_dir() / (ident + ".webm")
        filters = "fps=24,scale='min(1280,iw)':-2,format=rgba"
        if background == "green":
            filters += ",colorkey=0x00ee00:0.25:0.06,despill=type=green:mix=0.5"
        filters += ",format=yuva420p"
        args = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error"]
        if background == "alpha":
            args += ["-c:v", "libvpx-vp9"]
        args += ["-i", str(temporary), "-t", "300", "-vf", filters, "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p",
                 "-crf", "30", "-b:v", "0", "-deadline", "good", "-cpu-used", "5", "-threads", "4", "-row-mt", "1", "-auto-alt-ref", "0"]
        args += ["-c:a", "libopus"] if preserve_audio else ["-an"]
        args += ["-map_metadata", "-1", str(target)]
        async with self.import_lock:
            proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
                                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                _, error = await asyncio.wait_for(proc.communicate(), 600)
            except BaseException:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
                target.unlink(missing_ok=True)
                raise
        if proc.returncode or not target.exists() or target.stat().st_size == 0:
            target.unlink(missing_ok=True)
            raise ValueError("无法读取或转换这个视频，请使用有效的 MP4/WebM 文件（透明视频请选择 VP9 WebM）")
        probe = await asyncio.create_subprocess_exec(imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-i", str(target),
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _, info = await asyncio.wait_for(probe.communicate(), 20)
        match = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info.decode("utf-8", "replace"))
        duration = (int(match[1])*3600+int(match[2])*60+float(match[3])) if match else 0
        return {"url": "/media/actions/" + target.name, "bytes": target.stat().st_size, "duration": duration}
