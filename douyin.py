"""Managed Edge window: observe the actual page's incoming WebSocket frames."""
import asyncio
import contextlib
import os
import re
import time
from urllib.parse import urlsplit

import config
from douyin_protocol import Decoder


def room_url(value):
    value = str(value or "").strip()
    if re.fullmatch(r"\d{1,24}", value):
        return "https://live.douyin.com/" + value
    match = re.search(r"https://live\.douyin\.com/\d{1,24}(?:[/?#][^\s]*)?", value)
    if match:
        url = urlsplit(match.group())
        if url.hostname == "live.douyin.com" and re.fullmatch(r"/\d{1,24}/?", url.path):
            return "https://live.douyin.com/" + url.path.strip("/")
    raise ValueError("请填抖音网页版直播间号，或 https://live.douyin.com/数字；短分享链接请先在浏览器打开后复制完整地址")


class DouyinLive:
    def __init__(self, on_event, on_status):
        self.on_event, self.on_status = on_event, on_status
        self.connected = False
        self.state = "未连接"
        self.room_id = ""
        self.task = None
        self.context = None
        self.page = None
        self.decoder = Decoder()
        self.frames = 0
        self.received = 0
        self.last_message = 0
        self.reconnects = 0
        self._settings = {}
        self._sockets = set()
        self._first_packet = False
        self._ended = False
        self.started_at = time.time()
        self.login_state = '尚未检查'
        self.on_room = None

    def _status(self, msg):
        self.state = msg
        self.on_status("抖音：" + msg)

    async def start(self, settings):
        url=room_url(settings.get('room_id'))
        if self.page and not self.page.is_closed():
            self._settings=dict(settings or {})
            self.room_id=url.rsplit('/',1)[-1]
            self.started_at=time.time();self.decoder=Decoder()
            self._first_packet=self.connected=self._ended=False
            self._sockets.clear();self.last_message=0
            await self.page.goto(url,wait_until='domcontentloaded',timeout=45000)
            if not self.connected:self._status('正在连接直播间 '+self.room_id)
            return
        await self.stop()
        self._settings = dict(settings or {})
        url = room_url(settings.get("room_id"))
        self.room_id = url.rsplit("/", 1)[-1]
        self.decoder = Decoder()
        self.frames = self.received = 0
        self.reconnects = 0
        self._first_packet = self._ended = False
        self.started_at = time.time()
        self._status("正在打开直播窗口…")
        self.task = asyncio.create_task(self._run(url))

    async def open_login(self, settings):
        if await self.show():return
        await self.stop()
        self._settings=dict(settings or {})
        self.room_id='';self._ended=self._first_packet=False
        self.task=asyncio.create_task(self._run('https://live.douyin.com/'))
        self._status('请在抖音窗口扫码，再打开自己的直播间')

    async def _check_session(self):
        try:
            cookies=await self.context.cookies('https://live.douyin.com/')
            saved=any(c['name'] in ('sessionid','sessionid_ss') and c['value'] for c in cookies)
            self.login_state='已检测到登录会话' if saved else '未检测到登录会话，请在窗口扫码'
        except Exception:self.login_state='登录会话暂未检查'

    def _attach_page(self,page):
        self.page=page
        page.on('websocket',self._websocket)

    async def _run(self, url):
        driver = None
        try:
            from playwright.async_api import async_playwright
            driver = await async_playwright().start()
            profile = os.path.join(config.BASE_DIR, "browser-profile", "douyin")
            self.context = await driver.chromium.launch_persistent_context(
                profile, channel="msedge", headless=False, no_viewport=True,
                args=["--mute-audio", "--window-size=1080,780"],
            )
            self.context.on('page',self._attach_page)
            self._attach_page(self.context.pages[0] if self.context.pages else await self.context.new_page())
            # Keep the listener alive while the user completes a normal login/captcha.
            try:
                await self.page.goto(url, wait_until="domcontentloaded", timeout=45000)
            except Exception:
                if self.page.is_closed():
                    raise RuntimeError("直播窗口已关闭")
                self._status("页面加载较慢，请在抖音窗口检查网络或登录")
            if not self._first_packet and self.room_id:
                self._status("等待直播消息；如需登录，请在抖音窗口完成")
            tick = 0
            max_reconnects = max(0, int(self._settings.get("max_reconnects", 5)))
            idle_timeout = max(30, int(self._settings.get("idle_timeout", 120)))
            auto_reconnect = bool(self._settings.get("auto_reconnect", True))
            while not self.page.is_closed() and not self._ended:
                await asyncio.sleep(1)
                tick += 1
                if tick % 3 == 0:
                    await self._check_session()
                    match=re.fullmatch(r'https://live\.douyin\.com/(\d{1,24})/?(?:[?#].*)?',self.page.url)
                    if match and match[1]!=self.room_id:
                        self.room_id=match[1];self.started_at=time.time()
                        if self.on_room:self.on_room(self.room_id)
                        if not self.connected:self._status('正在检测直播数据 '+self.room_id)
                if tick == 45 and not self._first_packet and self.room_id:
                    self._status("尚未收到直播数据，请确认正在直播并完成页面登录/验证")
                if (auto_reconnect and self.room_id and (self._first_packet or self.frames)
                        and time.time() - (self.last_message or self.started_at) >= idle_timeout
                        and self.reconnects < max_reconnects):
                    self.reconnects += 1
                    self._status(f"消息超时，正在重新加载直播页（第 {self.reconnects}/{max_reconnects} 次）")
                    self._first_packet = False
                    self.last_message = 0
                    self._sockets.clear()
                    try:
                        await self.page.reload(wait_until="domcontentloaded", timeout=45000)
                    except Exception as exc:
                        self._status(f"重连失败：{str(exc).splitlines()[0][:120]}")
            if not self._ended:
                self._status("直播窗口已关闭")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            msg = str(exc).splitlines()[0][:180]
            if "Executable doesn't exist" in str(exc) or "msedge" in str(exc).lower():
                msg = "无法启动 Microsoft Edge，请安装 Edge 后重试"
            self._status("连接失败：" + msg)
        finally:
            self.connected = False
            if self.context:
                with contextlib.suppress(Exception):
                    await self.context.close()
                self.context = None
            if driver:
                with contextlib.suppress(Exception):
                    await driver.stop()
            self._sockets.clear()

    def _websocket(self, ws):
        host = urlsplit(ws.url).hostname or ""
        if not ((host.endswith(".douyin.com") or host.endswith(".douyinvod.com"))
                and "/webcast/im/" in urlsplit(ws.url).path):
            return
        self._sockets.add(ws)
        if not self.connected:self._status('弹幕通道已打开，等待直播数据')
        ws.on("framereceived", self._frame)
        ws.on("close", lambda: self._closed(ws))

    def _closed(self, ws):
        self._sockets.discard(ws)
        if not self._sockets and not self._ended:
            self.connected = False
            self._status("消息连接断开，等待抖音页面自动重连")

    def _frame(self, data):
        if self._ended:
            return
        self.frames += 1
        previous_messages = self.decoder.messages
        try:
            events = self.decoder.frame(data)
        except (ValueError, OSError, EOFError, TypeError):
            return
        if self.decoder.messages == previous_messages:
            return
        self.last_message = time.time()
        if not self.connected:
            self.connected = self._first_packet = True
            self._status("已连接 " + self.room_id)
        for ev in events:
            if ev["type"] == "room_end":
                self._ended = True
                self.connected = False
                self._status("直播已结束")
                return
            source_time = ev.get("source_time", 0)
            if source_time > 10**12:
                source_time /= 1000
            if source_time and source_time < self.started_at - 10:
                continue  # do not award credits for the page's historical gifts
            self.received += 1
            self.on_event(ev)

    async def show(self):
        if self.page and not self.page.is_closed():
            await self.page.bring_to_front()
            return True
        return False

    async def stop(self):
        if self.task:
            self.task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.wait_for(self.task, 8)
            self.task = None
        self.connected = False
        self._sockets.clear()
        self.state = "未连接"
