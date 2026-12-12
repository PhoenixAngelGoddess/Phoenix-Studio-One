"""Voice audition, phrase lab and user-owned action media endpoints."""
import asyncio
import copy
from pathlib import Path
import re
import tempfile
import time
import uuid

from aiohttp import web

import config
from action_library import ActionLibrary, MAX_UPLOAD, validate_library
from speech_api import PRESETS, merge_settings as speech_settings, wav_bytes


def register_studio_routes(routes, app, ok):
    @routes.post('/api/simulator/event')
    async def simulator_event(request):
        # A pure preview: never enqueue into the live pipeline or broadcast to OBS.
        from brain import Brain, fill, quick_reply, event_prompt, spoken_name
        from music import song_query
        body = await request.json()
        kind = body.get('type', 'danmaku')
        platform = body.get('platform', 'douyin')
        if kind not in ('danmaku', 'enter', 'follow', 'gift', 'like') or platform not in ('douyin', 'bilibili'):
            raise ValueError('不支持的模拟互动类型')
        name = str(body.get('name') or '测试观众').strip()[:30]
        text = str(body.get('text') or '').strip()
        if len(text) > 500 or (kind == 'danmaku' and not text):
            raise ValueError('弹幕限 1 到 500 字')
        ev = {'name': name, 'text': text, 'type': kind, 'platform': platform,
              'platform_name': '抖音' if platform == 'douyin' else 'B站', 'gift': '小心心', 'num': 1, 'test': True}
        templates = app.cfg.get('events', {}).get(kind, {}).get('templates', '').splitlines()
        template = next((line for line in templates if line.strip()), '{name}：{text}')
        fixed = app.pipe.match_fixed(text) if kind == 'danmaku' else None
        reply = fill(fixed['reply'] if fixed else template, ev)
        query = song_query(text) if kind == 'danmaku' else None
        reply_source = '固定话术' if fixed else '模板'
        model_error = ''
        if body.get('use_ai') is True and not query and not fixed:
            # Separate rehearsal memory from real viewers and concurrent tabs.
            tester = app.simulator_brain
            try:
                prompt = event_prompt(app.cfg.get('events', {}).get(kind, {}), ev)
                quick = quick_reply(app.cfg, ev)
                if quick:
                    reply, reply_source = quick, '快捷回复'
                else:
                    reply, _ = await tester.ai(app.cfg, prompt, conversation_id='sim:'+str(body.get('session_id') or uuid.uuid4().hex)[:64]+':'+platform+':'+name)
                    reply_source = '模型 API'
            except (ValueError, RuntimeError) as exc:
                model_error = str(exc)
                if '{text}' in template:reply=(spoken_name(ev)+'，' if spoken_name(ev) else '')+'刚刚回复卡住了，再试一次好吗？'
                reply_source = '备用话术（模型未成功）'

        action = app.simulator_actions.choose(app.cfg.get('actions', []), text, reply, kind, cooldowns=False)
        if query:
            action = next((a for a in app.cfg.get('actions', []) if a['id'] == app.cfg.get('music', {}).get('sing_action', 'dafeiyu_sing') and a.get('enabled', True)), None)
        if action:
            action = dict(action, audio=False, loop=False, max_seconds=action['max_seconds'] if action.get('nodes') else min(15, float(action.get('max_seconds') or 5)))
        labels = {'enter': '进入直播间', 'follow': '关注了主播', 'gift': '送出小心心', 'like': '点了赞'}
        desc = name + ('：' + text if kind == 'danmaku' else ' ' + labels[kind])
        return ok(event=dict(ev, desc=desc), reply=reply, action=action, music_query=query,
                  reply_source=reply_source, model_error=model_error, mode='local_preview')

    @routes.post('/api/simulator/music')
    async def simulator_music(request):
        # Reuse account permissions and decoding, but never the live playback queue.
        from urllib.parse import quote
        import json
        query = str((await request.json()).get('query') or '').strip()
        if not query or len(query) > 200:
            raise ValueError('请填写歌名、网易云链接或歌曲ID')
        if not app.music.cfg.get('enabled', True):
            raise ValueError('网易云点歌已关闭，请在直播间启用')
        song = await app.music.resolve(query)
        pcm, rate = await app.music.prepare(song)
        metadata = {k: song[k] for k in ('id', 'name', 'artist')}
        metadata['duration'] = round(len(pcm) / rate, 2)
        return web.Response(body=wav_bytes(pcm, rate), content_type='audio/wav', headers={
            'Cache-Control': 'no-store', 'X-Music-Song': quote(json.dumps(metadata, ensure_ascii=False)),
            'X-Music-Volume': str(app.music.cfg.get('volume', 60))})

    @routes.get("/lab")
    async def lab(_):
        raise web.HTTPFound("/#voice-test")

    @routes.get("/api/speech/presets")
    async def speech_presets(_):
        return ok(presets=PRESETS)

    @routes.post("/api/speech/key")
    async def speech_key(request):
        body = await request.json()
        app.cfg["tts"]["key"] = str(body.get("key", "")).strip()
        config.save(app.cfg)
        return ok(configured=bool(app.cfg["tts"]["key"]))

    @routes.post("/api/speech/preview")
    async def preview(request):
        body = await request.json()
        text = str(body.get("text", "")).strip()
        if not text or len(text) > 500:
            raise ValueError("试听文本限 1 到 500 字")
        cfg = copy.deepcopy(app.cfg["tts"])
        patch = body.get("settings") or {}
        patch = {k:v for k,v in patch.items() if k in config.DEFAULTS["tts"]}
        cfg = speech_settings(cfg, patch)
        before = time.monotonic()
        pcm, sr = await app.engine.synth(cfg, text)
        return web.Response(body=wav_bytes(pcm, sr), content_type="audio/wav", headers={
            "Cache-Control": "no-store", "X-Voice-Backend": app.engine.active, "X-Voice-Seconds": str(round(len(pcm) / sr, 2)),
            "X-Synth-Ms": str(round((time.monotonic() - before) * 1000))})

    @routes.post("/api/speech/aliyun/check")
    async def aliyun_check(request):
        from aliyun_voice import customize
        body = await request.json()
        patch = {k:v for k,v in (body.get("settings") or {}).items() if k in config.DEFAULTS["tts"]}
        cfg = speech_settings(app.cfg["tts"], patch)
        if cfg.get("provider") != "aliyun" or not cfg.get("voice"):
            raise ValueError("请选择阿里百炼，并填写已创建的音色 ID")
        result = await customize(cfg, "query_voice", voice_id=cfg["voice"])
        output = result["output"]
        target = output.get("target_model", "")
        return ok(voice=cfg["voice"], name=cfg.get("voice_name") or "自定义音色", status=output.get("status", "UNKNOWN"),
                  model=target, matched=not target or target == cfg.get("model"))

    @routes.get("/api/actions")
    async def actions(_):
        return ok(actions=app.cfg["actions"], max_upload_mb=MAX_UPLOAD // (1024 * 1024))

    @routes.post("/api/actions")
    async def save_actions(request):
        items = (await request.json()).get("actions")
        validate_library(items)
        app.cfg["actions"] = items
        config.save(app.cfg)
        app.push("actions_config", {"actions": items})
        return ok(actions=items)

    @routes.post("/api/actions/match")
    async def match(request):
        body = await request.json()
        source = body.get("source", "chat")
        if source not in ("chat", "reply"):
            raise ValueError("触发来源无效")
        result = app.actions.match(app.cfg["actions"], str(body.get("text", ""))[:2000], source)
        return ok(action=result)

    @routes.post("/api/actions/play")
    async def play(request):
        ident = (await request.json()).get("id")
        action = next((a for a in app.cfg["actions"] if a["id"] == ident and a.get("enabled", True) and a.get("url")), None)
        if not action:
            raise ValueError("动作不存在、已停用或尚未上传视频")
        app.idle.interrupt()
        app.push("custom_action", {"action": action, "test": True})
        return ok(action=action)

    @routes.post("/api/actions/upload")
    async def upload(request):
        reader = await request.multipart()
        temporary = None
        background, audio = "green", False
        try:
            async for part in reader:
                if part.filename:
                    if temporary is not None:
                        raise ValueError("每次只能上传一个视频")
                    suffix = Path(part.filename).suffix.lower()
                    if suffix not in (".mp4", ".webm", ".mov"):
                        raise ValueError("仅支持 MP4、WebM 或 MOV 视频")
                    # Never use an uploaded filename as a filesystem path.
                    import_dir = Path(config.BASE_DIR) / "media" / "imports"
                    import_dir.mkdir(parents=True, exist_ok=True)
                    temporary = import_dir / (uuid.uuid4().hex + suffix)
                    size = 0
                    with temporary.open("wb") as stream:
                        while True:
                            chunk = await part.read_chunk(65536)
                            if not chunk:
                                break
                            size += len(chunk)
                            if size > MAX_UPLOAD:
                                raise ValueError("视频不能超过 200 MB")
                            stream.write(chunk)
                else:
                    value = await part.text()
                    if len(value) > 64:
                        raise ValueError("上传参数过长")
                    if part.name == "background":
                        background = value
                    elif part.name == "audio":
                        audio = value == "true"
            if temporary is None or not temporary.stat().st_size:
                raise ValueError("请选择一个有效视频")
            result = await app.actions.import_video(temporary, background, audio)
            return ok(**result)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

    @routes.get("/media/actions/{name}")
    async def media(request):
        name = request.match_info["name"]
        if not re.fullmatch(r"[a-f0-9]{32}\.webm", name):
            raise web.HTTPNotFound()
        path = app.actions.media_dir() / name
        if not path.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(path)

    @routes.post("/api/lab/run")
    async def lab_run(request):
        body = await request.json()
        text = str(body.get("text", "")).strip()
        if not text or len(text) > 500:
            raise ValueError("测试词句限 1 到 500 字")
        result = app.actions.match(app.cfg["actions"], text, "chat")
        if body.get("speech"):
            app.pipe.say(text, trigger_text=text)
        elif result:
            app.idle.interrupt()
            app.push("custom_action", {"action": result, "test": True})
        return ok(action=result, text=text, speech=bool(body.get("speech")))
