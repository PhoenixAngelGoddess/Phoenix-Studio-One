import test_support  # isolate settings before importing application modules
"""Isolated synthetic events only. No platform login, API fees or real gifts."""
import asyncio
import copy
import gzip
import logging
import os
import tempfile
import unittest
from unittest.mock import AsyncMock
from types import SimpleNamespace

_data = tempfile.TemporaryDirectory(prefix="whaletalk-unit-")
os.environ["WHALETALK_DATA_DIR"] = _data.name

from aiohttp.test_utils import TestClient, TestServer
import config
import obs
import tts
from douyin import DouyinLive, room_url
from douyin_protocol import Decoder, fields
from events import EventDeduper, user_key
from main import App, build_web
from pipeline import Pipeline, describe


def varint(n):
    result = bytearray()
    while n > 127:
        result.append((n & 127) | 128)
        n >>= 7
    result.append(n)
    return bytes(result)


def wire(**kwargs):
    result = b""
    for key, value in kwargs.items():
        num = int(key[1:])
        if isinstance(value, str):
            value = value.encode()
        if isinstance(value, bytes):
            result += varint(num << 3 | 2) + varint(len(value)) + value
        else:
            result += varint(num << 3) + varint(value)
    return result


def user(uid=123, name="同名观众"):
    return wire(f1=uid, f3=name)


def gift(count=1, end=0, group=99):
    return wire(f2=10, f5=count, f7=user(), f9=end, f11=group,
                f15=wire(f10=1, f12=1, f16="小心心"))


def frame(method, payload, msg_id=999):
    msg = wire(f1=method, f2=payload, f3=msg_id)
    response = wire(f1=msg)
    return wire(f6="gzip", f8=gzip.compress(response))


def tearDownModule():
    logging.shutdown()
    for handler in list(logging.getLogger().handlers):
        if isinstance(handler, logging.FileHandler):
            logging.getLogger().removeHandler(handler)
    _data.cleanup()


class ProtocolTests(unittest.TestCase):
    def test_room_url(self):
        for value in ("12345", "https://live.douyin.com/12345", "直播 https://live.douyin.com/12345?x=1"):
            self.assertEqual(room_url(value), "https://live.douyin.com/12345")
        for value in ("https://evil.test/123", "https://live.douyin.com.evil.test/123", "123?x=1", "https://v.douyin.com/abc/"):
            with self.assertRaises(ValueError):
                room_url(value)

    def test_numeric_and_string_identity(self):
        d = Decoder()
        for uid in (9223372036854775807, "9223372036854775807"):
            ev = d.message("WebcastChatMessage", wire(f2=user(uid), f3="你好"))
            self.assertEqual(ev["uid"], "9223372036854775807")
            self.assertEqual(ev["text"], "你好")

    def test_gzip_frame_and_message_id(self):
        ev = Decoder().frame(frame("WebcastChatMessage", wire(f2=user(), f3="你好")))[0]
        self.assertEqual(ev["event_id"], "WebcastChatMessage:999")
        self.assertEqual(ev["platform"], "douyin")

    def test_gift_count_is_incremental_and_final_not_duplicated(self):
        d = Decoder()
        result = [d.message("WebcastGiftMessage", gift(n, end)) for n, end in ((1, 0), (2, 0), (2, 1), (2, 1))]
        self.assertEqual([x["num"] for x in result if x], [1, 1])
        self.assertIsNone(result[-1])
        self.assertIsNone(result[0]["value"])
        self.assertFalse(result[0]["value_known"])
        self.assertIn("抖币", describe(result[0]))
        self.assertNotIn("免费", describe(result[0]))

    def test_no_group_only_final(self):
        d = Decoder()
        self.assertIsNone(d.message("WebcastGiftMessage", gift(3, 0, 0)))
        self.assertEqual(d.message("WebcastGiftMessage", gift(3, 1, 0))["num"], 3)

    def test_social_share_not_follow(self):
        d = Decoder()
        self.assertIsNone(d.message("WebcastSocialMessage", wire(f2=user(), f4=3)))
        self.assertEqual(d.message("WebcastSocialMessage", wire(f2=user(), f4=1))["type"], "follow")

    def test_leave_not_enter(self):
        self.assertIsNone(Decoder().message("WebcastMemberMessage", wire(f2=user(), f10=2)))

    def test_likes_and_control(self):
        d = Decoder()
        self.assertEqual(d.message("WebcastLikeMessage", wire(f5=user()))["type"], "like")
        self.assertEqual(d.message("WebcastControlMessage", wire(f2=3))["type"], "room_end")
        self.assertIsNone(d.message("WebcastUnknownMessage", b""))

    def test_invalid_frames(self):
        for value in (b"\x80", b"\x00", b"\x0a\xff", b"\x0f"):
            with self.assertRaises(ValueError):
                fields(value)

    def test_bounded_dedup_platform_isolation(self):
        d = EventDeduper(capacity=2)
        ev = {"event_id": "one", "platform": "bilibili"}
        self.assertTrue(d.accept(ev))
        self.assertFalse(d.accept(ev))
        self.assertTrue(d.accept(dict(ev, platform="douyin")))
        self.assertTrue(d.accept(dict(ev, event_id="two")))
        self.assertEqual(len(d.seen), 2)


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cfg = copy.deepcopy(config.DEFAULTS)
        self.messages = []
        self.app = SimpleNamespace(cfg=self.cfg, push=lambda *x: self.messages.append(x),
                                   player=SimpleNamespace(music_progress=lambda: (0, 0)))
        self.app.idle = SimpleNamespace(interrupt=lambda: None)
        self.app.pipe = Pipeline(self.app)

    def event(self, platform, kind="danmaku", **kw):
        return dict(platform=platform, uid="123", name="同名观众", type=kind, text="hello", **kw)

    async def test_cooldowns_are_separate(self):
        self.app.pipe.on_event(self.event("bilibili"))
        self.app.pipe.on_event(self.event("douyin"))
        self.app.pipe.on_event(self.event("douyin"))
        self.assertEqual(len(self.app.pipe.jobs), 2)
        self.assertEqual(self.messages[-1][1]["skip"], "冷却中")

    async def test_gift_and_enter_merging_separate(self):
        for p in ("bilibili", "douyin"):
            self.app.pipe.on_event(self.event(p, "gift", gift="小花花", num=1, value=1, paid=True))
            self.app.pipe.on_event(self.event(p, "enter"))
        self.assertEqual(len(self.app.pipe.merging), 4)

    async def test_unknown_value_not_free_or_rmb(self):
        self.cfg["events"]["gift"]["thank_free"] = False
        ev = Decoder().message("WebcastGiftMessage", gift())
        self.app.pipe.on_event(ev)
        self.assertEqual(len(self.app.pipe.merging), 1)
        self.cfg["events"]["gift"]["min_value"] = 1
        self.app.pipe.on_event(dict(ev))
        self.assertIn("价值未知", self.messages[-1][1]["skip"])


class AppTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = App()
        self.app.cfg = copy.deepcopy(config.DEFAULTS)
        self.client = TestClient(TestServer(build_web(self.app)))
        await self.client.start_server()

    async def asyncTearDown(self):
        for task in self.app.pipe.tasks:
            task.cancel()
        await asyncio.gather(*self.app.pipe.tasks, return_exceptions=True)
        await self.app.disconnect()
        await self.app.brain.close()
        self.app.obs.disconnect()
        await self.client.close()

    async def post(self, path, data):
        return await self.client.post(path, json=data, headers={"X-BVB": "1"})

    async def test_old_config_preserved(self):
        cfg = config.merge(config.DEFAULTS, {"room_id": 987, "bili_cookie": "private", "ai": {"persona": "old"}})
        self.assertEqual(cfg["room_id"], 987)
        self.assertEqual(cfg["ai"]["persona"], "old")
        self.assertFalse(cfg["douyin"]["enabled"])

    async def test_config_roundtrip_and_validation(self):
        r = await self.post("/api/config", {"douyin": {"enabled": True, "room_id": "https://live.douyin.com/12345"}})
        self.assertEqual(r.status, 200)
        r = await self.client.get("/api/config")
        self.assertTrue((await r.json())["douyin"]["enabled"])
        r = await self.post("/api/config", {"douyin": {"room_id": "https://evil.test/1"}})
        self.assertEqual(r.status, 400)
        self.assertIn("12345", self.app.cfg["douyin"]["room_id"])

    async def test_api_key_is_redacted_and_preserved(self):
        self.app.cfg["ai"]["openai_key"] = "sk-secret"
        r = await self.client.get("/api/config")
        body = await r.json()
        self.assertEqual(body["ai"]["openai_key"], "")
        self.assertTrue(body["ai"]["_openai_logged_in"])
        r = await self.post("/api/config", {"ai": {"openai_key": "", "max_chars": 42}})
        self.assertEqual(r.status, 200)
        self.assertEqual(self.app.cfg["ai"]["openai_key"], "sk-secret")
        r = await self.post("/api/ai/key", {"key": ""})
        self.assertEqual(r.status, 200)
        self.assertEqual(self.app.cfg["ai"]["openai_key"], "")

    async def test_connect_missing_room_and_unknown(self):
        r = await self.post("/api/live/connect", {})
        self.assertEqual(r.status, 400)
        r = await self.post("/api/live/connect", {"platform": "other"})
        self.assertEqual(r.status, 400)
        r = await self.client.get("/api/live/status")
        self.assertEqual(set((await r.json())["platforms"]), {"bilibili", "douyin"})

    async def test_diagnostics_and_obs_unavailable_are_actionable(self):
        r = await self.client.get("/api/diagnostics")
        self.assertEqual(r.status, 200)
        checks = (await r.json())["checks"]
        self.assertIn("obs", checks)
        self.assertIn("piper_models", checks)
        r = await self.post("/api/obs/connect", {})
        self.assertIn(r.status, (200, 500))

    async def test_piper_backend_detects_local_voice(self):
        c = copy.deepcopy(config.DEFAULTS["tts"])
        c["backend"] = "piper"
        c["piper_model"] = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "voices", "zh_CN-huayan-medium.onnx"))
        self.assertEqual(tts.SpeechEngine().backend(c), "piper")

    async def test_enabled_piper_keeps_display_heartbeat_running(self):
        self.app.cfg["tts"]["enabled"] = True
        self.app.engine.active = "piper"
        self.app.engine.alive = AsyncMock(return_value=True)
        self.app.obs_status = lambda: {"connected": False}
        ws = await self.client.ws_connect("/ws")
        await ws.receive_json()
        task = asyncio.create_task(self.app.status_loop())
        try:
            first = await asyncio.wait_for(ws.receive_json(), 3)
            second = await asyncio.wait_for(ws.receive_json(), 3)
            self.assertEqual(first["kind"], "status")
            self.assertEqual(second["kind"], "status")
            self.assertIn("已配置", second["status"]["engine"])
            self.assertFalse(task.done())
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await ws.close()

    async def test_both_connect_and_individual_disconnect(self):
        self.app.cfg["room_id"] = 123
        self.app.cfg["douyin"] = {"enabled": True, "room_id": "456"}
        self.app.bili.start = AsyncMock()
        self.app.douyin.start = AsyncMock()
        self.app.bili.stop = AsyncMock()
        self.app.douyin.stop = AsyncMock()
        await self.app.connect()
        self.app.bili.start.assert_awaited_once_with(123, "")
        self.app.douyin.start.assert_awaited_once()
        await self.app.disconnect("douyin")
        self.app.douyin.stop.assert_awaited_once()
        self.app.bili.stop.assert_not_awaited()

    async def test_historical_browser_events_not_processed(self):
        seen = []
        live = DouyinLive(seen.append, lambda _: None)
        live._frame(frame("WebcastChatMessage", wire(f1=wire(f4=1), f2=user(), f3="历史消息")))
        self.assertEqual(seen, [])

    async def test_simulation_explicit_and_platform_events(self):
        for platform in ("bilibili", "douyin"):
            r = await self.post("/api/test_event", {"platform": platform, "type": "danmaku", "name": "模拟观众", "text": "测试"})
            self.assertEqual(r.status, 200)
        history = [x for x in self.app.history if x["kind"] == "event"]
        self.assertEqual({x["platform"] for x in history}, {"bilibili", "douyin"})
        self.assertTrue(all(x["test"] for x in history))
        r = await self.post("/api/test_event", {"platform": "douyin", "type": "guard"})
        self.assertEqual(r.status, 400)

    async def test_decoded_event_to_reply_audio_and_overlay(self):
        for ec in self.app.cfg["events"].values():
            ec["mode"] = "template"
        self.app.cfg["events"]["danmaku"]["cooldown_user"] = 0
        import numpy as np
        spoken = []
        async def synth(cfg, text):
            pcm = (np.sin(np.arange(3200) * .1) * 2000).astype(np.int16).reshape(-1, 1)
            return pcm, 16000
        self.app.engine.synth = synth
        self.app.player.play_blocking = lambda pcm, sr, dev, volume, cancel_event=None: spoken.append((len(pcm), sr))
        ws = await self.client.ws_connect("/ws")
        await ws.receive_json()
        self.app.pipe.start()
        dy = Decoder().frame(frame("WebcastChatMessage", wire(f2=user(), f3="模拟弹幕")))[0]
        dy["test"] = True
        self.app.on_event(dy)
        self.app.on_event(dict(dy, platform="bilibili", event_id="bili-test"))
        replies, speaks = [], []
        async with asyncio.timeout(8):
            while len(spoken) < 2 or len(speaks) < 2:
                msg = await ws.receive_json()
                if msg["kind"] == "reply": replies.append(msg)
                if msg["kind"] == "speak": speaks.append(msg)
        self.assertEqual({x["platform"] for x in replies}, {"bilibili", "douyin"})
        self.assertTrue(all(x["audio_available"] and x["dur"] for x in speaks))
        await ws.close()

    async def test_browser_frame_receiver_and_stream_end(self):
        events, statuses = [], []
        live = DouyinLive(events.append, statuses.append)
        live.room_id = "123"
        live._frame(frame("WebcastChatMessage", wire(f2=user(), f3="模拟")))
        self.assertTrue(live.connected)
        self.assertEqual(live.received, 1)
        live._frame(frame("WebcastControlMessage", wire(f2=3)))
        self.assertFalse(live.connected)
        self.assertIn("结束", live.state)


if __name__ == "__main__":
    unittest.main()
