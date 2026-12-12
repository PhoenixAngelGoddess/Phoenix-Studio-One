# -*- coding: utf-8 -*-
"""Phoenix Studio One · 口型与表情桥接层

把「大肥鱼直播间」已有的 TTS PCM 转成口型时间轴（mouth levels），
再通过 WebSocket push 给凤凰女神舞台页做口型跟随播放。
不改变原有音频播放链路，只增加一条可视化数据通道。
"""

import sys
from array import array
from math import sqrt

FPS = 30          # 口型时间轴帧率
LEVELS = 4        # 0 闭口 / 1 微开 / 2 半开 / 3 大开


def pcm_levels(pcm, sample_rate, fps=FPS, levels=LEVELS):
    """把 16bit 单声道 PCM 转成 0..levels-1 的口型时间轴。"""
    if not pcm or not sample_rate:
        return []
    samples = array("h")
    samples.frombytes(pcm[: len(pcm) // 2 * 2])
    if sys.byteorder == "big":
        samples.byteswap()

    win = max(1, int(sample_rate / fps))
    rms = []
    for start in range(0, len(samples), win):
        chunk = samples[start:start + win]
        if not chunk:
            break
        rms.append(sqrt(sum(float(x) * x for x in chunk) / len(chunk)))
    if not rms:
        return []

    peak = max(rms) or 1.0
    edges = (0.08, 0.35, 0.65)
    out = []
    for value in rms:
        ratio = value / peak
        level = 0
        for idx, edge in enumerate(edges, start=1):
            if ratio >= edge:
                level = idx
        out.append(min(level, levels - 1))
    return out


def speech_payload(item, fps=FPS):
    """构造推给舞台页的口型消息。"""
    pcm = item.get("pcm")
    rate = item.get("sr")
    mouth = item.get("mouth")
    if mouth is None and pcm is not None and rate:
        mouth = pcm_levels(pcm, rate, fps)
    duration = round(len(pcm) / rate, 2) if (pcm is not None and rate) else None
    return {
        "id": item.get("id"),
        "text": item.get("text", ""),
        "emotion": item.get("emotion", ""),
        "mouth": mouth or [],
        "fps": fps,
        "dur": duration,
    }
