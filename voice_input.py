"""本地语音输入（ASR）：麦克风采集 + faster-whisper 本机转写。

设计原则与直播间的「本地优先，不走公共中转」一致：
- 录音、转写全部在本机完成，音频不离开这台电脑；
- faster-whisper 为可选依赖，未安装时给出明确指引，不影响其它功能；
- 模型第一次使用时会自动下载到本机缓存（约 75MB / small），之后完全离线。

Copyright (c) 2026 Phoenix Studio.
"""
import asyncio
import importlib.util
import os

STATE = {"loaded": False, "model": None, "size": "", "error": "", "device": ""}


def available():
    return importlib.util.find_spec("faster_whisper") is not None


def status(cfg=None):
    cfg = cfg or {}
    voices = {}
    try:
        import sounddevice as sd  # noqa: F401
        voices["mic"] = True
    except Exception as exc:  # pragma: no cover - 仅缺依赖时触发
        voices["mic"] = False
        voices["mic_error"] = str(exc)[:160]
    return {
        "enabled": bool(cfg.get("enabled")),
        "backend": cfg.get("backend", "faster-whisper"),
        "installed": available(),
        "loaded": STATE["loaded"],
        "model": STATE["size"] or cfg.get("model", "small"),
        "device": STATE["device"] or cfg.get("device", "cpu"),
        "error": STATE["error"],
        **voices,
    }


def _load(cfg):
    """同步加载模型（首次会下载），在子线程里调用。"""
    size = str(cfg.get("model") or "small")
    device = str(cfg.get("device") or "cpu")
    compute = str(cfg.get("compute_type") or "int8")
    if STATE["loaded"] and STATE["model"] is not None and STATE["size"] == size and STATE["device"] == device:
        return STATE["model"]
    from faster_whisper import WhisperModel
    STATE["error"] = ""
    model = WhisperModel(size, device=device, compute_type=compute)
    STATE.update(loaded=True, model=model, size=size, device=device)
    return model


async def ensure_model(cfg):
    if not available():
        raise RuntimeError("未安装 faster-whisper，本地语音识别不可用：pip install faster-whisper")
    return await asyncio.to_thread(_load, cfg)


def _record(seconds, sample_rate):
    import numpy as np
    import sounddevice as sd
    frames = int(max(1.0, float(seconds)) * sample_rate)
    audio = sd.rec(frames, samplerate=sample_rate, channels=1, dtype="float32")
    sd.wait()
    return np.asarray(audio).reshape(-1)


async def listen(cfg, seconds=None):
    """录一段话并转写，返回文本。全部在本机完成。"""
    if not available():
        raise RuntimeError("未安装 faster-whisper，本地语音识别不可用：pip install faster-whisper")
    sample_rate = int(cfg.get("sample_rate", 16000) or 16000)
    seconds = float(seconds or cfg.get("seconds", 6) or 6)
    audio = await asyncio.to_thread(_record, seconds, sample_rate)
    model = await ensure_model(cfg)
    language = str(cfg.get("language") or "zh")

    def _run():
        segments, _info = model.transcribe(audio, language=language, beam_size=5, vad_filter=True)
        return "".join(segment.text for segment in segments).strip()

    text = await asyncio.to_thread(_run)
    return text
