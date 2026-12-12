"""OBS Studio detection and optional WebSocket v5 control."""
import json
import logging
import os
import socket
from pathlib import Path


def obs_ws_config_path():
    return Path(os.environ.get("APPDATA", Path.home())) / "obs-studio" / "plugin_config" / "obs-websocket" / "config.json"


def _port_open(host, port, timeout=0.25):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def detect_obs():
    path = obs_ws_config_path()
    data = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
    port = int(data.get("server_port", 4455) or 4455)
    enabled = bool(data.get("server_enabled"))
    return {
        "config_path": str(path),
        "config_found": path.is_file(),
        "server_enabled": enabled,
        "auth_required": bool(data.get("auth_required", True)),
        "password_configured": bool(data.get("server_password")),
        "port": port,
        "listening": _port_open("127.0.0.1", port),
        "needs_restart": enabled and not _port_open("127.0.0.1", port),
    }


def enable_obs_websocket(port=4455, password=""):
    path = obs_ws_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
    data["server_enabled"] = True
    data["server_port"] = int(port or 4455)
    data["auth_required"] = True
    if password:
        data["server_password"] = password
    elif not data.get("server_password"):
        raise RuntimeError("OBS WebSocket 密码为空，请先在 OBS 设置中设置密码")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


class ObsController:
    def __init__(self):
        self.client = None
        self.last_error = ""
        self.version = ""

    def connect(self, cfg):
        import obsws_python as obs

        self.disconnect()
        logging.getLogger("obsws_python").setLevel(logging.WARNING)
        password = str(cfg.get("password", "") or "")
        if not password:
            path = obs_ws_config_path()
            try:
                stored = json.loads(path.read_text(encoding="utf-8"))
                password = str(stored.get("server_password", "") or "")
            except (OSError, ValueError):
                password = ""
        self.client = obs.ReqClient(
            host=cfg.get("host", "127.0.0.1"),
            port=int(cfg.get("port", 4455)),
            password=password,
            timeout=3,
        )
        version = self.client.get_version()
        self.version = getattr(version, "obs_version", "") or getattr(version, "obs_web_socket_version", "") or "OBS"
        self.last_error = ""
        return self.version

    def disconnect(self):
        if self.client is not None:
            try:
                self.client.disconnect()
            except Exception:
                pass
        self.client = None

    @staticmethod
    def _items(response, key):
        value = getattr(response, key, []) if response is not None else []
        return value if isinstance(value, list) else []

    @staticmethod
    def _field(item, *names):
        if isinstance(item, dict):
            for name in names:
                if name in item:
                    return item[name]
        else:
            for name in names:
                value = getattr(item, name, None)
                if value is not None:
                    return value
        return None

    def stream_status(self):
        if self.client is None:
            return {"connected": False, "version": self.version, "error": self.last_error}
        try:
            status = self.client.get_stream_status()
            return {
                "connected": True,
                "version": self.version,
                "active": bool(getattr(status, "output_active", False)),
                "reconnecting": bool(getattr(status, "output_reconnecting", False)),
                "duration": int(getattr(status, "output_duration", 0) or 0),
                "error": "",
            }
        except Exception as exc:
            self.last_error = str(exc).splitlines()[0][:240]
            self.disconnect()
            return {"connected": False, "version": self.version, "error": self.last_error}

    def ensure_stage(self, scene, url):
        if self.client is None:
            raise RuntimeError("OBS WebSocket 尚未连接")
        scenes = self._items(self.client.get_scene_list(), "scenes")
        if scene not in {self._field(s, "scene_name", "sceneName") for s in scenes}:
            self.client.create_scene(scene)
        video = self.client.get_video_settings()
        width = int(getattr(video, "base_width", 1920))
        height = int(getattr(video, "base_height", 1080))
        name = "凤凰女神 · Phoenix Studio"
        settings = {"url": url, "width": width, "height": height, "fps": 30,
                    "shutdown": False, "restart_when_active": False, "reroute_audio": False}
        inputs = self._items(self.client.get_input_list(), "inputs")
        if name in {self._field(s, "input_name", "inputName") for s in inputs}:
            self.client.set_input_settings(name, settings, True)
            items = self._items(self.client.get_scene_item_list(scene), "scene_items")
            if name not in {self._field(s, "source_name", "sourceName") for s in items}:
                self.client.create_scene_item(scene, name, True)
        else:
            self.client.create_input(scene, name, "browser_source", settings, True)
        item = self.client.get_scene_item_id(scene, name)
        self.client.set_scene_item_enabled(scene, item.scene_item_id, True)
        self.client.set_scene_item_transform(scene, item.scene_item_id,
            {"positionX": 0.0, "positionY": 0.0, "scaleX": 1.0, "scaleY": 1.0,
             "rotation": 0.0, "cropLeft": 0, "cropRight": 0, "cropTop": 0, "cropBottom": 0,
             "boundsType": "OBS_BOUNDS_NONE"})
        self.client.set_current_program_scene(scene)
        return scene

    def start_stream(self):
        if self.client is None:
            raise RuntimeError("OBS WebSocket 尚未连接")
        self.client.start_stream()

    def stop_stream(self):
        if self.client is None:
            raise RuntimeError("OBS WebSocket 尚未连接")
        self.client.stop_stream()
