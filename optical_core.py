"""Lightweight procedural Optical Core (Gojo Six Eyes + Original Azure Core) for KursorAI.

Designed specifically for low-overhead rendering on dual-core CPUs / integrated GPUs:
all intricate iris filaments, nebula veins, and refractive caustics are rendered ONCE
into cached offscreen QPixmap layers and composited smoothly with blindfold-lift /
aperture-parting reveal animation only while active (near-zero CPU at rest).
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

OPTICAL_THEMES = ("crimson_cloud", "six_eyes", "azure_core")
OPTICAL_MODES = ("standard", "awakened")
STARTUP_PHASES = (
    "DORMANT",
    "INITIAL_ACTIVATION",
    "ASSEMBLY",
    "ALIGNMENT",
    "OPTICAL_ACTIVATION",
    "READINESS",
    "GREETING",
    "AMBIENT",
)


def _quintic_ease(t: float) -> float:
    x = max(0.0, min(1.0, float(t)))
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


@dataclass
class OpticalCoreState:
    """Tracks theme, honest awakening state, blindfold-lift progress & motion intensity."""

    theme: str = "crimson_cloud"
    mode: str = "standard"
    reason: str = ""
    motion_intensity: int = 2
    reduced_motion: bool = False
    reveal_progress: float = 0.0  # 0.0 = blindfold/aperture closed, 1.0 = fully unveiled
    awaken_blend: float = 0.0  # 0.0 = standard serene iris, 1.0 = awakened refractive iris
    _anim_start: float = field(default_factory=time.monotonic, repr=False)
    _anim_duration: float = field(default=0.85, repr=False)
    _from_reveal: float = field(default=0.0, repr=False)
    _target_reveal: float = field(default=0.0, repr=False)
    _from_blend: float = field(default=0.0, repr=False)
    _target_blend: float = field(default=0.0, repr=False)

    def __post_init__(self) -> None:
        self.theme = self.theme if self.theme in OPTICAL_THEMES else "crimson_cloud"
        self.mode = self.mode if self.mode in OPTICAL_MODES else "standard"
        self.motion_intensity = max(1, min(4, int(self.motion_intensity or 2)))

    def trigger_awaken(self, *, reason: str = "user_command", now: float | None = None) -> None:
        """Transition honestly into the Awakened optical state with blindfold-lift reveal."""
        t = time.monotonic() if now is None else now
        self.mode = "awakened"
        self.reason = (reason or "user_command").strip()
        if self.reduced_motion:
            self.reveal_progress = 1.0
            self.awaken_blend = 1.0
            self._from_reveal = self._target_reveal = 1.0
            self._from_blend = self._target_blend = 1.0
            self._anim_start = t
            self._anim_duration = 0.0
            return
        self._from_reveal = self.reveal_progress
        self._target_reveal = 1.0
        self._from_blend = self.awaken_blend
        self._target_blend = 1.0
        self._anim_start = t
        # Level 1 shortest, Level 4 most cinematic (still brisk ~0.55..1.15s)
        self._anim_duration = 0.45 + 0.18 * self.motion_intensity

    def trigger_standard(self, *, now: float | None = None) -> None:
        """Return calmly to the serene Standard optical state."""
        t = time.monotonic() if now is None else now
        self.mode = "standard"
        self.reason = ""
        if self.reduced_motion:
            self.reveal_progress = 0.0
            self.awaken_blend = 0.0
            self._from_reveal = self._target_reveal = 0.0
            self._from_blend = self._target_blend = 0.0
            self._anim_start = t
            self._anim_duration = 0.0
            return
        self._from_reveal = self.reveal_progress
        self._target_reveal = 0.0
        self._from_blend = self.awaken_blend
        self._target_blend = 0.0
        self._anim_start = t
        self._anim_duration = 0.45

    def step(self, now: float | None = None) -> bool:
        """Advance transition animation; return True if still animating."""
        t = time.monotonic() if now is None else now
        if self._anim_duration <= 0.0 or self.reduced_motion:
            self.reveal_progress = self._target_reveal
            self.awaken_blend = self._target_blend
            return False
        raw = (t - self._anim_start) / self._anim_duration
        if raw >= 1.0:
            self.reveal_progress = self._target_reveal
            self.awaken_blend = self._target_blend
            return False
        eased = _quintic_ease(raw)
        self.reveal_progress = self._from_reveal + (self._target_reveal - self._from_reveal) * eased
        self.awaken_blend = self._from_blend + (self._target_blend - self._from_blend) * eased
        return True

    @property
    def is_animating(self) -> bool:
        return (
            abs(self.reveal_progress - self._target_reveal) > 1e-3
            or abs(self.awaken_blend - self._target_blend) > 1e-3
        )


class StartupReadinessTracker:
    """Tracks real component readiness across the 8-phase startup sequence."""

    def __init__(self, *, quiet_startup: bool = False) -> None:
        self.quiet_startup = quiet_startup
        self.phase: str = "AMBIENT" if quiet_startup else "DORMANT"
        self.components: dict[str, bool] = {
            "config": False,
            "audio": False,
            "screen": False,
            "live_api": False,
            "memory": False,
        }

    def mark_ready(self, component: str, ready: bool = True) -> str:
        if component in self.components:
            self.components[component] = bool(ready)
        self._advance_phase()
        return self.phase

    def skip_to_ambient(self) -> str:
        self.phase = "AMBIENT"
        return self.phase

    @property
    def ready_count(self) -> int:
        return sum(1 for v in self.components.values() if v)

    @property
    def all_ready(self) -> bool:
        return all(self.components.values())

    def _advance_phase(self) -> None:
        if self.quiet_startup or self.phase == "AMBIENT":
            return
        if self.all_ready:
            self.phase = "READINESS"
        elif self.components["live_api"]:
            self.phase = "OPTICAL_ACTIVATION"
        elif self.components["screen"] and self.components["audio"]:
            self.phase = "ALIGNMENT"
        elif self.components["memory"] or self.components["audio"]:
            self.phase = "ASSEMBLY"
        elif self.components["config"]:
            self.phase = "INITIAL_ACTIVATION"


# --- Cached Offscreen Procedural Optical Layer Rendering (PySide6) ---

_LAYER_CACHE: dict[tuple[str, str, int], object] = {}


def _deterministic_angle(idx: int, total: int, jitter: float = 0.0) -> float:
    base = (2.0 * math.pi * idx) / max(1, total)
    wave = math.sin(idx * 12.9898 + 4.1414) * jitter
    return base + wave


def render_optical_layer(theme: str, mode: str, size: int = 256):
    """Render and cache a procedural multi-layered optical iris QPixmap."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

    norm_theme = theme if theme in {"six_eyes", "azure_core"} else "six_eyes"
    norm_mode = mode if mode in OPTICAL_MODES else "standard"
    px = max(48, min(512, int(size)))
    key = (norm_theme, norm_mode, px)
    cached = _LAYER_CACHE.get(key)
    if cached is not None:
        return cached

    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    cx = cy = px / 2.0
    outer_r = px * 0.44
    iris_r = px * 0.365
    pupil_r = px * (0.115 if norm_mode == "standard" else 0.105)

    # Outer controlled aura (restrained so it never blooms or clips)
    aura = QRadialGradient(cx, cy, outer_r * 1.12)
    if norm_theme == "azure_core":
        if norm_mode == "awakened":
            aura.setColorAt(0.0, QColor(56, 189, 248, 220))
            aura.setColorAt(0.68, QColor(2, 132, 199, 130))
            aura.setColorAt(1.0, QColor(2, 132, 199, 0))
        else:
            aura.setColorAt(0.0, QColor(125, 211, 252, 150))
            aura.setColorAt(0.70, QColor(14, 165, 233, 60))
            aura.setColorAt(1.0, QColor(14, 165, 233, 0))
    else:
        if norm_mode == "awakened":
            aura.setColorAt(0.0, QColor(186, 230, 253, 245))
            aura.setColorAt(0.64, QColor(14, 165, 233, 175))
            aura.setColorAt(0.84, QColor(29, 78, 216, 95))
            aura.setColorAt(1.0, QColor(29, 78, 216, 0))
        else:
            aura.setColorAt(0.0, QColor(224, 242, 254, 180))
            aura.setColorAt(0.68, QColor(125, 211, 252, 95))
            aura.setColorAt(1.0, QColor(56, 189, 248, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(aura)
    painter.drawEllipse(QPointF(cx, cy), outer_r * 1.12, outer_r * 1.12)

    # Sclera / crisp dark-to-ice limbal housing
    limbal = QRadialGradient(cx, cy, iris_r * 1.07)
    if norm_mode == "awakened":
        limbal.setColorAt(0.0, QColor(240, 249, 255, 255))
        limbal.setColorAt(0.80, QColor(14, 165, 233, 250))
        limbal.setColorAt(0.95, QColor(23, 37, 84, 255))
        limbal.setColorAt(1.0, QColor(224, 242, 254, 220))
    else:
        limbal.setColorAt(0.0, QColor(248, 250, 252, 255))
        limbal.setColorAt(0.86, QColor(125, 211, 252, 245))
        limbal.setColorAt(0.96, QColor(30, 58, 138, 225))
        limbal.setColorAt(1.0, QColor(240, 249, 255, 210))
    painter.setBrush(limbal)
    painter.drawEllipse(QPointF(cx, cy), iris_r * 1.07, iris_r * 1.07)

    # Primary crystalline iris gradient
    iris_grad = QRadialGradient(cx, cy - iris_r * 0.14, iris_r * 1.05)
    if norm_theme == "azure_core":
        if norm_mode == "awakened":
            iris_grad.setColorAt(0.0, QColor(224, 242, 254, 255))
            iris_grad.setColorAt(0.32, QColor(56, 189, 248, 255))
            iris_grad.setColorAt(0.68, QColor(3, 105, 161, 255))
            iris_grad.setColorAt(1.0, QColor(12, 25, 62, 255))
        else:
            iris_grad.setColorAt(0.0, QColor(240, 249, 255, 255))
            iris_grad.setColorAt(0.45, QColor(125, 211, 252, 255))
            iris_grad.setColorAt(0.82, QColor(14, 116, 144, 255))
            iris_grad.setColorAt(1.0, QColor(15, 23, 42, 255))
    elif norm_mode == "awakened":
        iris_grad.setColorAt(0.0, QColor(255, 255, 255, 255))
        iris_grad.setColorAt(0.24, QColor(186, 230, 253, 255))
        iris_grad.setColorAt(0.52, QColor(56, 189, 248, 255))
        iris_grad.setColorAt(0.76, QColor(29, 78, 216, 255))
        iris_grad.setColorAt(0.95, QColor(15, 23, 62, 255))
        iris_grad.setColorAt(1.0, QColor(7, 12, 34, 255))
    else:
        # Serene winter-sky crystalline Rikugan Standard
        iris_grad.setColorAt(0.0, QColor(248, 252, 255, 255))
        iris_grad.setColorAt(0.35, QColor(186, 230, 253, 255))
        iris_grad.setColorAt(0.72, QColor(103, 198, 245, 255))
        iris_grad.setColorAt(0.94, QColor(30, 64, 145, 255))
        iris_grad.setColorAt(1.0, QColor(15, 23, 42, 255))

    painter.setBrush(iris_grad)
    painter.drawEllipse(QPointF(cx, cy), iris_r, iris_r)

    # Translucent white-cyan cloud-like filaments / nebula veins
    filament_count = 42 if norm_mode == "standard" else 68
    for i in range(filament_count):
        ang = _deterministic_angle(i, filament_count, jitter=0.08)
        r0 = pupil_r * (1.06 + 0.14 * (i % 3))
        r1 = iris_r * (0.76 + 0.19 * abs(math.sin(i * 1.73)))
        swirl = (0.09 if norm_mode == "standard" else 0.24) * (1 if i % 2 == 0 else -1)
        p0 = QPointF(cx + math.cos(ang) * r0, cy + math.sin(ang) * r0)
        pm_pt = QPointF(
            cx + math.cos(ang + swirl) * ((r0 + r1) * 0.52),
            cy + math.sin(ang + swirl) * ((r0 + r1) * 0.52),
        )
        p1 = QPointF(cx + math.cos(ang + swirl * 0.35) * r1, cy + math.sin(ang + swirl * 0.35) * r1)
        path = QPainterPath(p0)
        path.quadTo(pm_pt, p1)
        if norm_mode == "awakened" and i % 4 == 0:
            col = QColor(240, 249, 255, 210)
            w = max(1.0, px * 0.0085)
        elif norm_mode == "awakened" and i % 3 == 0:
            col = QColor(30, 64, 175, 165)
            w = max(0.8, px * 0.007)
        else:
            col = QColor(224, 242, 254, 115 if norm_mode == "standard" else 145)
            w = max(0.7, px * 0.0055)
        painter.setPen(QPen(col, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

    # Concentric refractive Limitless geometry rings (stronger in Awakened state)
    ring_specs = (
        [(0.48, 70, 0.8), (0.72, 95, 1.0)]
        if norm_mode == "standard"
        else [(0.38, 170, 1.2), (0.54, 145, 1.0), (0.70, 195, 1.3), (0.86, 120, 0.9)]
    )
    for frac, alpha, thick in ring_specs:
        rr = iris_r * frac
        painter.setPen(QPen(QColor(224, 242, 254, alpha), max(0.8, thick * px / 256.0)))
        painter.drawEllipse(QPointF(cx, cy), rr, rr)

    # Awakened prismatic caustic arcs
    if norm_mode == "awakened":
        for k in range(6):
            start_deg = k * 60 + 12
            span_deg = 28 if norm_theme == "six_eyes" else 20
            col = QColor(186, 230, 253, 185) if k % 2 == 0 else QColor(125, 211, 252, 160)
            painter.setPen(QPen(col, max(1.1, px * 0.009), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            rr = iris_r * (0.62 if k % 2 == 0 else 0.78)
            painter.drawArc(
                int(cx - rr),
                int(cy - rr),
                int(rr * 2),
                int(rr * 2),
                int(start_deg * 16),
                int(span_deg * 16),
            )

    # Thin luminous pale-white outer limbal ring
    painter.setPen(QPen(QColor(240, 249, 255, 235 if norm_mode == "awakened" else 200), max(1.4, px * 0.011)))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QPointF(cx, cy), iris_r, iris_r)

    # Deep-void / navy central pupil
    pupil_grad = QRadialGradient(cx, cy, pupil_r * 1.1)
    pupil_grad.setColorAt(0.0, QColor(2, 4, 12, 255))
    pupil_grad.setColorAt(0.75, QColor(7, 13, 34, 255))
    pupil_grad.setColorAt(1.0, QColor(56, 189, 248, 210 if norm_mode == "awakened" else 120))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(pupil_grad)
    painter.drawEllipse(QPointF(cx, cy), pupil_r, pupil_r)

    # Crisp corneal specular reflections
    painter.setBrush(QColor(255, 255, 255, 235))
    painter.drawEllipse(QPointF(cx - iris_r * 0.30, cy - iris_r * 0.34), iris_r * 0.14, iris_r * 0.095)
    painter.setBrush(QColor(224, 242, 254, 185))
    painter.drawEllipse(QPointF(cx + iris_r * 0.28, cy + iris_r * 0.32), iris_r * 0.065, iris_r * 0.05)

    painter.end()
    _LAYER_CACHE[key] = pm
    return pm


def paint_optical_core(
    painter,
    cx: float,
    cy: float,
    radius: float,
    *,
    theme: str,
    awaken_blend: float,
    reveal_progress: float,
    phase: float,
    show_blindfold: bool = False,
) -> None:
    """Composite cached Standard + Awakened layers with rotation and optional blindfold-lift."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QLinearGradient, QPen

    size = max(96, min(320, int(radius * 2.8)))
    std_pm = render_optical_layer(theme, "standard", size=size)
    awk_pm = render_optical_layer(theme, "awakened", size=size)
    draw_sz = radius * 2.45
    rect = QRectF(-draw_sz / 2.0, -draw_sz / 2.0, draw_sz, draw_sz)

    painter.save()
    painter.translate(cx, cy)

    # Gentle living micro-rotation (faster only when awakened)
    rot_deg = math.sin(phase * 0.45) * 4.0 + (phase * 7.5 * awaken_blend if awaken_blend > 0.05 else 0.0)
    painter.save()
    painter.rotate(rot_deg)
    painter.setOpacity(max(0.0, 1.0 - awaken_blend * 0.85))
    painter.drawPixmap(rect, std_pm, QRectF(std_pm.rect()))
    if awaken_blend > 0.01:
        painter.setOpacity(min(1.0, awaken_blend))
        painter.drawPixmap(rect, awk_pm, QRectF(awk_pm.rect()))
    painter.restore()

    # Optional authored blindfold-lift / aperture-parting reveal (clipped smoothly to eye silhouette)
    if show_blindfold and reveal_progress < 0.995:
        from PySide6.QtGui import QPainterPath

        clip_path = QPainterPath()
        clip_r = radius * 1.12
        clip_path.addEllipse(QPointF(0, 0), clip_r, clip_r)
        painter.save()
        painter.setClipPath(clip_path)
        gap_half = clip_r * _quintic_ease(reveal_progress)
        band_w = clip_r * 2.2
        band_h = clip_r * 1.2
        painter.setPen(Qt.PenStyle.NoPen)
        for sign in (-1.0, 1.0):
            top_y = sign * gap_half if sign > 0 else -(gap_half + band_h)
            grad = QLinearGradient(0, top_y, 0, top_y + band_h)
            grad.setColorAt(0.0, QColor(8, 12, 24, 246))
            grad.setColorAt(1.0, QColor(15, 23, 42, 246))
            painter.setBrush(grad)
            painter.drawRect(QRectF(-band_w / 2.0, top_y, band_w, band_h))
            edge_y = sign * gap_half
            painter.setPen(QPen(QColor(186, 230, 253, int(230 * (1.0 - reveal_progress * 0.35))), 2.0))
            painter.drawLine(QPointF(-band_w / 2.0, edge_y), QPointF(band_w / 2.0, edge_y))
            painter.setPen(Qt.PenStyle.NoPen)
        painter.restore()

    painter.restore()
