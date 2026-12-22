"""Original procedural tactile sound synthesizer for KursorAI.

Synthesizes soft crystalline tones, subtle low-end pulses, and lock transients purely
with NumPy (zero copyrighted or ripped audio assets). Automatically respects Quiet,
DND, Recording, and Meeting presence modes.
"""

from __future__ import annotations

import threading
from typing import Mapping

import numpy as np

SAMPLE_RATE = 24000
MUTED_PRESENCE_MODES = frozenset({"quiet", "dnd", "recording", "meeting"})
SFX_EVENTS = (
    "startup",
    "aperture_open",
    "six_eyes_awaken",
    "task_start",
    "route_deep",
    "verified_ok",
    "warning",
    "error",
    "dismiss",
    "shutdown",
)


def _env(n: int, attack: float = 0.015, decay: float = 0.25) -> np.ndarray:
    t = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    atk = np.clip(t / max(1e-4, attack), 0.0, 1.0)
    rel = np.exp(-t / max(1e-4, decay))
    return (atk * rel).astype(np.float32)


def _tone(freq: float, dur: float, *, amp: float = 0.35, attack: float = 0.02, decay: float = 0.35) -> np.ndarray:
    n = max(1, int(SAMPLE_RATE * dur))
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    wave = np.sin(2.0 * np.pi * freq * t)
    return (wave * _env(n, attack=attack, decay=decay) * amp).astype(np.float32)


def _glide(f0: float, f1: float, dur: float, *, amp: float = 0.30, attack: float = 0.02, decay: float = 0.45) -> np.ndarray:
    n = max(1, int(SAMPLE_RATE * dur))
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    freqs = np.linspace(f0, f1, n, dtype=np.float32)
    phase = 2.0 * np.pi * np.cumsum(freqs) / SAMPLE_RATE
    return (np.sin(phase) * _env(n, attack=attack, decay=decay) * amp).astype(np.float32)


def _mix(layers: list[tuple[float, np.ndarray]]) -> np.ndarray:
    total = max(int(offset * SAMPLE_RATE) + len(buf) for offset, buf in layers)
    out = np.zeros(total, dtype=np.float32)
    for offset, buf in layers:
        start = int(offset * SAMPLE_RATE)
        out[start : start + len(buf)] += buf
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > 0.92:
        out *= 0.92 / peak
    return np.clip(out, -1.0, 1.0).astype(np.float32)


def synthesize_cue(name: str) -> np.ndarray:
    """Return a clean mono float32 waveform (24 kHz) for a named KursorAI event."""
    ev = (name or "").strip().lower()
    if ev == "startup":
        return _mix([
            (0.00, _tone(220.0, 0.48, amp=0.18, attack=0.05, decay=0.45)),
            (0.06, _tone(440.0, 0.45, amp=0.20, attack=0.04, decay=0.38)),
            (0.16, _tone(659.25, 0.48, amp=0.22, attack=0.03, decay=0.36)),
        ])
    if ev == "aperture_open":
        return _mix([
            (0.00, _glide(280.0, 560.0, 0.28, amp=0.20, attack=0.04, decay=0.42)),
            (0.06, _tone(880.0, 0.26, amp=0.14, attack=0.05, decay=0.35)),
        ])
    if ev == "six_eyes_awaken":
        return _mix([
            (0.00, _glide(110.0, 220.0, 0.55, amp=0.26, attack=0.08, decay=0.55)),
            (0.08, _glide(440.0, 880.0, 0.48, amp=0.22, attack=0.05, decay=0.48)),
            (0.20, _tone(1318.5, 0.52, amp=0.18, attack=0.04, decay=0.42)),
            (0.26, _tone(1760.0, 0.44, amp=0.12, attack=0.05, decay=0.36)),
        ])
    if ev == "task_start":
        return _tone(520.0, 0.11, amp=0.20, attack=0.02, decay=0.32)
    if ev == "route_deep":
        return _mix([
            (0.00, _tone(329.63, 0.20, amp=0.20, attack=0.02, decay=0.38)),
            (0.08, _tone(493.88, 0.26, amp=0.22, attack=0.02, decay=0.38)),
        ])
    if ev == "verified_ok":
        return _mix([
            (0.00, _tone(587.33, 0.16, amp=0.22, attack=0.02, decay=0.34)),
            (0.07, _tone(880.0, 0.24, amp=0.24, attack=0.02, decay=0.38)),
        ])
    if ev == "warning":
        return _mix([
            (0.00, _tone(415.30, 0.14, amp=0.22, attack=0.02, decay=0.35)),
            (0.11, _tone(349.23, 0.18, amp=0.20, attack=0.02, decay=0.35)),
        ])
    if ev == "error":
        return _mix([
            (0.00, _glide(280.0, 165.0, 0.26, amp=0.26, attack=0.02, decay=0.40)),
        ])
    if ev == "dismiss":
        return _glide(520.0, 260.0, 0.14, amp=0.16, attack=0.02, decay=0.36)
    if ev == "shutdown":
        return _mix([
            (0.00, _tone(440.0, 0.26, amp=0.18, attack=0.03, decay=0.38)),
            (0.12, _glide(329.63, 196.0, 0.36, amp=0.20, attack=0.04, decay=0.42)),
        ])
    raise ValueError(f"Unknown SFX event: {name}")


class SoundFXEngine:
    """Cached, non-blocking procedural SFX engine with presence-mode auto-muting."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        sfx_volume: float = 0.45,
        master_volume: float = 1.0,
        presence_mode: str = "active",
    ) -> None:
        self.enabled = bool(enabled)
        self.sfx_volume = max(0.0, min(1.0, float(sfx_volume)))
        self.master_volume = max(0.0, min(1.0, float(master_volume)))
        self.presence_mode = (presence_mode or "active").strip().lower()
        self._cache: dict[str, np.ndarray] = {}
        self._lock = threading.Lock()

    def should_play(self) -> bool:
        if not self.enabled:
            return False
        if self.presence_mode in MUTED_PRESENCE_MODES:
            return False
        return (self.sfx_volume * self.master_volume) > 0.001

    def get_buffer(self, event: str) -> np.ndarray:
        key = event.strip().lower()
        with self._lock:
            buf = self._cache.get(key)
            if buf is None:
                buf = synthesize_cue(key)
                self._cache[key] = buf
            gain = float(self.sfx_volume * self.master_volume)
            return (buf * gain).astype(np.float32)

    def play(self, event: str) -> bool:
        """Play a cue asynchronously; returns True if playback was dispatched."""
        if not self.should_play():
            return False
        try:
            pcm = self.get_buffer(event)
        except ValueError:
            return False

        def _worker() -> None:
            try:
                import sounddevice as sd

                sd.play(pcm, samplerate=SAMPLE_RATE, blocking=False)
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True, name="kursor-sfx").start()
        return True

    def update_settings(self, values: Mapping[str, object]) -> None:
        if "sfx_enabled" in values:
            self.enabled = bool(values["sfx_enabled"])
        if "sfx_volume" in values:
            self.sfx_volume = max(0.0, min(1.0, float(values["sfx_volume"])))  # type: ignore[arg-type]
        if "master_volume" in values:
            self.master_volume = max(0.0, min(1.0, float(values["master_volume"])))  # type: ignore[arg-type]
        if "presence_mode" in values:
            self.presence_mode = str(values["presence_mode"]).strip().lower()
