"""Capture system/meeting audio from a loopback input device (BlackHole).

Audio is captured at the device's native sample rate, mixed down to mono,
resampled to 16 kHz, and yielded as int16 PCM bytes — the format Vosk expects.
"""

import queue

import numpy as np
import sounddevice as sd

TARGET_RATE = 16000


def list_input_devices() -> list[str]:
    return [
        f"[{i}] {d['name']} ({int(d['default_samplerate'])} Hz, "
        f"{d['max_input_channels']} ch)"
        for i, d in enumerate(sd.query_devices())
        if d["max_input_channels"] > 0
    ]


def find_device(name_fragment: str) -> int:
    matches = [
        i
        for i, d in enumerate(sd.query_devices())
        if d["max_input_channels"] > 0 and name_fragment.lower() in d["name"].lower()
    ]
    if not matches:
        raise RuntimeError(
            f"No input device matching {name_fragment!r}. "
            "Is BlackHole installed? Run with --list-devices to see options."
        )
    return matches[0]


class AudioCapture:
    """Pulls audio from the loopback device into a queue of 16 kHz PCM chunks."""

    def __init__(self, device_name: str, block_seconds: float = 0.1):
        self.device = find_device(device_name)
        info = sd.query_devices(self.device)
        self.native_rate = int(info["default_samplerate"])
        self.blocksize = int(self.native_rate * block_seconds)
        self._queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=100)
        self._stream: sd.InputStream | None = None

    def _callback(self, indata, frames, time_info, status):
        try:
            self._queue.put_nowait(indata.mean(axis=1).copy())
        except queue.Full:
            pass  # consumer stalled; dropping audio beats unbounded growth

    def start(self):
        self._stream = sd.InputStream(
            device=self.device,
            channels=min(2, sd.query_devices(self.device)["max_input_channels"]),
            samplerate=self.native_rate,
            blocksize=self.blocksize,
            dtype="float32",
            callback=self._callback,
        )
        self._stream.start()

    def stop(self):
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def read(self, timeout: float = 0.5) -> bytes | None:
        """Return the next chunk as 16 kHz mono int16 bytes, or None on timeout."""
        try:
            mono = self._queue.get(timeout=timeout)
        except queue.Empty:
            return None
        if self.native_rate != TARGET_RATE:
            n_out = int(len(mono) * TARGET_RATE / self.native_rate)
            mono = np.interp(
                np.linspace(0, len(mono), n_out, endpoint=False),
                np.arange(len(mono)),
                mono,
            )
        pcm = (np.clip(mono, -1.0, 1.0) * 32767).astype(np.int16)
        return pcm.tobytes()
