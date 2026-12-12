"""OpenAI-compatible chat models for live replies, with private bounded history.

默认优先本机模型（Ollama / LM Studio，OpenAI 兼容接口），不依赖任何公共中转；
本地不可用时可显式配置一个云端兜底地址。
"""
import asyncio
import collections
import hashlib
import json
import time
import socket
from urllib.parse import urlsplit

import aiohttp

PRESETS = {
    "local": {"label": "本地 Ollama（推荐）", "url": "http://127.0.0.1:11434/v1", "model": "qwen2.5:7b-instruct",
              "models": ["qwen2.5:7b-instruct", "qwen2.5:14b-instruct", "qwen3:8b", "llama3.1:8b"]},
    "lmstudio": {"label": "本地 LM Studio", "url": "http://127.0.0.1:1234/v1", "model": "qwen2.5-7b-instruct",
                 "models": ["qwen2.5-7b-instruct"]},
    "aliyun": {"label": "阿里百炼 · 千问", "url": "", "model": "qwen-flash",
               "models": ["qwen-flash", "qwen3.8-flash"]},
    "deepseek": {"label": "DeepSeek", "url": "https://api.deepseek.com/v1", "model": "deepseek-flash",
                 "models": ["deepseek-flash", "deepseek-v4-pro"]},
    "siliconflow": {"label": "硅基流动", "url": "https://api.siliconflow.cn/v1", "model": "deepseek-ai/DeepSeek-V4-Flash",
                    "models": ["deepseek-ai/DeepSeek-V4-Flash"]},
    "compatible": {"label": "其他兼容接口", "url": "", "model": "", "models": []},
}


def is_local_url(value):
    """判断接口是否指向本机（本机地址不校验 Key）。"""
    host = (urlsplit(str(value or "")).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1", "0.0.0.0", "host.docker.internal")



def base_url(value):
    base = str(value or "").strip().rstrip("/")
    for suffix in ("/chat/completions", "/models"):
        if base.endswith(suffix):
            base = base[:-len(suffix)]
    parts = urlsplit(base)
    if (parts.scheme not in ("https", "http") or not parts.hostname or parts.username or parts.password
            or parts.query or parts.fragment):
        raise ValueError("模型接口地址需为 HTTP(S) 地址，不能包含密钥、账号、查询参数或锚点")
    return base


def infer_provider(value):
    host = urlsplit(str(value or "")).hostname
    if host and (host.endswith('.maas.aliyuncs.com') or host in ('dashscope.aliyuncs.com','dashscope-intl.aliyuncs.com')):
        return 'aliyun'
    return {"api.deepseek.com": "deepseek", "api.siliconflow.cn": "siliconflow"}.get(host, "compatible")


def validate(cfg, required=False):
    if cfg.get("provider", "compatible") not in PRESETS:
        raise ValueError("请选择支持的模型服务商")
    if cfg.get("openai_base"):
        base_url(cfg["openai_base"])
    elif required:
        raise ValueError("请填写模型 API 地址")
    if not 5 <= float(cfg.get("timeout", 30)) <= 120:
        raise ValueError("模型超时需在 5 到 120 秒之间")
    if not 10 <= int(cfg.get("max_chars", 40)) <= 200:
        raise ValueError("回复长度需在 10 到 200 字之间")
    if not 64 <= int(cfg.get("max_tokens", 512)) <= 4096:
        raise ValueError("模型输出上限需在 64 到 4096 tokens 之间")
    if required and not str(cfg.get("openai_key") or "").strip():
        # 本机模型（Ollama / LM Studio）无需 Key，不强制填写。
        if not (is_local_url(cfg.get("openai_base")) or str(cfg.get("provider")) in ("local", "lmstudio")):
            raise RuntimeError("模型 API Key 尚未设置，请在连接与回复页填写")
    if required and not str(cfg.get("openai_model") or "").strip():
        raise ValueError("请选择或填写模型 ID")


def settings(current, patch):
    if not isinstance(patch, dict):
        raise ValueError("模型设置格式无效")
    allowed = {"backend", "provider", "openai_base", "openai_key", "openai_model", "persona", "max_chars",
               "max_tokens", "timeout", "fast_replies", "local_first", "fallback_base", "fallback_model", "fallback_key"}
    patch = {k: v for k, v in patch.items() if k in allowed}
    key = str(patch.get("openai_key") or "").strip()
    if not key:
        patch.pop("openai_key", None)
        if current.get("openai_key") and patch.get("openai_base"):
            old, new = urlsplit(base_url(current["openai_base"])), urlsplit(base_url(patch["openai_base"]))
            if (old.scheme, old.netloc) != (new.scheme, new.netloc):
                raise ValueError("更换模型服务地址后，请重新填写对应的 API Key")
    else:
        patch["openai_key"] = key
    result = dict(current, **patch)
    if result.get("openai_base"):
        result["openai_base"] = base_url(result["openai_base"])
    validate(result)
    return result


def http_error(status):
    detail = {400: "请求参数或模型不受支持", 401: "API Key 无效或已过期", 403: "账号没有此模型权限",
              402: "账号余额不足", 404: "接口地址或模型不存在", 429: "请求过于频繁或额度不足"}.get(status, "服务暂不可用")
    return RuntimeError(f"模型 API HTTP {status}：{detail}")


async def request_json(cfg, method, suffix, body=None, session=None, retry_connection=True):
    headers = {"Authorization": "Bearer " + str(cfg.get("openai_key", "")).strip()}
    budget = float(cfg.get("timeout", 30))
    started = time.monotonic()
    timeout = aiohttp.ClientTimeout(total=budget)
    try:
        if session is None:
            async with aiohttp.ClientSession(trust_env=False, connector=aiohttp.TCPConnector(family=socket.AF_INET)) as own:
                return await request_json(cfg, method, suffix, body, own, retry_connection)
        async with session.request(method, base_url(cfg["openai_base"]) + suffix,
                                   headers=headers, json=body, timeout=timeout, allow_redirects=False) as response:
            if response.status != 200:
                raise http_error(response.status)
            data = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                data.extend(chunk)
                if len(data) > 2 * 1024 * 1024:
                    raise RuntimeError("模型返回内容过大")
            try:
                result = json.loads(data)
            except (ValueError, UnicodeError):
                raise RuntimeError("模型 API 未返回有效 JSON，请检查接口地址") from None
            if not isinstance(result, dict) or result.get("error"):
                raise RuntimeError("模型 API 返回错误，请检查模型、权限或额度")
            return result
    except asyncio.TimeoutError:
        raise RuntimeError("模型回复超时，可更换更快的模型或调整超时秒数") from None
    except aiohttp.ClientConnectionError:
        # A pooled TLS connection may be closed by the provider while idle.
        # Reconnect once inside the original deadline; never retry HTTP errors.
        remaining = budget - (time.monotonic() - started)
        if retry_connection and session is not None and remaining > 0.1:
            return await request_json(dict(cfg, timeout=remaining), method, suffix, body, session, False)
        raise RuntimeError("无法连接模型 API，请检查地址和网络") from None
    except aiohttp.ClientError:
        raise RuntimeError("无法连接模型 API，请检查地址和网络") from None


class OpenAIChat:
    def __init__(self, reuse_connections=False):
        self.reuse_connections = reuse_connections
        self.session = None
        self.histories = collections.OrderedDict()
        self.history = collections.deque(maxlen=6)
        self.lock = asyncio.Lock()
        self.scope = None
        self.last_error = ""
        self.last_success = 0
        self.last_result = {}

    def reset(self):
        self.scope = None
        self.history.clear()
        self.histories.clear()
        self.last_error = ""
        self.last_success = 0
        self.last_result = {}

    async def close(self):
        self.reset()
        if self.session is not None:
            await self.session.close()
            self.session = None

    def connection(self):
        if self.reuse_connections and (self.session is None or self.session.closed):
            self.session = aiohttp.ClientSession(trust_env=False, connector=aiohttp.TCPConnector(family=socket.AF_INET, ttl_dns_cache=300, keepalive_timeout=120))
        return self.session

    async def warm(self, cfg_ai):
        # Read-only connection setup: no generated reply, billed tokens or memory.
        if not self.reuse_connections or not cfg_ai.get('openai_base'):
            return False
        if not cfg_ai.get('openai_key') and not (is_local_url(cfg_ai.get('openai_base')) or str(cfg_ai.get('provider')) in ('local', 'lmstudio')):
            return False
        try:
            cfg=dict(cfg_ai,timeout=min(15,float(cfg_ai.get('timeout',30))))
            await request_json(cfg,'GET','/models',session=self.connection())
            return True
        except (ValueError,RuntimeError):
            return False

    @staticmethod
    async def list_models(cfg_ai):
        cfg = dict(cfg_ai)
        # Listing models does not require choosing a model beforehand.
        cfg["openai_model"] = cfg.get("openai_model") or "list"
        validate(cfg, required=True)
        data = await request_json(cfg, "GET", "/models")
        if not isinstance(data.get("data"), list):
            raise RuntimeError("此接口未返回模型列表，请手动填写模型 ID")
        models = sorted({m["id"] for m in data["data"] if isinstance(m, dict) and isinstance(m.get("id"), str) and m["id"]})
        if not models:
            raise RuntimeError("账号没有返回可用模型，请手动填写有权限的模型 ID")
        return models

    def candidates(self, cfg_ai):
        """本地优先：先打本机模型，失败再按需回落一个云端兜底地址。"""
        primary = dict(cfg_ai)
        chain = [primary]
        fb_base = str(cfg_ai.get("fallback_base") or "").strip()
        if fb_base:
            fallback = dict(primary)
            fallback["openai_base"] = fb_base
            fallback["openai_model"] = str(cfg_ai.get("fallback_model") or "").strip() or primary.get("openai_model")
            fallback["openai_key"] = str(cfg_ai.get("fallback_key") or "").strip()
            fallback["provider"] = infer_provider(fb_base)
            chain.append(fallback)
        return chain

    async def ask(self, cfg_ai, system_prompt, user_text, conversation_id=None):
        chain = self.candidates(cfg_ai)
        last = None
        for index, cfg in enumerate(chain):
            try:
                return await self._ask_once(cfg, system_prompt, user_text, conversation_id)
            except (ValueError, RuntimeError) as exc:
                last = exc
                self.last_error = str(exc)
                if index + 1 >= len(chain) or "无法连接" not in str(exc):
                    break
        raise last if last else RuntimeError("模型未返回内容")

    async def _ask_once(self, cfg_ai, system_prompt, user_text, conversation_id=None):
        cfg = dict(cfg_ai)
        async with self.lock:
            started = time.monotonic()
            try:
                validate(cfg, required=True)
                key_id = hashlib.sha256(str(cfg.get("openai_key", "")).encode()).digest()
                scope = (base_url(cfg["openai_base"]), cfg["openai_model"], key_id, system_prompt)
                if scope != self.scope:
                    self.history.clear()
                    self.histories.clear()
                    self.scope = scope
                identity = str(conversation_id or 'direct')
                self.history = self.histories.setdefault(identity, collections.deque(maxlen=6))
                self.histories.move_to_end(identity)
                while len(self.histories)>64:self.histories.popitem(last=False)
                messages = [{"role": "system", "content": system_prompt}, *self.history,
                            {"role": "user", "content": user_text}]
                body = {"model": cfg["openai_model"], "messages": messages, "stream": False,
                        "temperature": 0.65, "max_tokens": int(cfg.get("max_tokens", 512))}
                # Real-time replies should not spend the token budget on hidden reasoning.
                provider = cfg.get("provider") or infer_provider(cfg["openai_base"])
                if provider == "deepseek":
                    body["thinking"] = {"type": "disabled"}
                elif provider in ("siliconflow", "aliyun"):
                    body["enable_thinking"] = False
                data = await request_json(cfg, "POST", "/chat/completions", body, self.connection())
                choices = data.get("choices")
                message = choices[0].get("message") if isinstance(choices, list) and choices and isinstance(choices[0], dict) else None
                text = message.get("content") if isinstance(message, dict) else None
                if not isinstance(text, str) or not text.strip():
                    raise RuntimeError("模型未返回可播报的文本，请检查模型是否支持聊天回复")
                self.history.extend([{"role": "user", "content": user_text}, {"role": "assistant", "content": text}])
                usage = data.get("usage") or {}
                usage = {k: usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                         if isinstance(usage, dict) and isinstance(usage.get(k), int)}
                self.last_result = {"model": cfg["openai_model"], "seconds": round(time.monotonic()-started, 2), "usage": usage}
                self.last_success = time.time()
                self.last_error = ""
                return text
            except (ValueError, RuntimeError) as exc:
                self.last_error = str(exc)
                raise
