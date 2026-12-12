"""Read only the known fields of Douyin browser WebSocket messages.

Independent wire-format reader: no generated SDK, signing code or third-party
connector is bundled. Unknown fields are skipped. Authentication/ACK/heartbeats
remain the responsibility of the real Douyin web page.
"""
import collections
import gzip
import io
import time

MAX_FRAME = 8 * 1024 * 1024


def _varint(data, pos):
    value = 0
    for shift in range(0, 70, 7):
        if pos >= len(data):
            raise ValueError("truncated varint")
        b = data[pos]
        pos += 1
        value |= (b & 127) << shift
        if not b & 128:
            return value, pos
    raise ValueError("varint too long")


def fields(data):
    if not isinstance(data, bytes) or len(data) > MAX_FRAME:
        raise ValueError("invalid protobuf frame size")
    out, pos = {}, 0
    while pos < len(data):
        tag, pos = _varint(data, pos)
        number, wire = tag >> 3, tag & 7
        if not number:
            raise ValueError("invalid field number")
        if wire == 0:
            value, pos = _varint(data, pos)
        elif wire in (1, 2, 5):
            size = {1: 8, 5: 4}.get(wire)
            if wire == 2:
                size, pos = _varint(data, pos)
            end = pos + size
            if end > len(data):
                raise ValueError("truncated field")
            value, pos = data[pos:end], end
        else:
            raise ValueError("unsupported protobuf wire type")
        out.setdefault(number, []).append(value)
    return out


def one(obj, n, default=0):
    return obj.get(n, [default])[0]


def text(obj, n, default=""):
    value = one(obj, n, default)
    return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value)


def nested(obj, n):
    value = one(obj, n, b"")
    return fields(value) if isinstance(value, bytes) else {}


def identity(user):
    # Some schema versions describe field 1 as string, others uint64.
    uid = text(user, 1) if one(user, 1) else text(user, 1028) or text(user, 46) or text(user, 5000)
    return uid, text(user, 3) or text(user, 68) or "新朋友"


class Decoder:
    def __init__(self):
        self.combos = collections.OrderedDict()
        self.messages = 0
        self.methods = collections.Counter()

    def frame(self, data):
        if not isinstance(data, bytes):
            return []
        push = fields(data)
        payload = one(push, 8, b"")
        if not payload:
            return []
        if text(push, 6) == "gzip" or payload.startswith(b"\x1f\x8b"):
            with gzip.GzipFile(fileobj=io.BytesIO(payload)) as zipped:
                payload = zipped.read(MAX_FRAME + 1)
            if len(payload) > MAX_FRAME:
                raise ValueError("decompressed frame too large")
        response = fields(payload)
        events = []
        for raw in response.get(1, []):
            msg = fields(raw)
            method = text(msg, 1)
            self.messages += 1
            self.methods[method] += 1
            try:
                ev = self.message(method, one(msg, 2, b""), text(msg, 3))
                if ev:
                    events.append(ev)
            except (ValueError, TypeError, OverflowError):
                continue
        return events

    def message(self, method, payload, msg_id=""):
        known = {"WebcastChatMessage": ("danmaku", 2), "WebcastEmojiChatMessage": ("danmaku", 2),
                 "WebcastMemberMessage": ("enter", 2), "WebcastSocialMessage": ("follow", 2),
                 "WebcastLikeMessage": ("like", 5), "WebcastGiftMessage": ("gift", 7)}
        if method == "WebcastControlMessage":
            data = fields(payload)
            return {"type": "room_end"} if one(data, 2) == 3 else None
        if method not in known:
            return None
        data = fields(payload)
        kind, user_field = known[method]
        uid, name = identity(nested(data, user_field))
        common = nested(data, 1)
        ident = msg_id or text(common, 2)
        if ident == "0":
            ident = ""
        ev = {"platform": "douyin", "type": kind, "uid": uid, "name": name,
              "event_id": f"{method}:{ident}" if ident else "", "ts": time.time(),
              "source_time": int(one(common, 4) or 0)}
        if kind == "enter" and one(data, 10) not in (0, 1):
            return None
        if kind == "follow" and one(data, 4) != 1:
            return None  # shares are not follows
        if kind == "danmaku":
            emoji = method == "WebcastEmojiChatMessage"
            ev.update(text=text(data, 5 if emoji else 3), emoticon=emoji)
            if not ev["text"]:
                return None
        elif kind == "gift":
            gift = nested(data, 15)
            count = max(1, int(one(data, 5) or one(data, 4) or 1))
            group, gift_id = text(data, 11), text(data, 2)
            if one(gift, 10):
                if group not in ("", "0") and uid:
                    now = time.monotonic()
                    while self.combos and now - next(iter(self.combos.values()))[1] > 600:
                        self.combos.popitem(last=False)
                    key = (uid, gift_id, group)
                    previous = self.combos.get(key, (0, now))[0]
                    self.combos[key] = (max(count, previous), now)
                    self.combos.move_to_end(key)
                    while len(self.combos) > 4096:
                        self.combos.popitem(last=False)
                    delta = max(0, count - previous)
                    if not delta:
                        return None
                    ev["event_id"] = f"combo:{uid}:{gift_id}:{group}:{count}"
                    count = delta
                elif one(data, 9) != 1:
                    return None  # without a group ID only accept the final total
            diamonds = int(one(gift, 12))
            ev.update(gift=text(gift, 16) or f"礼物{gift_id}", num=count,
                      value=None, paid=True if diamonds else None,
                      coins=diamonds * count, currency="抖币", value_known=False)
        return ev
