"""Exercise the packaged action editor, upload, live-stage preview and simulator offline."""
import io
import json
import os
from pathlib import Path
import socket
import shutil
import subprocess
import tempfile
import time
from urllib.request import Request, urlopen
import wave

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def verify(folder, url):
    # Regression: replacing the HTML's default idle URL used to abort play()
    # and leave readiness false forever, even while the new idle was playing.
    media = folder / 'media/actions'
    media.mkdir(parents=True, exist_ok=True)
    custom_idle = 'a' * 32 + '.webm'
    shutil.copyfile(ROOT / 'web/stage-media/idle.webm', media / custom_idle)
    with urlopen(url + '/api/actions') as response:
        actions = json.load(response)['actions']
    next(action for action in actions if action['id'] == 'idle')['url'] = '/media/actions/' + custom_idle
    with urlopen(Request(url + '/api/actions', data=json.dumps({'actions': actions}).encode(),
                         headers={'X-BVB': '1', 'Content-Type': 'application/json'})) as response:
        assert response.status == 200
    clip = folder / "finish.mp4"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi",
                    "-i", "color=c=red:s=96x128:r=24:d=1", str(clip)], check=True)
    audio = io.BytesIO()
    with wave.open(audio, "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", ""))
        output.writeframes(bytes(8000))
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        studio = browser.new_page()
        studio.goto(url + '/#live-test')
        studio.wait_for_function("!document.querySelector('#simSend').disabled", timeout=15000)
        assert studio.evaluate("document.querySelector('#simStage').contentWindow.stageState.ready")
        studio.goto(url + "/#actions")
        studio.locator("#newAction").click()
        studio.locator("#actionName").fill("节点演练")
        studio.locator("#actionKeywords").fill("开始演练")
        rows = studio.locator("#nodeRows .node-row")
        for index, (name, asset) in enumerate([("开场", "/static/stage-media/welcome.webm"),
                                                ("收尾", "upload")]):
            studio.locator("#addNode").click()
            row = rows.nth(index)
            row.locator('[data-field="name"]').fill(name)
            row.locator('[data-field="clip"]').select_option(asset)
            if asset == "upload":
                row.locator('[data-field="background"]').select_option("opaque")
                row.locator('[data-field="file"]').set_input_files(clip)
            else:
                row.locator('[data-field="when"]').select_option("after")
                row.locator('[data-field="seconds"]').fill("1.2")
        rows.last.locator('[data-field="up"]').click()
        assert rows.first.locator('[data-field="name"]').input_value() == "收尾"
        rows.first.locator('[data-field="down"]').click()
        studio.locator("#saveAction").click()
        studio.locator("#actionDialog").wait_for(state="hidden", timeout=30000)
        studio.reload()
        record = studio.locator("#actionRows tr").filter(has_text="节点演练")
        record.get_by_text("编辑").click()
        assert rows.count() == 2 and rows.last.locator('[data-field="clip"]').input_value().startswith("/media/actions/")
        studio.locator("#cancelAction").click()

        stage = browser.new_page()
        stage.goto(url + "/stage")
        stage.wait_for_function("stageState.connected && stageState.ready")
        record.get_by_text("预览").click()
        def observe(frame):
            for index, name in enumerate(["开场", "收尾"]):
                frame.wait_for_function("i => window.stageState?.nodeIndex === i", arg=index, timeout=20000)
                assert frame.evaluate("stageState.nodeName") == name
                assert frame.locator("#actor video.active").count() == 1
                assert frame.locator("#actor video.active").evaluate("v => v.readyState >= 2 && !v.paused")
            frame.wait_for_function("stageState.nodeIndex == null && stageState.action === 'idle'", timeout=10000)
            assert not frame.evaluate("stageState.errors")
        observe(stage)

        studio.goto(url + "/#live-test")
        studio.route("**/api/speech/preview", lambda route: route.fulfill(content_type="audio/wav", body=audio.getvalue()))
        studio.locator("#simAI").uncheck()
        studio.locator("#simText").fill("开始演练")
        studio.locator("#simSend").click()
        frame = next(f for f in studio.frames if "simulator=1" in f.url)
        observe(frame)
        studio.wait_for_function("document.querySelector('#simQueue').textContent === '可以发送互动。'")
        assert "节点演练" in studio.locator("#simMatch").inner_text()
        browser.close()


def main():
    exe = ROOT / "dist" / "大肥鱼.exe"
    with tempfile.TemporaryDirectory(prefix="whale-nodes-") as temp, socket.socket() as sock:
        folder = Path(temp)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        url = f"http://127.0.0.1:{port}"
        cfg = {"web_port": port, "open_ui": False, "auto_connect": False, "obs": {"auto_connect": False},
               "stage": {"roam_enabled": False}, "idle_performance": {"enabled": False}}
        (folder / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        proc = subprocess.Popen([str(exe), "--no-ui"], cwd=folder, env=dict(os.environ, WHALETALK_DATA_DIR=temp),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for _ in range(120):
                try:
                    with urlopen(url, timeout=1) as response:
                        assert 'nodeEditor' in response.read().decode()
                    break
                except OSError:
                    time.sleep(.25)
            verify(folder, url)
            print("PASS packaged node upload, ordering, persistence, timed switch, ended switch, live preview, simulated trigger and idle")
        finally:
            try:
                urlopen(Request(url+"/api/quit", headers={"X-BVB":"1"}, data=b"{}"), timeout=5).close()
            finally:
                proc.wait(timeout=30)


if __name__ == "__main__":
    main()
