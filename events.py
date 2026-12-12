"""Shared event identity and bounded duplicate suppression for live platforms."""
import collections
import time

PLATFORMS = {
    "douyin": "抖音",
    "tiktok": "TikTok",
    "bilibili": "B站",
    "kuaishou": "快手",
    "huya": "虎牙",
    "douyu": "斗鱼",
    "channels": "视频号",
    "xiaohongshu": "小红书",
    "yy": "YY",
    "taobao": "淘宝直播",
    "youtube": "YouTube",
    "afreecatv": "AfreecaTV",
    "twitch": "Twitch",
    "niconico": "Niconico",
}
# Platforms whose danmaku transport is implemented; the rest reserve their slot for adapters.
# bilibili/douyin go through their own protocol clients, the rest through webchat.WebChat.
PLATFORM_READY = {"bilibili", "douyin", "tiktok", "twitch", "youtube", "kuaishou",
                  "channels", "xiaohongshu", "taobao", "huya", "douyu", "yy", "afreecatv"}
# 画布渲染、DOM 抓不到文字的平台（Niconico）留作后续官方 API 接入
PLATFORM_CANVAS = {"niconico"}


def platform_ready(name):
    return name in PLATFORM_READY


def user_key(ev):
    # Missing IDs must not let unrelated people spend one another's song credits.
    uid = ev.get("uid")
    if uid not in (None, "", 0, "0"):
        return f"{ev.get('platform', 'bilibili')}:{uid}"
    return f"{ev.get('platform', 'bilibili')}:anonymous:{ev.get('event_id') or ev.get('raw_name') or ev.get('name', '')}"


class EventDeduper:
    def __init__(self, ttl=600, capacity=4096):
        self.ttl, self.capacity = ttl, capacity
        self.seen = collections.OrderedDict()

    def accept(self, ev):
        now = time.monotonic()
        while self.seen and (now - next(iter(self.seen.values())) > self.ttl or len(self.seen) > self.capacity):
            self.seen.popitem(last=False)
        ident = ev.get("event_id")
        if not ident or ev.get("test"):
            return True
        key = (ev.get("platform"), str(ident))
        if key in self.seen:
            return False
        self.seen[key] = now
        while len(self.seen) > self.capacity:
            self.seen.popitem(last=False)
        return True
