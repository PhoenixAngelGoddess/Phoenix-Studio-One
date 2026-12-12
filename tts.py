"""Speech API first, explicit optional CPU fallback."""
import asyncio
import contextlib
import io
import os
import shutil
import subprocess
import tempfile
import time
import wave
import numpy as np
import config
from speech_api import ApiSpeech
from speech_player import Player

class PiperEngine:
    """Local CPU Piper backend. Models are user-provided .onnx + .onnx.json files."""

    def __init__(self):
        self.ready = False
        self.model_path = ""
        self.lock = asyncio.Lock()
        self.error = ""

    @staticmethod
    def list_models(data_dir=""):
        roots = [os.path.abspath(data_dir)] if data_dir else [os.path.join(config.BASE_DIR, "voices"), os.path.join(os.path.dirname(__file__), "voices")]
        return sorted({os.path.join(root, name) for root in roots if os.path.isdir(root)
                       for name in os.listdir(root) if name.endswith(".onnx")})

    @staticmethod
    def _find_exe(cfg_tts):
        requested = (cfg_tts.get("piper_exe") or "").strip()
        candidates = [requested] if requested else []
        candidates += [
            os.path.join(config.BASE_DIR, "piper", "piper", "piper.exe"),
            os.path.join(config.BASE_DIR, "piper", "piper.exe"),
            os.path.join(os.path.dirname(__file__), "piper", "piper", "piper.exe"),
            os.path.join(os.path.dirname(__file__), "piper", "piper.exe"),
        ]
        for path in candidates:
            if path and os.path.isfile(path):
                return os.path.abspath(path)
        return shutil.which("piper.exe") or shutil.which("piper") or ""

    @staticmethod
    def _ascii_copy(path, subdir):
        """Piper's Windows espeak runtime rejects non-ASCII paths."""
        try:
            path.encode("ascii")
            return path
        except UnicodeEncodeError:
            root = os.path.join(tempfile.gettempdir(), "WhaleTalkPiper", subdir)
            os.makedirs(root, exist_ok=True)
            if subdir == "runtime":
                shutil.copytree(os.path.dirname(path), root, dirs_exist_ok=True)
                return os.path.join(root, os.path.basename(path))
            target = os.path.join(root, os.path.basename(path))
            if not os.path.exists(target) or os.path.getsize(target) != os.path.getsize(path):
                shutil.copy2(path, target)
            sidecar = path + ".json"
            if os.path.isfile(sidecar):
                shutil.copy2(sidecar, target + ".json")
            return target

    async def start(self, cfg_tts, on_status):
        model = (cfg_tts.get("piper_model") or "").strip()
        if not model:
            models = self.list_models(cfg_tts.get("piper_data_dir", ""))
            model = models[0] if models else ""
        if not model or not os.path.isfile(model) or not os.path.isfile(model + ".json"):
            self.error = "未找到 Piper 音色模型：需要 .onnx 和同名 .onnx.json"
            on_status(self.error)
            return False
        if self.ready and os.path.abspath(model) == os.path.abspath(self.model_path):
            return True
        try:
            exe = self._find_exe(cfg_tts)
            if not exe:
                self.error = "未找到 piper.exe，请把 Piper Windows 运行时放进程序旁的 piper 文件夹"
                on_status(self.error)
                return False
            model = self._ascii_copy(os.path.abspath(model), "voices")
            exe = self._ascii_copy(os.path.abspath(exe), "runtime")
            on_status("正在检查 Piper CPU 音色模型…")
            async with self.lock:
                proc = await asyncio.create_subprocess_exec(
                    exe, "--model", model, "--output_file", os.path.join(tempfile.gettempdir(), "whaletalk-piper-check.wav"),
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE, cwd=os.path.dirname(exe),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                check_wav = os.path.join(tempfile.gettempdir(), "whaletalk-piper-check.wav")
                _, err = await asyncio.wait_for(proc.communicate("测试\n".encode("utf-8")), 30)
                if proc.returncode != 0:
                    raise RuntimeError(err.decode("utf-8", "replace")[-400:])
                with contextlib.suppress(OSError):
                    os.remove(check_wav)
            self.error = ""
            self.ready = True
            self.model_path = model
            on_status("Piper CPU 音色已就绪")
            return True
        except Exception as exc:
            self.ready = False
            self.error = f"Piper 加载失败：{str(exc).splitlines()[0][:220]}"
            on_status(self.error)
            return False

    async def alive(self, cfg_tts):
        if self.ready:
            return True
        model = (cfg_tts.get("piper_model") or "").strip()
        return bool(model and os.path.isfile(model) and os.path.isfile(model + ".json"))

    async def synth(self, cfg_tts, text):
        if not await self.alive(cfg_tts):
            if not await self.start(cfg_tts, lambda _: None):
                raise RuntimeError(self.error or "Piper 音色未就绪")

        exe = self._find_exe(cfg_tts)
        exe = self._ascii_copy(os.path.abspath(exe), "runtime")
        model = self._ascii_copy(os.path.abspath(self.model_path or cfg_tts.get("piper_model", "")), "voices")
        out_path = os.path.join(tempfile.gettempdir(), f"whaletalk-piper-{os.getpid()}.wav")
        proc = await asyncio.create_subprocess_exec(
            exe, "--model", model, "--output_file", out_path,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, cwd=os.path.dirname(exe),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _, err = await asyncio.wait_for(proc.communicate((text + "\n").encode("utf-8")), 120)
        if proc.returncode != 0:
            raise RuntimeError(f"Piper 合成失败：{err.decode('utf-8', 'replace')[-400:]}")
        try:
            with wave.open(out_path, "rb") as wav:
                sr, ch, sw = wav.getframerate(), wav.getnchannels(), wav.getsampwidth()
                raw = wav.readframes(wav.getnframes())
            if sw != 2:
                raise RuntimeError(f"Piper 输出位宽不支持：{sw}")
            return np.frombuffer(raw, dtype=np.int16).reshape(-1, ch), sr
        finally:
            with contextlib.suppress(OSError):
                os.remove(out_path)


    def stop(self):
        self.ready = False
        self.model_path = ""


class SapiEngine:
    """Windows 自带 SAPI 语音：完全离线、零配置、不需要任何 Key 或下载。

    通过 PowerShell 调 System.Speech，把文本合成成 16bit PCM WAV。
    """

    SCRIPT = r"""
param([string]$TextFile, [string]$OutFile, [int]$Rate = 0, [string]$Voice = '')
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
  if ($Voice) { try { $synth.SelectVoice($Voice) } catch { } }
  $synth.Rate = $Rate
  $synth.Volume = 100
  $synth.SetOutputToWaveFile($OutFile)
  $text = Get-Content -LiteralPath $TextFile -Raw -Encoding UTF8
  $synth.Speak($text)
} finally {
  $synth.Dispose()
}
"""

    def __init__(self):
        self.ready = False
        self.error = ""
        self.voice = ""

    @staticmethod
    def available():
        return os.name == "nt" and bool(shutil.which("powershell.exe") or shutil.which("pwsh.exe"))

    @staticmethod
    def list_voices():
        if not SapiEngine.available():
            return []
        script = ("Add-Type -AssemblyName System.Speech;"
                  "(New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices()"
                  "| ForEach-Object { $_.VoiceInfo.Name }")
        try:
            out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                                 capture_output=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return [line.strip() for line in out.stdout.decode("utf-8", "replace").splitlines() if line.strip()]
        except Exception:
            return []

    async def start(self, cfg_tts, on_status):
        if not self.available():
            self.error = "当前系统没有 PowerShell，无法使用本机离线语音"
            on_status(self.error)
            return False
        voices = self.list_voices()
        if not voices:
            self.error = "系统未安装任何 SAPI 语音，可在 Windows 设置中安装中文语音包"
            on_status(self.error)
            return False
        wanted = (cfg_tts.get("sapi_voice") or "").strip()
        self.voice = wanted if wanted in voices else (next((v for v in voices if "Chinese" in v or "中文" in v or "Huihui" in v or "Xiaoxiao" in v), voices[0]))
        self.ready = True
        self.error = ""
        on_status(f"本机离线语音已就绪：{self.voice}")
        return True

    async def alive(self, cfg_tts):
        return self.ready or self.available()

    async def synth(self, cfg_tts, text):
        if not await self.alive(cfg_tts):
            raise RuntimeError(self.error or "本机离线语音不可用")
        root = os.path.join(tempfile.gettempdir(), "PhoenixStudioOne")
        os.makedirs(root, exist_ok=True)
        stamp = f"{os.getpid()}-{int(time.time() * 1000)}"
        script_path = os.path.join(root, f"sapi-{stamp}.ps1")
        text_path = os.path.join(root, f"sapi-{stamp}.txt")
        out_path = os.path.join(root, f"sapi-{stamp}.wav")
        with open(script_path, "w", encoding="utf-8-sig") as handle:
            handle.write(self.SCRIPT)
        with open(text_path, "w", encoding="utf-8") as handle:
            handle.write(text)
        try:
            rate = int(cfg_tts.get("sapi_rate", 0) or 0)
            rate = max(-10, min(10, rate))
            proc = await asyncio.create_subprocess_exec(
                "powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                "-File", script_path, "-TextFile", text_path, "-OutFile", out_path,
                "-Rate", str(rate), "-Voice", self.voice or "",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            _, err = await asyncio.wait_for(proc.communicate(), 120)
            if proc.returncode != 0 or not os.path.isfile(out_path) or os.path.getsize(out_path) < 1024:
                raise RuntimeError("本机语音合成失败：" + err.decode("utf-8", "replace")[-300:])
            with wave.open(out_path, "rb") as wav:
                sr, ch, sw = wav.getframerate(), wav.getnchannels(), wav.getsampwidth()
                raw = wav.readframes(wav.getnframes())
            if sw != 2:
                raise RuntimeError(f"本机语音输出位宽不支持：{sw}")
            return np.frombuffer(raw, dtype=np.int16).reshape(-1, ch), sr
        finally:
            for path in (script_path, text_path, out_path):
                with contextlib.suppress(OSError):
                    os.remove(path)


class SpeechEngine:
    def __init__(self, reuse_connections=False):
        self.api = ApiSpeech(reuse_connections=reuse_connections)
        self.piper = PiperEngine()
        self.sapi = SapiEngine()
        self.active = "api"
        self._piper_run_lock = asyncio.Lock()
        self._sapi_run_lock = asyncio.Lock()

    @property
    def lock(self):
        if self.active == "piper":
            return self._piper_run_lock
        if self.active == "sapi":
            return self._sapi_run_lock
        return self.api.lock

    def backend(self, cfg):
        choice = str(cfg.get("backend") or "api")
        if choice == "piper":
            return "piper"
        if choice == "sapi":
            return "sapi"
        return "api"

    async def alive(self, cfg):
        backend = self.backend(cfg)
        if backend == "piper":
            return self.piper.ready
        if backend == "sapi":
            return await self.sapi.alive(cfg)
        return bool(cfg.get("key") and cfg.get("url") and cfg.get("voice") and cfg.get("model"))

    async def warm(self, cfg):
        if cfg.get('enabled') and self.backend(cfg)=='api':
            return await self.api.warm(cfg)
        return False

    async def start(self, cfg, on_status):
        self.active = self.backend(cfg)
        if self.active == "piper":
            return await self.piper.start(cfg, on_status)
        if self.active == "sapi":
            return await self.sapi.start(cfg, on_status)
        ok = await self.alive(cfg)
        on_status("语音 API 已配置，点击试听验证" if ok else "请先配置语音 API Key")
        return ok

    async def synth(self, cfg, text):
        self.active = self.backend(cfg)
        if self.active == "piper":
            return await self._local_synth(cfg, text)
        if self.active == "sapi":
            return await self._sapi_synth(cfg, text)
        try:
            return await self.api.synth(cfg, text)
        except Exception:
            if not cfg.get("fallback_piper"):
                raise
            self.active = "piper"
            return await self._local_synth(cfg, text)

    async def _local_synth(self, cfg, text):
        async with self._piper_run_lock:
            return await self.piper.synth(cfg, text)

    async def _sapi_synth(self, cfg, text):
        async with self._sapi_run_lock:
            return await self.sapi.synth(cfg, text)

    def stop(self):
        self.piper.stop()
        self.sapi.ready = False

    def list_piper_models(self, data_dir=""):
        return self.piper.list_models(data_dir)

    def list_sapi_voices(self):
        return self.sapi.list_voices()
