import test_support  # isolate settings before importing application modules
import asyncio
import collections
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app_runtime import EventHub
from bili_adapter import BiliLive, MessageAdapter, QrLogin, parse_cookie
from brain import fill
from event_policy import Admission, EventWindows
from settings_store import overlay, read_settings, write_settings


class StorageTests(unittest.TestCase):
    def test_nested_patch_does_not_mutate_inputs(self):
        original = {'voice': {'key': 'private', 'volume': 80}, 'actions': [1]}
        patch_data = {'voice': {'volume': 40}, 'actions': [2]}
        result = overlay(original, patch_data)
        result['actions'].append(3)
        self.assertEqual(original['voice']['volume'], 80)
        self.assertEqual(result['voice']['key'], 'private')
        self.assertEqual(patch_data['actions'], [2])

    def test_corrupt_settings_kept_for_recovery(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.json'
            path.write_text('{broken', encoding='utf-8')
            self.assertEqual(read_settings(path), {})
            backups = list(Path(folder).glob('*.broken'))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text('utf-8'), '{broken')
            write_settings(path, {'schema_version': 14, 'name': '大肥鱼'})
            self.assertEqual(read_settings(path)['name'], '大肥鱼')
            self.assertEqual(list(Path(folder).glob('*.tmp')), [])

    def test_invalid_root_quarantined(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.json'
            path.write_text('[]', encoding='utf-8')
            self.assertEqual(read_settings(path), {})

    def test_template_cannot_traverse_objects(self):
        event = dict(name='源宝', value=12, value_known=False)
        self.assertEqual(fill('{name} / {missing} / {value}', event), '源宝 /  / 未知')
        self.assertEqual(fill('{name.__class__}', event), '')


class PolicyTests(unittest.TestCase):
    def test_expiry_uses_monotonic_clock(self):
        policy = Admission()
        cfg = {'events': {'danmaku': {'enabled': True, 'cooldown_user': 8}}, 'filter': {}}
        event = dict(type='danmaku', uid='1', platform='bilibili', text='你好')
        with patch('event_policy.time.monotonic', return_value=100):
            self.assertIsNone(policy.check(event, cfg))
            self.assertEqual(policy.check(event, cfg), '冷却中')
            self.assertIsNone(policy.check(dict(event, platform='douyin'), cfg))
        with patch('event_policy.time.monotonic', return_value=109):
            self.assertIsNone(policy.check(event, cfg))

    def test_unknown_gift_value_stays_unknown_after_merge(self):
        window = EventWindows()
        first = dict(type='gift', uid='1', platform='douyin', name='源宝', gift='小花', num=1, value=None, value_known=False)
        with patch('event_policy.time.monotonic', return_value=10):
            window.add(first, 2)
            window.add(dict(first, value=1, value_known=True), 2)
        with patch('event_policy.time.monotonic', return_value=13):
            batch, = window.due()
        event = window.finish(batch, {})
        self.assertEqual(event['num'], 2)
        self.assertIsNone(event['value'])
        self.assertIs(event['value_known'], False)
        self.assertEqual(first['num'], 1)


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_old_connection_cannot_mark_new_session_connected(self):
        adapter = BiliLive(lambda event: None, lambda message: None)
        generation = adapter._generation
        await adapter.stop()
        adapter._transport_state(generation, True, 123, 456)
        self.assertFalse(adapter.connected)
        adapter._transport_state(adapter._generation, True, 789, 456)
        self.assertTrue(adapter.connected)
        self.assertEqual(adapter.room_id, 789)

    async def test_qr_confirmation_requires_session_cookie(self):
        qr = QrLogin()
        async def response(*args, **kwargs):
            return {'code': 0, 'url': 'https://example.test/?DedeUserID=1'}, {}
        qr._request = response
        with self.assertRaisesRegex(RuntimeError, '凭据'):
            await qr.poll('test-qr')

    async def test_qr_retains_percent_encoded_session(self):
        qr = QrLogin()
        async def response(*args, **kwargs):
            return {'code': 0, 'url': 'https://example.test/?SESSDATA=a%2Cb&bili_jct=c'}, {}
        qr._request = response
        code, _, cookie = await qr.poll('test-qr')
        self.assertEqual(code, 0)
        self.assertEqual(parse_cookie(cookie)['SESSDATA'], 'a%2Cb')

    async def test_message_adapter_keeps_nickname_and_text(self):
        received = []
        handler = MessageAdapter(received.append)
        handler._on_danmaku(None, SimpleNamespace(uid=7, uname='源宝', msg='跳个舞吧', dm_type=0, privilege_type=0))
        self.assertEqual(received[0]['name'], '源宝')
        self.assertEqual(received[0]['text'], '跳个舞吧')

    async def test_browser_messages_are_ordered(self):
        class Browser:
            closed = False
            def __init__(self): self.received = []
            async def send_str(self, payload):
                await asyncio.sleep(.001)
                self.received.append(json.loads(payload)['kind'])
            async def send_json(self, payload): self.received.append(payload['kind'])
            async def close(self, **kwargs): self.closed = True
        browser = Browser()
        app = SimpleNamespace(ws={browser}, history=collections.deque())
        hub = EventHub(app)
        for kind in ('stage_prepare', 'speak', 'speak_end'):
            hub.publish(kind, {})
        async with asyncio.timeout(1):
            while len(browser.received) < 3:
                await asyncio.sleep(.01)
        await hub.close()
        self.assertEqual(browser.received, ['stage_prepare', 'speak', 'speak_end', 'bye'])
        self.assertFalse(hub.tasks)


if __name__ == '__main__':
    unittest.main()
