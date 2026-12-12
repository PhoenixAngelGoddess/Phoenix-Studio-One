"""Alibaba Qwen-Audio speech and voice enrollment; credentials stay server-side."""
import asyncio
import base64
import json
import re
import socket
from urllib.parse import urlsplit

import aiohttp

MODEL = "qwen-audio-3.1-tts-flash"
SPEECH_PATH = "/services/audio/tts/SpeechSynthesizer"
CUSTOM_PATH = "/services/audio/tts/customization"
MAX_AUDIO = 32 * 1024 * 1024


def endpoint(workspace, region="cn-beijing"):
    if region not in ("cn-beijing", "ap-southeast-1"):
        raise ValueError("请选择阿里语音支持的地域")
    if not re.fullmatch(r"[A-Za-z0-9-]{1,100}", str(workspace or "")):
        raise ValueError("请填写阿里百炼业务空间 ID")
    return f"https://{workspace}.{region}.maas.aliyuncs.com/api/v1" + SPEECH_PATH


def customization_url(cfg):
    url = str(cfg.get("url") or "")
    if not url.endswith(SPEECH_PATH):
        raise ValueError("阿里接口地址应以 /services/audio/tts/SpeechSynthesizer 结尾")
    return url[:-len(SPEECH_PATH)] + CUSTOM_PATH


async def bounded_read(response, limit):
    data = bytearray()
    async for part in response.content.iter_chunked(65536):
        data.extend(part)
        if len(data) > limit:
            raise RuntimeError("阿里语音返回内容超过大小限制")
    return bytes(data)


def provider_error(status, code=None):
    hints = {401: "Key 无效或已过期", 403: "请检查地域、业务空间及模型权限", 429: "额度不足或请求过快"}
    hint = hints.get(status, "请检查音色与模型是否匹配，以及账户额度")
    if code in ("InvalidApiKey", "InvalidApiKeyFormat", "InvalidApiKey.Expired"):
        hint = "Key 无效或已过期"
    if code in ("InvalidParameter", "InvalidParameter.VoiceNotFound", "VoiceNotFound"):
        hint = "音色不存在、尚未就绪，或与当前语音模型不匹配"
    return RuntimeError(f"阿里语音 HTTP {status}：{hint}")


async def post_json(session, url, key, body):
    async with session.post(url, headers={"Authorization": "Bearer " + key}, json=body, allow_redirects=False) as response:
        if response.status != 200:
            # Error bodies can echo credentials or signed media URLs.
            raise provider_error(response.status)
        raw = await bounded_read(response, 2 * 1024 * 1024)
        try:
            result = json.loads(raw)
        except (ValueError, UnicodeError):
            raise RuntimeError("阿里语音未返回有效 JSON") from None
        if not isinstance(result, dict) or result.get("code") or not isinstance(result.get("output"), dict):
            raise provider_error(200, result.get("code") if isinstance(result, dict) else None)
        return result


async def synthesize(cfg, text, session=None):
    key = str(cfg.get("key") or "").strip()
    body = {"model": cfg["model"], "input": {"voice": cfg["voice"], "text": text, "format": "wav",
            "sample_rate": 24000, "rate": float(cfg.get("speed", 1))}}
    # Some Windows networks accept IPv6 TCP but reset the TLS handshake. Use
    # the provider's IPv4 endpoints for both synthesis and the audio download.
    if session is None:
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(family=socket.AF_INET), trust_env=False, timeout=aiohttp.ClientTimeout(total=float(cfg.get("timeout",60)))) as own:
            return await synthesize(cfg,text,own)
    result = await post_json(session, cfg["url"], key, body)
    audio = result["output"].get("audio") or {}
    if isinstance(audio.get("data"), str) and audio["data"]:
        try:
            data = base64.b64decode(audio["data"], validate=True)
        except ValueError:
            raise RuntimeError("阿里语音返回的音频编码无效") from None
        if len(data) > MAX_AUDIO:
            raise RuntimeError("阿里语音返回内容超过大小限制")
        return data
    url = audio.get("url")
    parts = urlsplit(str(url or ""))
    api_host = urlsplit(cfg["url"]).hostname
    local_test = api_host in ("127.0.0.1", "localhost") and parts.hostname == api_host
    official = bool(parts.hostname and parts.hostname.endswith(".aliyuncs.com"))
    if parts.scheme not in ("http", "https") or parts.username or parts.password or not (official or local_test):
        raise RuntimeError("阿里语音未返回受支持的音频下载地址")
    # Audio downloads never receive the API Authorization header.
    async with session.get(url, allow_redirects=False) as response:
        if response.status != 200:
            raise RuntimeError("阿里语音已合成，但音频下载失败，请重新试听")
        return await bounded_read(response, MAX_AUDIO)


async def customize(cfg, action, **fields):
    key = str(cfg.get("key") or "").strip()
    if not key:
        raise ValueError("请先填写阿里语音 API Key")
    if action not in ("create_voice", "query_voice", "list_voice"):
        raise ValueError("不支持的音色操作")
    try:
        async with aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(total=float(cfg.get("timeout", 60)))) as session:
            return await post_json(session, customization_url(cfg), key, {"model": "voice-enrollment", "input": {"action": action, **fields}})
    except asyncio.TimeoutError:
        raise RuntimeError("阿里音色请求超时；若刚创建音色，请先查询原任务，避免重复创建") from None
    except aiohttp.ClientError:
        raise RuntimeError("阿里音色连接失败；若刚提交创建，请先查询音色列表") from None
