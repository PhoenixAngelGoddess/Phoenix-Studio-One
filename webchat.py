"""Phoenix Studio One · 通用网页弹幕适配器。

思路：每个平台都用自己的 Edge 窗口（独立 profile，登录状态可保留），
在真实直播间页面上轮询弹幕列表的 DOM，抽成统一事件交给 pipeline。
各平台的差异全部放在 web/platforms/chat_profiles.json 里，改选择器不用改代码。
"""
import asyncio
import json
import os
import re
import time

import config

PROFILE_PATH = os.path.join(config.WEB_DIR, "platforms", "chat_profiles.json")
# 自检脚本用无头模式；正式运行时是可见窗口，方便用户扫码登录
HEADLESS = os.environ.get("PHOENIX_WEBCHAT_HEADLESS") == "1"

# 页面内执行：优先用 profile 给的选择器，取不到就按结构自动找弹幕容器。
OBSERVE_JS = r"""
(cfg) => {
  const out = [];
  const seen = window.__psSeen || (window.__psSeen = new WeakSet());
  const pick = (root, list) => {
    for (const s of list || []) {
      try { const el = root.querySelector(s); if (el) return el; } catch (e) {}
    }
    return null;
  };
  const text = (el) => el ? (el.innerText || el.textContent || '').trim() : '';
  let rows = [];
  for (const s of cfg.row || []) {
    try { rows = [...document.querySelectorAll(s)]; } catch (e) { rows = []; }
    if (rows.length) break;
  }
  if (!rows.length) {
    // 结构兜底：找子节点最多、类名像聊天区的容器
    let box = null, best = 0;
    for (const el of document.querySelectorAll('div,ul,section,main')) {
      const n = el.children.length;
      if (n < 4) continue;
      const cls = String(el.className || '') + ' ' + String(el.id || '');
      if (/nav|header|footer|toolbar|player|video|gift|rank|list-title/i.test(cls)) continue;
      const score = n * (/chat|comment|danmu|barrage|msg|message|bullet/i.test(cls) ? 4 : 1);
      if (score > best) { best = score; box = el; }
    }
    if (box) rows = [...box.children];
  }
  for (const row of rows.slice(-60)) {
    if (seen.has(row)) continue;
    seen.add(row);
    const nameEl = pick(row, cfg.name);
    const textEl = pick(row, cfg.text);
    let name = text(nameEl);
    let body = text(textEl);
    if (!body) {
      const lines = text(row).split('\n').map(s => s.trim()).filter(Boolean);
      if (!lines.length) continue;
      body = lines[lines.length - 1];
      if (!name && lines.length > 1) name = lines[0];
    }
    name = name.replace(/[:：]\s*$/, '').slice(0, 40);
    body = body.replace(/^[:：]\s*/, '').slice(0, 300);
    if (!body) continue;
    out.push({ name: name || '观众', text: body });
  }
  return out.slice(-30);
}
"""


def load_profiles():
    try:
        with open(PROFILE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def resolve_url(profile, room):
    room = str(room or "").strip()
    if not room:
        raise ValueError("请填写直播间号或直播地址")
    if re.match(r"^https?://", room):
        host = profile.get("host", "")
        if host and host not in room:
            raise ValueError(profile.get("url_hint") or f"请填写 {host} 的直播地址")
        return room
    if not profile.get("url_tpl"):
        raise ValueError(profile.get("url_hint") or "请填写直播地址")
    return profile["url_tpl"].replace("{room}", room)


class WebChat:
    """一个平台一个窗口，一套轮询；12 个平台共用同一份实现。"""

    def __init__(self, platform, profile, on_event, push):
        self.platform = platform
        self.profile = profile or {}
        self.on_event = on_event
        self.push = push
        self.state = "未连接"
        self.connected = False
        self.room_id = ""
        self.url = ""
        self.frames = 0          # 已抓到的弹幕行数
        self.received = 0
        self.last_message = 0
        self.task = None
        self.context = None
        self.page = None
        self.last_error = ""
        self.login_state = "尚未检查"
        self._stopping = False

    # ---------- 状态 ----------
    def info(self):
        return {"state": self.state, "connected": self.connected, "room_id": self.room_id,
                "frames": self.frames, "received": self.received, "danmaku": self.frames,
                "last_event": self.last_message, "last_danmaku": self.last_message,
                "login_state": self.login_state, "url": self.url,
                "error": self.last_error, "mode": "web"}

    def _set(self, state, event=None):
        self.state = state
        label = self.profile.get("name", self.platform)
        self.push("log", {"level": "info" if event != "error" else "error",
                          "msg": f"{label}：{state}"})

    # ---------- 生命周期 ----------
    async def start(self, room):
        await self.stop()
        self.url = resolve_url(self.profile, room)
        self.room_id = str(room).strip()
        self.frames = self.received = self.last_message = 0
        self.last_error = ""
        self.connected = False
        self._set("正在打开直播窗口…")
        self.task = asyncio.create_task(self._run(self.url))

    async def open_page(self, room=""):
        """打开平台首页/登录页，让用户先完成扫码登录。"""
        await self.stop()
        self.url = resolve_url(self.profile, room) if str(room).strip() else self.profile.get("home", "")
        self.room_id = str(room).strip()
        self.frames = self.received = 0
        self.connected = False
        self._set("请在窗口内登录，然后选中直播间")
        self.task = asyncio.create_task(self._run(self.url, watch=False))

    async def show(self):
        if self.page and not self.page.is_closed():
            try:
                await self.page.bring_to_front()
                return True
            except Exception:
                return False
        return False

    async def stop(self):
        self._stopping = True
        task, self.task = self.task, None
        if task and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        self.page = None
        if self.context:
            try:
                await self.context.close()
            except Exception:
                pass
        self.context = None
        if self.connected or self.state not in ("未连接",):
            self.connected = False
            self._set("未连接")
        self._stopping = False

    # ---------- 主循环 ----------
    async def _run(self, url, watch=True):
        driver = None
        try:
            from playwright.async_api import async_playwright
            driver = await async_playwright().start()
            profile_dir = os.path.join(config.BASE_DIR, "browser-profile", "web-" + self.platform)
            self.context = await driver.chromium.launch_persistent_context(
                profile_dir, channel="msedge", headless=HEADLESS, no_viewport=True,
                args=["--mute-audio", "--window-size=1080,780"],
            )
            self.page = self.context.pages[0] if self.context.pages else await self.context.new_page()
            try:
                await self.page.goto(url, wait_until="domcontentloaded", timeout=45000)
            except Exception as exc:
                self.last_error = str(exc).splitlines()[0][:160]
                self._set("页面加载失败，请在窗口里手动打开直播间", "error")
            self.login_state = "请在窗口内登录" if self.profile.get("login") else "无需登录"
            self._set("页面已打开，等待弹幕…" if watch else "窗口已打开")

            quiet = 0
            while not self.page.is_closed():
                await asyncio.sleep(0.7)
                if self._stopping:
                    break
                try:
                    rows = await self.page.evaluate(OBSERVE_JS, {
                        "row": self.profile.get("row", []),
                        "name": self.profile.get("name", []),
                        "text": self.profile.get("text", []),
                    })
                except Exception:
                    rows = []
                    quiet += 1
                    if quiet % 20 == 1:
                        self._set("页面暂时不可读取，保持在窗口内即可")
                    if quiet > 60:
                        self._set("页面无响应，请重新连接", "error")
                        break
                    continue
                quiet = 0
                if rows:
                    if not self.connected:
                        self.connected = True
                        self._set("已连接，正在接收弹幕")
                    for row in rows:
                        self.frames += 1
                        self.received += 1
                        self.last_message = time.time()
                        self.on_event({"platform": self.platform, "type": "danmaku",
                                       "name": row.get("name") or "观众", "text": row.get("text", ""),
                                       "event_id": f"{self.platform}-{int(time.time()*1000)}-{self.frames}"})
                else:
                    self.login_state = _login_hint(self.profile, self.login_state, self.frames)
            if not self._stopping:
                self.connected = False
                self._set("直播窗口已关闭")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.last_error = str(exc).splitlines()[0][:200]
            self._set("适配器异常：" + self.last_error, "error")
        finally:
            if driver:
                try:
                    await driver.stop()
                except Exception:
                    pass


def _login_hint(profile, current, frames):
    if frames:
        return current
    if profile.get("login"):
        return "尚未抓到弹幕：若页面提示登录，请在该窗口扫码后重试"
    return "尚未抓到弹幕：请确认直播间正在直播，且页面能看到聊天区"


class WebChatHub:
    """统一管理 12 个网页平台。"""

    def __init__(self, on_event, push, profiles=None):
        self.on_event = on_event
        self.push = push
        self.profiles = profiles if profiles is not None else load_profiles()
        self.chats = {pid: WebChat(pid, prof, on_event, push)
                      for pid, prof in self.profiles.items()
                      if isinstance(prof, dict) and not prof.get("canvas")}

    def status(self):
        return {pid: chat.info() for pid, chat in self.chats.items()}

    async def start(self, platform, room):
        chat = self.chats.get(platform)
        if not chat:
            raise KeyError(platform)
        await chat.start(room)

    async def stop(self, platform=None):
        for pid, chat in self.chats.items():
            if platform in (None, pid):
                await chat.stop()

    async def show(self, platform):
        chat = self.chats.get(platform)
        return await chat.show() if chat else False

    async def open_page(self, platform, room=""):
        chat = self.chats.get(platform)
        if not chat:
            raise KeyError(platform)
        await chat.open_page(room)
