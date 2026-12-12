"""Server-side speech APIs. Secrets never leave the local application backend."""
import asyncio
import io
import time
import wave
from urllib.parse import urlsplit

import aiohttp
import numpy as np

PRESETS = {
    "aliyun": {"label": "阿里百炼 · 大肥鱼", "url": "", "model": "qwen-audio-3.1-tts-flash", "voice": "", "voices": []},
    "siliconflow": {"label": "硅基流动", "url": "https://api.siliconflow.cn/v1/audio/speech",
                    "model": "FunAudioLLM/CosyVoice2-0.5B", "voice": "FunAudioLLM/CosyVoice2-0.5B:bella",
                    "voices": [{"id": f"FunAudioLLM/CosyVoice2-0.5B:{v}", "name": n} for v, n in
                               (("bella", "温柔女声 Bella"), ("claire", "自然女声 Claire"), ("diana", "轻快女声 Diana"), ("anna", "沉稳女声 Anna"))]},
    "minimax": {"label": "MiniMax", "url": "https://api.minimaxi.com/v1/t2a_v2",
                "model": "speech-2.8-hd", "voice": "female-shaonv", "voices": [{"id": "female-shaonv", "name": "少女女声"}]},
    "compatible": {"label": "兼容语音接口", "url": "", "model": "", "voice": "", "voices": []},
}


def validate(cfg):
    provider = cfg.get("provider", "siliconflow")
    if provider not in PRESETS:
        raise ValueError("请选择支持的语音服务商")
    url = (cfg.get("url") or "").strip()
    if url:
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.hostname or parts.username or parts.password:
            raise ValueError("语音接口地址必须是有效的 HTTP(S) 地址，不能包含用户名或密码")
    speed = float(cfg.get("speed", 1))
    if not .5 <= speed <= 2:
        raise ValueError("语速请设在 0.5 到 2 之间")
    if not 5 <= float(cfg.get("timeout", 45)) <= 120:
        raise ValueError("语音超时请设在 5 到 120 秒之间")
    if provider == "aliyun":
        from aliyun_voice import endpoint
        if cfg.get("workspace"):
            endpoint(cfg["workspace"], cfg.get("region", "cn-beijing"))
        if url and not url.endswith("/services/audio/tts/SpeechSynthesizer"):
            raise ValueError("阿里语音地址需使用 Qwen-Audio 的 SpeechSynthesizer 接口")


def decode_audio(data):
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            if w.getsampwidth() == 2:
                return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, w.getnchannels()), w.getframerate()
    except (wave.Error, EOFError):
        pass
    import miniaudio
    try:
        decoded = miniaudio.decode(data, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=24000)
        return np.frombuffer(decoded.samples, dtype=np.int16).reshape(-1, 1), 24000
    except Exception as exc:
        raise RuntimeError("接口没有返回可播放的 WAV/MP3 音频，请检查服务商和输出格式") from exc


def merge_settings(current, patch):
    if not isinstance(patch, dict):
        raise ValueError("语音设置格式无效")
    key = str(patch.get("key") or "").strip()
    patch = {k: v for k, v in patch.items() if not k.startswith("_")}
    if not key:
        patch.pop("key", None)
        if current.get("key") and patch.get("url"):
            old, new = urlsplit(current.get("url", "")), urlsplit(patch["url"])
            if (old.scheme, old.netloc) != (new.scheme, new.netloc):
                raise ValueError("更换语音服务地址后，请重新填写对应的 API Key")
    else:
        patch["key"] = key
    cfg = dict(current, **patch)
    validate(cfg)
    return cfg


def wav_bytes(pcm, rate):
    output = io.BytesIO()
    with wave.open(output, "wb") as w:
        w.setnchannels(pcm.shape[1] if pcm.ndim > 1 else 1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.astype(np.int16).tobytes())
    return output.getvalue()


class ApiSpeech:
    def __init__(self, reuse_connections=False):
        self.reuse_connections = reuse_connections
        self.session = None
        self.lock = asyncio.Lock()
        self.last_success = 0
        self.last_error = ""
        from collections import OrderedDict
        self.cache = OrderedDict()
        self.cache_bytes = 0
        self.cache_hit = False

    async def close(self):
        if self.session is not None:
            await self.session.close()
            self.session = None

    def connection(self, cfg):
        if self.reuse_connections and (self.session is None or self.session.closed):
            import socket
            self.session = aiohttp.ClientSession(connector=aiohttp.TCPConnector(family=socket.AF_INET,ttl_dns_cache=300,keepalive_timeout=120),trust_env=False,timeout=aiohttp.ClientTimeout(total=float(cfg.get('timeout',60))))
        return self.session

    async def warm(self, cfg):
        from urllib.parse import urlsplit
        from chat_api import infer_provider, request_json
        if not self.reuse_connections or cfg.get('provider')!='aliyun' or not cfg.get('key') or infer_provider(cfg.get('url'))!='aliyun':
            return False
        origin=urlsplit(cfg['url'])
        base=origin.scheme+'://'+origin.netloc+'/compatible-mode/v1'
        try:
            await request_json({'openai_base':base,'openai_key':cfg['key'],'timeout':15},'GET','/models',session=self.connection(cfg))
            return True
        except (ValueError,RuntimeError):
            return False

    async def synth(self, cfg, text):
        import hashlib
        import json
        cache_key = hashlib.sha256(json.dumps([cfg, str(text).strip()], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        self.cache_hit = cache_key in self.cache
        if self.cache_hit:
            self.cache.move_to_end(cache_key)
            self.last_error = ''
            return self.cache[cache_key]
        pcm, rate = await self._synth(cfg, text)
        if pcm.nbytes <= 4 * 1024 * 1024:
            previous = self.cache.pop(cache_key, None)
            if previous: self.cache_bytes -= previous[0].nbytes
            self.cache[cache_key] = (pcm, rate)
            self.cache_bytes += pcm.nbytes
            while len(self.cache) > 64 or self.cache_bytes > 32 * 1024 * 1024:
                _, old = self.cache.popitem(last=False)
                self.cache_bytes -= old[0].nbytes
        return pcm, rate

    async def _synth(self, cfg, text):
        validate(cfg)
        text = str(text or "").strip()
        if not text or len(text) > 2000:
            raise ValueError("请输入 1 到 2000 字的语音文本")
        key = (cfg.get("key") or "").strip()
        if not key:
            raise RuntimeError("语音 API Key 尚未设置，请到语音页填写")
        if not cfg.get("url") or not cfg.get("model") or not cfg.get("voice"):
            raise RuntimeError("请补全语音接口地址、模型和音色 ID")
        if cfg.get("provider") == "minimax":
            body = {"model": cfg["model"], "text": text, "stream": False,
                    "voice_setting": {"voice_id": cfg["voice"], "speed": float(cfg.get("speed", 1)), "vol": 1, "pitch": 0},
                    "audio_setting": {"sample_rate": 24000, "format": "mp3", "channel": 1}, "output_format": "hex"}
        else:
            body = {"model": cfg["model"], "input": text, "voice": cfg["voice"],
                    "response_format": "wav", "speed": float(cfg.get("speed", 1))}
        try:
            if cfg.get("provider") == "aliyun":
                from aliyun_voice import synthesize
                async with self.lock:
                    data = await synthesize(cfg, text, self.connection(cfg))
                pcm, rate = decode_audio(data)
                if not len(pcm):
                    raise RuntimeError("阿里语音返回了空音频")
                self.last_success, self.last_error = time.time(), ""
                return pcm, rate
            async with self.lock:
                async with aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(total=float(cfg.get("timeout", 45)))) as session:
                    async with session.post(cfg["url"], headers={"Authorization": "Bearer " + key}, json=body, allow_redirects=False) as response:
                        if response.status != 200:
                            code = response.status
                            hint = {401: "密钥无效", 403: "账号无权限", 429: "额度不足或请求过快"}.get(code, "请检查模型、音色和服务商状态")
                            raise RuntimeError(f"语音 API HTTP {code}：{hint}")
                        data = bytearray()
                        async for chunk in response.content.iter_chunked(65536):
                            data.extend(chunk)
                            if len(data) > 32 * 1024 * 1024:
                                raise RuntimeError("语音响应超过 32 MB，已停止接收")
            if cfg.get("provider") == "minimax":
                import json
                result = json.loads(data)
                if result.get("base_resp", {}).get("status_code", 0) != 0:
                    raise RuntimeError("MiniMax 合成失败，请检查模型、音色与账户额度")
                audio = (result.get("data") or {}).get("audio")
                if not isinstance(audio, str):
                    raise RuntimeError("MiniMax 未返回音频数据")
                data = bytes.fromhex(audio)
            pcm, rate = decode_audio(bytes(data))
            if not len(pcm):
                raise RuntimeError("语音接口返回了空音频")
            self.last_success, self.last_error = time.time(), ""
            return pcm, rate
        except asyncio.TimeoutError as exc:
            self.last_error = "语音 API 请求超时"
            raise RuntimeError(self.last_error) from exc
        except Exception as exc:
            # Provider error bodies can echo authentication; never log them.
            message = str(exc).replace(key, "[已隐藏]")
            if isinstance(exc, (aiohttp.ClientError, ValueError)):
                message = "语音接口连接失败或响应格式错误，请检查地址与服务商设置"
            self.last_error = message[:200]
            raise RuntimeError(self.last_error) from exc
