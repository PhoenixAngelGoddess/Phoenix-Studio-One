"""Single local speech output; no music service or secondary audio queues."""
import threading
import numpy as np
import sounddevice as sd


class Player:
    def __init__(self):
        self.lock = threading.Lock()
        self.stream = None
        self.abort = threading.Event()
        self.done = threading.Event()
        self.done.set()

    @staticmethod
    def devices():
        apis = sd.query_hostapis()
        return [f"{d['name']} [{apis[d['hostapi']]['name']}]" for d in sd.query_devices() if d["max_output_channels"] > 0]

    @staticmethod
    def _resolve(name):
        if not name:
            return None
        apis = sd.query_hostapis()
        for i, d in enumerate(sd.query_devices()):
            if d["max_output_channels"] > 0 and f"{d['name']} [{apis[d['hostapi']]['name']}]" == name:
                return i
        raise RuntimeError("所选音频设备已不可用，请重新选择输出设备")

    def play_blocking(self, pcm, sr, device_name, volume, cancel_event=None):
        if cancel_event is not None and cancel_event.is_set():return
        device = self._resolve(device_name)
        info = sd.query_devices(device, "output") if device is not None else sd.query_devices(kind="output")
        rate = int(info["default_samplerate"])
        channels = min(2, int(info["max_output_channels"]))
        data = pcm.astype(np.float32) / 32768.0
        if data.ndim == 1:
            data = data[:, None]
        data = np.repeat(data, channels, axis=1) if data.shape[1] == 1 else data[:, :channels]
        if rate != sr:
            count = max(1, int(round(len(data) * rate / sr)))
            positions = np.linspace(0, len(data) - 1, count)
            data = np.stack([np.interp(positions, np.arange(len(data)), data[:, c]) for c in range(channels)], axis=1).astype(np.float32)
        data *= min(150, max(0, float(volume))) / 100
        position = 0
        self.abort.clear()
        self.done.clear()

        def callback(output, frames, _time, _status):
            nonlocal position
            output.fill(0)
            if self.abort.is_set() or (cancel_event is not None and cancel_event.is_set()):
                raise sd.CallbackStop
            count = min(frames, len(data) - position)
            output[:count] = data[position:position + count]
            position += count
            np.clip(output, -1, 1, out=output)
            if position >= len(data):
                raise sd.CallbackStop

        try:
            with sd.OutputStream(samplerate=rate, channels=channels, dtype="float32", device=device,
                                 callback=callback, finished_callback=self.done.set, latency="high") as stream:
                self.stream = stream
                self.done.wait()
        finally:
            self.stream = None
            self.done.set()

    def skip(self):
        self.abort.set()

    @property
    def playing(self):
        return not self.done.is_set()

    def close(self):
        self.skip()
        if self.stream is not None:
            try:
                self.stream.abort()
            except Exception:
                pass
        self.done.set()
