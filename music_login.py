"""Official-site login in an application-owned persistent Edge profile only."""
import asyncio
import contextlib
from pathlib import Path

import config


class MusicLogin:
    def __init__(self, music):
        self.music=music
        self.context=None
        self.task=None
        self.lock=asyncio.Lock()
        self.seen=''

    async def open(self):
        if self.context:
            pages=self.context.pages
            if pages:
                await pages[0].bring_to_front();return
        if self.task and not self.task.done():return
        self.music.login_state='正在打开网易云登录窗口';self.music.push()
        self.task=asyncio.create_task(self._run())

    async def _run(self):
        driver=None
        try:
            from playwright.async_api import async_playwright
            driver=await async_playwright().start()
            profile=Path(config.BASE_DIR)/'browser-profile'/'netease'
            self.context=await driver.chromium.launch_persistent_context(str(profile),channel='msedge',headless=False,no_viewport=True,args=['--mute-audio','--window-size=1050,800'])
            page=self.context.pages[0] if self.context.pages else await self.context.new_page()
            await page.goto('https://music.163.com/',wait_until='domcontentloaded',timeout=45000)
            self.music.login_state='请在网易云官方窗口点击登录并扫码';self.music.push()
            while not page.is_closed():
                await self.capture()
                await asyncio.sleep(3)
        except asyncio.CancelledError:raise
        except Exception:
            self.music.login_error='网易云登录窗口未能打开或已关闭，请重试；需安装 Microsoft Edge'
            self.music.push()
        finally:
            if self.context:
                with contextlib.suppress(Exception):await self.context.close()
            self.context=None
            if driver:
                with contextlib.suppress(Exception):await driver.stop()

    async def capture(self):
        async with self.lock:
            if not self.context:return False
            try:values=await self.context.cookies('https://music.163.com/')
            except Exception:return False
            cookie=self.music.auth_cookie('; '.join(f"{c['name']}={c['value']}" for c in values))
            if not cookie or cookie==self.seen:return False
            self.seen=cookie
            await self.music.accept_cookie(cookie)
            return True

    async def close(self,clear=False):
        if clear and self.context:
            with contextlib.suppress(Exception):await self.context.clear_cookies()
        if self.task:
            self.task.cancel()
            with contextlib.suppress(asyncio.CancelledError,Exception):await self.task
        self.task=None;self.seen=''
        if clear:
            # Remove only this application's music-site cookies, even if its window was closed.
            import sqlite3
            path=Path(config.BASE_DIR)/'browser-profile'/'netease'/'Default'/'Network'/'Cookies'
            if path.exists():
                with contextlib.suppress(sqlite3.Error):
                    with sqlite3.connect(path) as db:db.execute("DELETE FROM cookies WHERE host_key='music.163.com' OR host_key='.music.163.com'")
