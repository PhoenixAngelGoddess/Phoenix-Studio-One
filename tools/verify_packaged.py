"""Smoke-test the Windows executable with isolated data and no live connections."""
import asyncio
import base64
import io
import wave
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time

import aiohttp
import imageio_ffmpeg
from aiohttp import web
from aiohttp.test_utils import TestServer

ROOT = Path(__file__).resolve().parents[1]


async def main():
    async def chat(request):
        assert request.headers['Authorization']=='Bearer isolated-chat-key'
        body=await request.json()
        assert body['thinking']=={'type':'disabled'} and body['model']=='packaged-chat'
        return web.json_response({'choices':[{'message':{'content':'你好呀，欢迎回来！'}}],'usage':{'total_tokens':20}})
    async def aliyun_speech(request):
        assert request.headers['Authorization']=='Bearer packaged-aliyun-key'
        body=await request.json();assert body['input']['voice']=='packaged-voice'
        out=io.BytesIO()
        with wave.open(out,'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(b'\x01\x00'*2400)
        return web.json_response({'output':{'audio':{'data':base64.b64encode(out.getvalue()).decode()}}})
    mock=web.Application();mock.router.add_post('/v1/chat/completions',chat)
    mock.router.add_post('/api/v1/services/audio/tts/SpeechSynthesizer',aliyun_speech)
    model_server=TestServer(mock);await model_server.start_server()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="whaletalk-exe-") as directory:
        data = Path(directory)
        settings = {"web_port": port, "open_ui": False, "auto_connect": False,
                    "tts": {"enabled": False}, "obs": {"auto_connect": False},
                    "events": {"danmaku": {"mode": "template", "cooldown_user": 0}}}
        (data / "config.json").write_text(json.dumps(settings), encoding="utf-8")
        env = dict(os.environ, WHALETALK_DATA_DIR=directory, PYTHONUTF8="1")
        with (data / "stdout.log").open("w", encoding="utf-8") as output:
            proc = subprocess.Popen([os.environ.get('WHALETALK_TEST_EXE', str(ROOT / "dist" / "大肥鱼.exe")), "--no-ui"],
                                    cwd=directory, env=env, stdout=output, stderr=output,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                url = f"http://127.0.0.1:{port}"
                async with aiohttp.ClientSession(headers={"X-BVB": "1"}) as client:
                    deadline = time.monotonic() + 45
                    while True:
                        try:
                            async with client.get(url + "/api/live/status") as response:
                                status = await response.json()
                            break
                        except aiohttp.ClientError:
                            if proc.poll() is not None or time.monotonic() > deadline:
                                raise RuntimeError((data / "stdout.log").read_text(encoding="utf-8", errors="replace"))
                            await asyncio.sleep(.25)
                    assert set(status["platforms"]) == {"bilibili", "douyin"}
                    assert not any(p["connected"] for p in status["platforms"].values())
                    async with client.get(url + "/") as response:
                        body = await response.text()
                        assert response.status == 200 and "抖音" in body
                        assert 'id="stageView"' in body and 'id="voice-test"' in body
                        assert body.count('data-tab=') == 4 and "Live2D" not in body
                        assert 'id="roomEditor"' in body
                        assert 'git源宝' in body and '0.7.2' in body
                        assert '/static/yuanbao-cat.png' in body and '/static/guide.html' in body
                    async with client.get(url + '/static/yuanbao-cat.png') as response:
                        assert response.status == 200 and (await response.read()).startswith(b'\x89PNG')
                    async with client.get(url + '/static/guide.html') as response:
                        assert response.status == 200 and '欢迎领养大肥鱼' in await response.text()
                    for asset in ('room-layout.js','room-layout.css','room-editor.js','pet-drag.js','grab-player.js','pet-dizzy.js'):
                        async with client.get(url+'/static/'+asset) as response:
                            assert response.status==200 and len(await response.read())>500
                    async with client.get(url+'/static/stage-media/grab-v2/manifest.json') as response:
                        grab=await response.json();assert grab['version']==1 and len(grab['landings'])==len(grab['exits'])
                    for clip in [grab['pickup'],grab['hold'],grab['quickLanding'],*grab['landings']]:
                        async with client.get(url+clip['url'],headers={'Range':'bytes=0-127'}) as response:
                            assert response.status==206 and len(await response.read())==128
                    async with client.post(url+'/api/stage/layout',json={'item':'actor','patch':{'actor_x':.65,'actor_y':.08,'roam_enabled':False}}) as response:
                        layout=await response.json();assert response.status==200 and layout['stage']['actor_y']==.08
                        assert 'music' in layout['stage']['widgets'] and 'stars' in layout['stage']['widgets']
                    async with client.get(url + "/stage-control?embedded=1") as response:
                        assert response.status == 200 and 'id="stageView"' in await response.text()
                    async with client.get(url + "/static/stage-media/idle.webm", headers={"Range": "bytes=0-127"}) as response:
                        assert response.status == 206 and len(await response.read()) == 128
                    async with client.get(url + '/static/stage-media/gait-v3/manifest.json') as response:
                        gait = await response.json()
                        assert len(gait['walks']) == 4 and len(gait['turns']) == 8
                        assert gait['review_status'] == 'accepted_local_stage_test'
                        assert gait['frame_blending'] is False
                    async with client.post(url+'/api/simulator/event',json={'type':'danmaku','text':'跳个舞吧'}) as response:
                        preview = await response.json()
                        assert preview['mode']=='local_preview' and preview['action']['id']=='dafeiyu_dance'
                    clips = [gait['walks'][d][phase] for d in gait['walks'] for phase in ('start','loop','stop')] + list(gait['turns'].values())
                    for clip in clips:
                        async with client.get(url+clip['url'],headers={'Range':'bytes=0-127'}) as response:
                            assert response.status == 206 and len(await response.read()) == 128
                    async with client.get(url + "/api/speech/presets") as response:
                        assert "siliconflow" in (await response.json())["presets"]
                    async with client.get(url + "/api/ai/presets") as response:
                        assert 'deepseek' in (await response.json())['presets']
                    async with client.post(url+'/api/ai/test',json={'prompt':'你好','settings':{
                        'provider':'deepseek','openai_base':str(model_server.make_url('/v1')),
                        'openai_model':'packaged-chat','openai_key':'isolated-chat-key'}}) as response:
                        result=await response.json();assert response.status==200, result
                        assert result['model']=='packaged-chat' and result['text']=='你好呀，欢迎回来！'
                    async with client.get(url+'/api/config') as response:
                        assert not (await response.json())['ai']['_openai_logged_in']
                    async with client.post(url+'/api/speech/preview',json={'text':'你好','settings':{
                        'provider':'aliyun','url':str(model_server.make_url('/api/v1/services/audio/tts/SpeechSynthesizer')),
                        'model':'qwen-audio-3.1-tts-flash','voice':'packaged-voice','key':'packaged-aliyun-key'}}) as response:
                        assert response.status==200, await response.text()
                        assert (await response.read()).startswith(b'RIFF')
                    async with client.get(url + "/api/actions") as response:
                        action_ids={a['id'] for a in (await response.json())['actions']}
                        assert {'idle','talk','dafeiyu_dance','dafeiyu_dance_step','dafeiyu_dance_wave'} <= action_ids
                    for expected in ('dafeiyu_dance_step','dafeiyu_dance_wave','dafeiyu_dance'):
                        async with client.post(url+'/api/simulator/event',json={'type':'danmaku','text':'跳个舞吧'}) as response:
                            assert (await response.json())['action']['id']==expected
                    for clip_name in ('welcome','thanks','sing','dance','dance-step','dance-wave','walk','walk-up','walk-down','walk-left','walk-right','turn','turn-motion','turn-motion-reverse'):
                        async with client.get(url+'/static/stage-media/'+clip_name+'.webm',headers={'Range':'bytes=0-127'}) as response:
                            assert response.status==206 and len(await response.read())==128
                    async with client.post(url+'/api/music/stop',json={}) as response:
                        assert response.status==200
                    async with client.get(url + "/live2d") as response:
                        assert response.status == 404
                    clip=data/"tiny.mp4"
                    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),"-y","-hide_banner","-loglevel","error",
                        "-f","lavfi","-i","color=c=0x00ee00:s=96x128:r=12:d=1","-c:v","libx264",str(clip)],check=True,
                        creationflags=subprocess.CREATE_NO_WINDOW)
                    form=aiohttp.FormData();form.add_field("background","green")
                    form.add_field("file",clip.read_bytes(),filename="tiny.mp4",content_type="video/mp4")
                    async with client.post(url+"/api/actions/upload",data=form) as response:
                        result=await response.json()
                        assert response.status==200, result
                        assert result["duration"]>0 and result["bytes"]>0
                    async with client.get(url+result["url"],headers={"Range":"bytes=0-127"}) as response:
                        assert response.status==206 and len(await response.read())==128
                    async with client.ws_connect(url + "/ws") as ws:
                        await ws.receive_json()
                        for platform in ("bilibili", "douyin"):
                            async with client.post(url + "/api/test_event", json={
                                "platform": platform, "type": "danmaku", "name": "离线测试", "text": "启动包验收"
                            }) as response:
                                assert response.status == 200
                        replies = []
                        async with asyncio.timeout(10):
                            while len(replies) < 2:
                                msg = await ws.receive_json()
                                if msg["kind"] == "reply":
                                    replies.append(msg)
                        assert {r["platform"] for r in replies} == {"bilibili", "douyin"}
                    async with client.post(url + "/api/quit") as response:
                        assert response.status == 200
                await asyncio.to_thread(proc.wait, timeout=20)
                assert proc.returncode == 0
            finally:
                if proc.poll() is None:
                    try:
                        async with aiohttp.ClientSession(headers={'X-BVB':'1'}) as cleanup:
                            async with cleanup.post(url+'/api/quit',timeout=aiohttp.ClientTimeout(total=3)):pass
                        await asyncio.to_thread(proc.wait, timeout=15)
                    except (aiohttp.ClientError,TimeoutError,subprocess.TimeoutExpired):
                        proc.terminate()
                        await asyncio.to_thread(proc.wait, timeout=15)
            (ROOT / ".qa" / "packaged-stdout.log").write_text(
                (data / "stdout.log").read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
    await model_server.close()
    report = {"ok": True, "checks": ["executable startup", "packaged web assets", "four-tab studio and phrase lab", "packaged FFmpeg video import", "API voice presets and removed Live2D routes", "packaged model API call using isolated mock", "packaged Aliyun voice synthesis using isolated mock", "packaged alpha video range playback", "four packaged performances and NetEase control", "both platform status",
              "two simulated messages to template replies over WebSocket", "clean exit"],
              "live_connections": False, "real_ai_or_tts": False}
    (ROOT / ".qa" / "packaged-result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    (ROOT / ".qa").mkdir(exist_ok=True)
    asyncio.run(main())
