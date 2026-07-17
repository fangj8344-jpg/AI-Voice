from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import sounddevice as sd
import soundfile as sf


@dataclass
class DeviceInfo:
    index: int
    name: str
    channels: int


class Recorder:
    def __init__(self, sample_rate: int = 44100, channels: int = 1) -> None:
        self.sample_rate = sample_rate
        self.channels = channels
        self._stream: sd.InputStream | None = None
        self._chunks: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._recording = False
        self.device: int | None = None
        self.device_name: str = "默认麦克风"
        self._level = 0.0

    @property
    def recording(self) -> bool:
        return self._recording

    @property
    def level(self) -> float:
        return self._level

    def list_input_devices(self) -> list[DeviceInfo]:
        devices = sd.query_devices()
        result: list[DeviceInfo] = []
        for i, d in enumerate(devices):
            if int(d.get("max_input_channels", 0)) > 0:
                result.append(DeviceInfo(index=i, name=str(d["name"]), channels=int(d["max_input_channels"])))
        return result

    def set_device(self, index: int | None, name: str | None = None) -> None:
        self.device = index
        if name:
            self.device_name = name
        elif index is not None:
            info = sd.query_devices(index)
            self.device_name = str(info["name"])
        else:
            self.device_name = "默认麦克风"

    def start(self) -> None:
        if self._recording:
            return
        self._chunks = []
        self._level = 0.0

        def callback(indata, frames, time, status):  # noqa: ANN001
            if status:
                pass
            with self._lock:
                self._chunks.append(indata.copy())
                self._level = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2)))

        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=self.channels,
            dtype="float32",
            device=self.device,
            callback=callback,
        )
        self._stream.start()
        self._recording = True

    def stop(self) -> tuple[np.ndarray, float]:
        if not self._recording:
            return np.zeros((0, self.channels), dtype=np.float32), 0.0
        assert self._stream is not None
        self._stream.stop()
        self._stream.close()
        self._stream = None
        self._recording = False
        with self._lock:
            if not self._chunks:
                audio = np.zeros((0, self.channels), dtype=np.float32)
            else:
                audio = np.concatenate(self._chunks, axis=0)
            self._chunks = []
        duration = float(audio.shape[0] / self.sample_rate) if audio.size else 0.0
        self._level = 0.0
        return audio, duration

    def save_wav(self, audio: np.ndarray, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(path), audio, self.sample_rate)

    def play(self, path: Path, on_done: Callable[[], None] | None = None) -> None:
        data, sr = sf.read(str(path), dtype="float32")

        def _run() -> None:
            sd.play(data, sr)
            sd.wait()
            if on_done:
                on_done()

        threading.Thread(target=_run, daemon=True).start()

    def stop_playback(self) -> None:
        sd.stop()


def record_fixed_seconds(seconds: float, sample_rate: int = 44100, device: int | None = None) -> np.ndarray:
    frames = int(seconds * sample_rate)
    audio = sd.rec(frames, samplerate=sample_rate, channels=1, dtype="float32", device=device)
    sd.wait()
    return audio
