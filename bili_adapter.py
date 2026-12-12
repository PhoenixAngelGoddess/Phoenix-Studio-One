"""大肥鱼 B站适配层，Copyright (c) 2026 git源宝.

Message decoding and transport are supplied by the separately licensed blivedm.
This module owns normalized events, session state and QR login workflow.
"""
import asyncio
import logging
import time
from http.cookies import SimpleCookie
from urllib.parse import urlsplit

import aiohttp
import blivedm

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36'
NAV = 'https://api.bilibili.com/x/web-interface/nav'
QR_ROOT = 'https://passport.bilibili.com/x/passport-login/web/qrcode/'
GUARD_NAMES = {1: '总督', 2: '提督', 3: '舰长'}
log = logging.getLogger('bili')


def parse_cookie(value):
    value = str(value or '').strip()
    if not value:
        return {}
    if '=' not in value:
        value = 'SESSDATA=' + value
    result = {}
    for fragment in value.split(';'):
        name, separator, content = fragment.partition('=')
        name = name.strip()
        if separator and name:
            result[name] = content.strip().strip('"').replace(',', '%2C')
    return result


def make_session(cookie_str):
    cookies = SimpleCookie()
    for name, content in parse_cookie(cookie_str).items():
        cookies[name] = content
        cookies[name].update(domain='.bilibili.com', path='/')
    jar = aiohttp.CookieJar()
    jar.update_cookies(cookies)
    return aiohttp.ClientSession(headers={'User-Agent': UA}, cookie_jar=jar,
                                 timeout=aiohttp.ClientTimeout(total=15))


class MessageAdapter(blivedm.BaseHandler):
    def __init__(self, publish):
        self.publish = publish

    def handle(self, client, command):
        if command.get('cmd') == 'LIKE_INFO_V3_CLICK':
            data = command.get('data') or {}
            self.publish(dict(type='like', uid=data.get('uid', 0), name=data.get('uname', '')))
        else:
            super().handle(client, command)

    def send(self, kind, message, **fields):
        name = getattr(message, 'uname', None) or getattr(message, 'username', '')
        self.publish(dict(type=kind, uid=message.uid, name=name, **fields))

    def _on_danmaku(self, client, message):
        self.send('danmaku', message, text=message.msg, emoticon=message.dm_type == 1,
                  guard_level=message.privilege_type)

    def _on_gift(self, client, message):
        paid = message.coin_type == 'gold'
        self.send('gift', message, gift=message.gift_name, num=message.num, paid=paid,
                  value=round(message.total_coin * .001, 2) if paid else 0, value_known=True)

    def _guard(self, message):
        self.send('guard', message, level=message.guard_level,
                  guard=GUARD_NAMES.get(message.guard_level, '舰长'),
                  num=message.num or 1, value=round(message.price * .001, 2))

    def _on_buy_guard(self, client, message):
        self._guard(message)

    def _on_user_toast_v2(self, client, message):
        if message.source != 2:
            self._guard(message)

    def _on_super_chat(self, client, message):
        self.send('superchat', message, text=message.message, price=message.price, value=float(message.price))

    def _on_interact_word_v2(self, client, message):
        if message.msg_type in (1, 2, 5):
            self.send('enter' if message.msg_type == 1 else 'follow', message)


class RoomTransport(blivedm.BLiveClient):
    def __init__(self, room, session, status):
        super().__init__(room, session=session)
        self.report = status

    async def _parse_ws_message(self, data):
        await super()._parse_ws_message(data)
        if len(data) >= 16 and int.from_bytes(data[8:12], 'big') in (3, 8):
            self.report(True, self.room_id, self.room_owner_uid)

    async def _on_ws_close(self):
        self.report(False, self.room_id, self.room_owner_uid)
        await super()._on_ws_close()


class BiliLive:
    def __init__(self, on_event, on_status):
        self.on_event, self.on_status = on_event, on_status
        self.client = self.session = None
        self.room_id = self.owner_uid = self.login_uid = None
        self.login_name = self.login_error = ''
        self.connected = False
        self._generation = 0

    def _publish(self, event):
        data = dict(event, platform='bilibili', owner_uid=self.owner_uid, ts=time.time())
        data['name'] = str(data.get('name', '')).strip()
        try:
            self.on_event(data)
        except Exception:
            log.exception('B站事件分发失败')

    def _transport_state(self, generation, connected, room, owner):
        if generation != self._generation:
            return
        changed = self.connected != connected
        self.connected, self.room_id, self.owner_uid = connected, room, owner
        if changed:
            self.on_status(f'B站弹幕通道已连接 {room}' if connected else 'B站连接已中断，等待自动重连')

    async def start(self, room_id, cookie):
        room = int(room_id)
        if room <= 0:
            raise ValueError('B站直播间号必须为正整数')
        await self.stop()
        generation = self._generation
        session = make_session(cookie)
        self.session, self.room_id = session, room
        try:
            if cookie:
                await self.refresh_login()
                self.on_status('B站账号：' + self.login_name if self.login_name else 'B站登录待核验：' + self.login_error)
            transport = RoomTransport(room, session, lambda *state: self._transport_state(generation, *state))
            transport.set_handler(MessageAdapter(self._publish))
            self.client = transport
            transport.start()
            self.on_status(f'正在连接 B站直播间 {room}，等待弹幕通道确认')
        except BaseException:
            await self.stop()
            raise

    async def stop(self):
        self._generation += 1
        transport, session = self.client, self.session
        self.client = self.session = None
        self.connected = False
        self.login_uid = None
        self.login_name = self.login_error = ''
        try:
            if transport is not None:
                await transport.stop_and_close()
        finally:
            if session is not None and not session.closed:
                await session.close()

    async def refresh_login(self):
        self.login_uid, self.login_name, self.login_error = None, '', ''
        try:
            async with self.session.get(NAV) as response:
                response.raise_for_status()
                payload = await response.json(content_type=None)
            account = payload.get('data') or {}
            if payload.get('code') == 0 and account.get('isLogin'):
                self.login_uid = account.get('mid')
                self.login_name = str(account.get('uname', ''))
            else:
                self.login_error = '登录已失效，请重新扫码'
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            self.login_error = '登录检查未完成，请检查网络后重试'


class QrLogin:
    async def _request(self, operation, **params):
        async with make_session('') as session:
            async with session.get(QR_ROOT + operation, params=params) as response:
                response.raise_for_status()
                result = await response.json(content_type=None)
                if result.get('code') != 0 or not isinstance(result.get('data'), dict):
                    raise RuntimeError('B站登录服务暂时不可用')
                cookies = {name: morsel.value for name, morsel in response.cookies.items()}
                return result['data'], cookies

    async def generate(self):
        data, _ = await self._request('generate')
        if not data.get('url') or not data.get('qrcode_key'):
            raise RuntimeError('B站未返回二维码')
        return data['url'], data['qrcode_key']

    async def poll(self, key):
        if not isinstance(key, str) or not key.strip() or len(key) > 256:
            raise ValueError('二维码凭据无效，请重新生成')
        data, cookies = await self._request('poll', qrcode_key=key)
        code = data.get('code', -1)
        if code:
            labels = {86101: '等待扫码', 86090: '已扫码，请在手机上确认', 86038: '二维码已过期'}
            return code, labels.get(code, '登录尚未完成'), ''
        if not cookies.get('SESSDATA'):
            # Keep the encoded value; decoded commas are invalid for this cookie.
            query = urlsplit(str(data.get('url', ''))).query
            allowed = {'DedeUserID', 'DedeUserID__ckMd5', 'SESSDATA', 'bili_jct'}
            for pair in query.split('&'):
                name, separator, value = pair.partition('=')
                if separator and name in allowed:
                    cookies[name] = value
        if not cookies.get('SESSDATA'):
            raise RuntimeError('扫码已确认，但未收到登录凭据，请重新扫码')
        return 0, '登录成功', '; '.join(name + '=' + value for name, value in cookies.items())
