"""KursorAI PySide6 floating pill UI, ambient screen glow, and cursor aura."""

from __future__ import annotations

import math
import queue
import threading
import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSystemTrayIcon,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

import win32_input
from config import (
    OPTICAL_THEMES,
    PRESENCE_MODES,
    AppConfig,
    save_env_settings,
)
from cursor_skin import ASSETS_DIR, CursorSkinManager, ensure_kursor_assets
from optical_core import OpticalCoreState, paint_optical_core


class LiveOverlayHUD:
    """Thread-safe event bridge between the async agent and the KursorAI PySide6 UI."""

    def __init__(
        self,
        on_stop: Callable[[], None] | None = None,
        on_prompt: Callable[[str], None] | None = None,
        on_toggle_pause: Callable[[bool], None] | None = None,
    ) -> None:
        self.on_stop = on_stop
        self.on_prompt = on_prompt
        self.on_toggle_pause = on_toggle_pause
        self._queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._closed = threading.Event()

    def start(self) -> None:
        """No-op when managed by the main-thread Qt event loop."""

    def append(self, text: str, *, newline: bool = True) -> None:
        if not self._closed.is_set():
            self._queue.put(("append", text + ("\n" if newline else "")))

    def set_status(self, status: str) -> None:
        if not self._closed.is_set():
            self._queue.put(("status", status))

    def trigger_click_ripple(self, px: int, py: int) -> None:
        if not self._closed.is_set():
            self._queue.put(("ripple", (int(px), int(py))))

    def trigger_target_flash(self, px: int, py: int) -> None:
        if not self._closed.is_set():
            self._queue.put(("flash", (int(px), int(py))))

    def set_caption(self, text: str, *, role: str = "ai") -> None:
        if not self._closed.is_set():
            self._queue.put(("caption", (role, str(text))))

    def trigger_optical_mode(self, mode: str, *, reason: str = "user_command") -> None:
        if not self._closed.is_set():
            self._queue.put(("optical", (str(mode), str(reason))))

    def set_presence_mode(self, mode: str) -> None:
        if not self._closed.is_set():
            self._queue.put(("presence", str(mode)))

    def request_confirmation(self, summary: str, *, timeout: float = 30.0) -> bool:
        """Thread-safe GUI approval prompt so windowless KursorAI.exe confirms risky actions."""
        if self._closed.is_set():
            return False
        done = threading.Event()
        holder = [False]
        self._queue.put(("confirm", (str(summary), done, holder)))
        done.wait(timeout=timeout)
        return bool(holder[0])

    def drain_events(self) -> list[tuple[str, object]]:
        items: list[tuple[str, object]] = []
        while True:
            try:
                items.append(self._queue.get_nowait())
            except queue.Empty:
                break
        return items

    def close(self) -> None:
        self._closed.set()
        self._queue.put(("close", ""))


class KursorOrbWidget(QWidget):
    """Pure vector-rendered shiny crimson-red KursorAI cloud + rounded pointer emblem (4K/HiDPI)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(46, 46)
        self._phase = 0.0
        self._mode = "listening"  # listening | running | paused
        self._optical_theme = "crimson_cloud"
        self._awaken_blend = 0.0
        self._reveal_progress = 1.0

    def set_mode(self, mode: str) -> None:
        self._mode = mode

    def set_optical_state(self, theme: str, *, awaken_blend: float = 0.0, reveal_progress: float = 1.0) -> None:
        self._optical_theme = theme if theme in OPTICAL_THEMES else "crimson_cloud"
        self._awaken_blend = float(awaken_blend)
        self._reveal_progress = float(reveal_progress)
        self.update()

    def set_mode(self, mode: str) -> None:
        self._mode = mode

    def advance(self, phase: float) -> None:
        self._phase = phase
        self.update()

    @staticmethod
    def _cloud_path(cx: float, cy: float, r: float) -> QPainterPath:
        puffs = [
            (0.0, -0.36, 0.44),
            (-0.40, -0.06, 0.37),
            (0.40, -0.06, 0.37),
            (-0.24, 0.28, 0.39),
            (0.24, 0.28, 0.39),
            (0.0, 0.04, 0.48),
        ]
        path = QPainterPath()
        for ox, oy, rr in puffs:
            sub = QPainterPath()
            sub.addEllipse(QPointF(cx + ox * r, cy + oy * r), rr * r, rr * r)
            path = path.united(sub)
        return path

    @staticmethod
    def _rounded_pointer_path(cx: float, cy: float, r: float) -> QPainterPath:
        pts = [
            QPointF(cx - 0.22 * r, cy - 0.20 * r),
            QPointF(cx + 0.30 * r, cy - 0.02 * r),
            QPointF(cx - 0.04 * r, cy + 0.32 * r),
        ]
        path = QPainterPath()
        n = len(pts)
        round_frac = 0.28
        for i in range(n):
            p_prev = pts[(i - 1) % n]
            p_curr = pts[i]
            p_next = pts[(i + 1) % n]
            a = QPointF(
                p_curr.x() + (p_prev.x() - p_curr.x()) * round_frac,
                p_curr.y() + (p_prev.y() - p_curr.y()) * round_frac,
            )
            b = QPointF(
                p_curr.x() + (p_next.x() - p_curr.x()) * round_frac,
                p_curr.y() + (p_next.y() - p_curr.y()) * round_frac,
            )
            if i == 0:
                path.moveTo(a)
            else:
                path.lineTo(a)
            path.quadTo(p_curr, b)
        path.closeSubpath()
        return path

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        cx, cy = self.width() / 2.0, self.height() / 2.0
        pulse = 0.5 + 0.5 * math.sin(self._phase)

        if self._optical_theme in {"six_eyes", "azure_core"}:
            if self._mode == "paused":
                painter.setOpacity(0.55)
            paint_optical_core(
                painter,
                cx,
                cy,
                16.8 + 0.9 * pulse,
                theme=self._optical_theme,
                awaken_blend=self._awaken_blend,
                reveal_progress=self._reveal_progress,
                phase=self._phase,
                show_blindfold=False,
            )
            return

        if self._mode == "paused":
            glow_alpha = 45
            scale = 0.90
            painter.setOpacity(0.6)
        elif self._mode == "running":
            glow_alpha = int(150 + 70 * pulse)
            scale = 0.95 + 0.06 * pulse
        else:
            glow_alpha = int(110 + 55 * pulse)
            scale = 0.93 + 0.04 * pulse

        # Outer crimson-red ambient halo
        aura = QRadialGradient(QPointF(cx, cy), 23.0)
        aura.setColorAt(0.0, QColor(239, 68, 68, glow_alpha))
        aura.setColorAt(0.65, QColor(220, 38, 38, glow_alpha // 3))
        aura.setColorAt(1.0, QColor(239, 68, 68, 0))
        painter.setBrush(aura)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx, cy), 23.0, 23.0)

        r = 18.2 * scale
        cloud = self._cloud_path(cx, cy, r)
        # Crisp rose-white frosty cloud border + luminous ruby-scarlet radial fill
        cloud_fill = QRadialGradient(QPointF(cx - 2.5, cy - 3.0), r * 1.15)
        cloud_fill.setColorAt(0.0, QColor(254, 202, 202))
        cloud_fill.setColorAt(0.52, QColor(239, 68, 68))
        cloud_fill.setColorAt(1.0, QColor(185, 28, 28))
        painter.setBrush(cloud_fill)
        painter.setPen(QPen(QColor(255, 241, 242, 248), 1.9))
        painter.drawPath(cloud)

        # Glossy glass highlight clipped to the upper cloud dome
        painter.save()
        painter.setClipPath(cloud)
        sheen = QLinearGradient(QPointF(cx, cy - r), QPointF(cx, cy))
        sheen.setColorAt(0.0, QColor(255, 255, 255, 130))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setBrush(sheen)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(cx - r * 0.72, cy - r * 0.92, r * 1.44, r * 0.95))
        painter.restore()

        # Crisp dark-ruby rounded pointer in the center
        ptr = self._rounded_pointer_path(cx, cy, r * 0.98)
        painter.setBrush(QColor(42, 5, 13))
        painter.setPen(QPen(QColor(255, 228, 232, 165), 0.9))
        painter.drawPath(ptr)


class ScreenEdgeGlowOverlay(QWidget):
    """Click-through ambient sky-blue edge glow around the active screen."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("KursorAI Edge Glow")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._phase = 0.0
        self._mode = "listening"
        screen = QApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())

    def set_state(self, phase: float, mode: str) -> None:
        self._phase = phase
        self._mode = mode
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        if self._mode == "paused":
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pulse = 0.5 + 0.5 * math.sin(self._phase)
        alpha = int(58 + 42 * pulse) if self._mode == "running" else int(28 + 22 * pulse)
        edge = 18 if self._mode == "running" else 13
        w, h = float(self.width()), float(self.height())

        c_edge = QColor(239, 68, 68, alpha)
        c_clear = QColor(239, 68, 68, 0)

        for start, end, rect in (
            (QPointF(0, 0), QPointF(0, edge), QRectF(0, 0, w, edge)),
            (QPointF(0, h), QPointF(0, h - edge), QRectF(0, h - edge, w, edge)),
            (QPointF(0, 0), QPointF(edge, 0), QRectF(0, 0, edge, h)),
            (QPointF(w, 0), QPointF(w - edge, 0), QRectF(w - edge, 0, edge, h)),
        ):
            grad = QLinearGradient(start, end)
            grad.setColorAt(0.0, c_edge)
            grad.setColorAt(1.0, c_clear)
            painter.fillRect(rect, grad)


class CartoonSpringCursor:
    """Underdamped cartoon spring physics for velocity-aligned rotation and squash-stretch."""

    def __init__(self, initial_angle: float = -135.0) -> None:
        self.angle_deg: float = float(initial_angle)
        self.angle_vel: float = 0.0
        self.squash: float = 0.0
        self.squash_vel: float = 0.0

    def impulse(self, *, angle_kick: float = 0.0, squash_kick: float = -0.26) -> None:
        """Apply a playful cartoon spring kick (e.g. click, takeoff, or touchdown)."""
        self.angle_vel += float(angle_kick)
        self.squash_vel += float(squash_kick) * 14.0

    def step(
        self,
        dx: float,
        dy: float,
        dt: float,
        *,
        resting_angle: float = -135.0,
        idle_wobble: float = 0.0,
    ) -> tuple[float, float, float]:
        """Advance spring ODE and return (angle_deg, scale_x, scale_y)."""
        step_dt = max(0.002, min(0.035, float(dt)))
        speed = math.hypot(dx, dy) / step_dt
        if speed > 38.0:
            # Symmetric pointer nose points dead-on +X (0 deg), matching atan2(dy, dx) directly
            target_angle = math.degrees(math.atan2(dy, dx))
            stretch_target = min(0.28, speed / 2600.0)
        else:
            target_angle = resting_angle + idle_wobble
            stretch_target = 0.0

        # Shortest-arc angular difference so rotation never flips the long way
        diff = ((target_angle - self.angle_deg + 180.0) % 360.0) - 180.0

        # Underdamped spring constants (zeta ~ 0.48 -> lively cartoon overshoot & bounce)
        k_ang, c_ang = 185.0, 13.0
        ang_accel = k_ang * diff - c_ang * self.angle_vel
        self.angle_vel += ang_accel * step_dt
        self.angle_deg = ((self.angle_deg + self.angle_vel * step_dt + 180.0) % 360.0) - 180.0

        k_sq, c_sq = 240.0, 13.5
        sq_accel = k_sq * (stretch_target - self.squash) - c_sq * self.squash_vel
        self.squash_vel += sq_accel * step_dt
        self.squash = max(-0.32, min(0.35, self.squash + self.squash_vel * step_dt))

        scale_x = max(0.70, 1.0 + self.squash)
        scale_y = max(0.70, min(1.38, 1.0 / scale_x))
        return self.angle_deg, scale_x, scale_y


class CursorAuraOverlay(QWidget):
    """60 FPS click-through crimson halo & click ripples driving live hardware cursor spring rotation."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("KursorAI Cursor Aura")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._size = 136
        self.resize(self._size, self._size)
        self._enabled = True
        self._phase = 0.0
        self._ripples: list[tuple[int, int, float]] = []
        self._spring = CartoonSpringCursor(initial_angle=-135.0)
        self._last_pos: tuple[int, int] | None = None
        self._last_tick_time = time.monotonic()
        self._bounce_until = 0.0
        self._ai_working = False
        self._angle_deg = -135.0
        self._scale_x = 1.0
        self._scale_y = 1.0
        self._cursor_mgr: CursorSkinManager | None = None

    def set_cursor_manager(self, mgr: CursorSkinManager) -> None:
        self._cursor_mgr = mgr

    def set_enabled_aura(self, enabled: bool) -> None:
        self._enabled = enabled
        if not enabled:
            self.hide()
        else:
            self.show()

    def trigger_bounce(self, duration: float = 0.9, *, angle_kick: float = -180.0) -> None:
        self._bounce_until = max(self._bounce_until, time.monotonic() + duration)
        self._spring.impulse(angle_kick=angle_kick, squash_kick=-0.30)

    def trigger_ripple(self, px: int, py: int) -> None:
        self._ripples.append((px, py, time.monotonic()))
        self.trigger_bounce(duration=1.1, angle_kick=180.0)

    def tick(self, phase: float, *, ai_working: bool = False) -> None:
        self._phase = phase
        self._ai_working = ai_working
        now = time.monotonic()
        dt = now - self._last_tick_time
        self._last_tick_time = now
        self._ripples = [(x, y, t) for (x, y, t) in self._ripples if now - t < 0.55]
        if not self._enabled:
            return

        pos = QCursor.pos()
        cx, cy = pos.x(), pos.y()
        if self._last_pos is None:
            dx, dy = 0.0, 0.0
        else:
            dx, dy = float(cx - self._last_pos[0]), float(cy - self._last_pos[1])
        self._last_pos = (cx, cy)

        if math.hypot(dx, dy) > 10.0 and ai_working:
            self._bounce_until = max(self._bounce_until, now + 0.65)

        is_bouncy = ai_working or now < self._bounce_until
        idle_wobble = (14.0 * math.sin(phase * 1.9)) if ai_working else 0.0
        ang, sx, sy = self._spring.step(
            dx, dy, dt, resting_angle=-135.0, idle_wobble=idle_wobble
        )
        self._angle_deg, self._scale_x, self._scale_y = ang, sx, sy

        # Rotate the single Windows hardware cursor itself (0 double-cursor, 0 jagged pixels!)
        if self._cursor_mgr is not None:
            if is_bouncy or abs(((ang + 135.0 + 180.0) % 360.0) - 180.0) > 8.0:
                self._cursor_mgr.set_rotation_angle(ang)
            else:
                self._cursor_mgr.set_rotation_angle(-135.0)

        half = self._size // 2
        target_x, target_y = cx - half, cy - half
        if self.x() != target_x or self.y() != target_y:
            self.move(target_x, target_y)
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        if not self._enabled:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        half = self._size / 2.0
        pulse = 0.5 + 0.5 * math.sin(self._phase * 1.4)

        painter.save()
        painter.translate(half, half)
        painter.rotate(self._angle_deg)
        painter.scale(self._scale_x, self._scale_y)
        grad = QRadialGradient(QPointF(0.0, 0.0), 30.0 + 5.0 * pulse)
        grad.setColorAt(0.0, QColor(252, 165, 165, int(86 + 40 * pulse)))
        grad.setColorAt(0.55, QColor(239, 68, 68, 42))
        grad.setColorAt(1.0, QColor(239, 68, 68, 0))
        painter.setBrush(grad)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(-35.0, -35.0, 70.0, 70.0))
        painter.restore()

        now = time.monotonic()
        for _rx, _ry, started in self._ripples:
            prog = min(1.0, max(0.0, (now - started) / 0.55))
            radius = 12.0 + prog * 42.0
            alpha = int((1.0 - prog) * 220)
            pen = QPen(QColor(248, 113, 113, alpha), 2.6)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(pen)
            painter.drawEllipse(
                QRectF(half - radius, half - radius, radius * 2.0, radius * 2.0)
            )


class KursorPillWindow(QWidget):
    """Draggable KursorAI glowing floating pill + expandable transcript card."""

    def __init__(
        self,
        *,
        on_prompt: Callable[[str], None],
        on_toggle_pause: Callable[[], None],
        on_toggle_cursor: Callable[[], None],
        on_stop: Callable[[], None],
        on_open_settings: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        # Keep exact protected title so Win32 self-shield always identifies this HUD.
        self.setWindowTitle("Gemini 4 Live")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        _, ico_path, _ = ensure_kursor_assets()
        self.setWindowIcon(QIcon(str(ico_path)))

        self._on_prompt = on_prompt
        self._on_toggle_pause = on_toggle_pause
        self._on_toggle_cursor = on_toggle_cursor
        self._on_stop = on_stop
        self._on_open_settings = on_open_settings
        self._phase = 0.0
        self._mode = "listening"
        self._drawer_open = False
        self._drag_offset: QPoint | None = None

        self._build_ui()
        self._position_top_center()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(8)

        # Top glowing pill bar
        self.pill_frame = QFrame()
        self.pill_frame.setFixedWidth(624)
        self.pill_frame.setFixedHeight(64)
        pill_layout = QHBoxLayout(self.pill_frame)
        pill_layout.setContentsMargins(12, 8, 12, 8)
        pill_layout.setSpacing(10)

        self.orb = KursorOrbWidget()
        pill_layout.addWidget(self.orb)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        self.status_label = QLabel("KursorAI  ·  Listening")
        self.status_label.setFont(QFont("Nirmala UI", 9, QFont.Weight.Bold))
        self.status_label.setStyleSheet("color: #FCA5A5; background: transparent;")
        text_col.addWidget(self.status_label)

        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText("Speak or type a command...")
        self.input_box.setFont(QFont("Nirmala UI", 9))
        self.input_box.setStyleSheet(
            "QLineEdit {"
            "  color: #FFF1F2;"
            "  background: rgba(42, 14, 22, 165);"
            "  border: 1px solid rgba(248, 113, 113, 85);"
            "  border-radius: 10px;"
            "  padding: 3px 10px;"
            "}"
            "QLineEdit:focus {"
            "  border: 1px solid rgba(239, 68, 68, 220);"
            "  background: rgba(42, 14, 22, 220);"
            "}"
        )
        self.input_box.returnPressed.connect(self._submit_input)
        text_col.addWidget(self.input_box)
        pill_layout.addLayout(text_col, stretch=1)

        btn_style = (
            "QPushButton {"
            "  color: #FFE4E6;"
            "  background: rgba(42, 14, 22, 185);"
            "  border: 1px solid rgba(248, 113, 113, 70);"
            "  border-radius: 15px;"
            "  font-family: 'Segoe UI';"
            "  font-size: 12px;"
            "  font-weight: bold;"
            "}"
            "QPushButton:hover {"
            "  background: rgba(239, 68, 68, 80);"
            "  border: 1px solid rgba(248, 113, 113, 215);"
            "}"
        )

        self.drawer_btn = QPushButton("▾")
        self.drawer_btn.setToolTip("Show/Hide Live Transcript")
        self.drawer_btn.setFixedSize(30, 30)
        self.drawer_btn.setStyleSheet(btn_style)
        self.drawer_btn.clicked.connect(self._toggle_drawer)
        pill_layout.addWidget(self.drawer_btn)

        self.cursor_btn = QPushButton("✦")
        self.cursor_btn.setToolTip("Toggle Rounded KursorAI Cursor Skin")
        self.cursor_btn.setFixedSize(30, 30)
        self.cursor_btn.setStyleSheet(btn_style)
        self.cursor_btn.clicked.connect(self._on_toggle_cursor)
        pill_layout.addWidget(self.cursor_btn)

        self.pause_btn = QPushButton("⏸")
        self.pause_btn.setToolTip("Pause/Resume Listening")
        self.pause_btn.setFixedSize(30, 30)
        self.pause_btn.setStyleSheet(btn_style)
        self.pause_btn.clicked.connect(self._on_toggle_pause)
        pill_layout.addWidget(self.pause_btn)

        self.settings_btn = QPushButton("⚙")
        self.settings_btn.setToolTip("Settings & Flags")
        self.settings_btn.setFixedSize(30, 30)
        self.settings_btn.setStyleSheet(btn_style)
        self.settings_btn.clicked.connect(
            lambda: self._on_open_settings() if self._on_open_settings is not None else None
        )
        pill_layout.addWidget(self.settings_btn)

        self.stop_btn = QPushButton("■")
        self.stop_btn.setToolTip("Stop & Quit (F9)")
        self.stop_btn.setFixedSize(30, 30)
        self.stop_btn.setStyleSheet(
            "QPushButton {"
            "  color: #FFFFFF;"
            "  background: rgba(220, 38, 38, 195);"
            "  border: 1px solid rgba(248, 113, 113, 160);"
            "  border-radius: 15px;"
            "  font-size: 11px;"
            "  font-weight: bold;"
            "}"
            "QPushButton:hover { background: rgba(239, 68, 68, 240); }"
        )
        self.stop_btn.clicked.connect(self._on_stop)
        pill_layout.addWidget(self.stop_btn)

        outer.addWidget(self.pill_frame)

        # Collapsible translucent transcript & action card
        self.drawer = QTextEdit()
        self.drawer.setReadOnly(True)
        self.drawer.setFixedWidth(624)
        self.drawer.setFixedHeight(210)
        self.drawer.setFont(QFont("Nirmala UI", 9))
        self.drawer.setStyleSheet(
            "QTextEdit {"
            "  color: #FFE4E6;"
            "  background: rgba(20, 7, 12, 232);"
            "  border: 1px solid rgba(239, 68, 68, 105);"
            "  border-radius: 16px;"
            "  padding: 10px 12px;"
            "}"
        )
        self.drawer.hide()
        outer.addWidget(self.drawer)
        self.adjustSize()

    def _position_top_center(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        x = geo.x() + max(0, (geo.width() - self.width()) // 2)
        y = geo.y() + 8
        self.move(x, y)

    def _submit_input(self) -> None:
        text = self.input_box.text().strip()
        if not text:
            return
        self.input_box.clear()
        self._on_prompt(text)

    def _toggle_drawer(self) -> None:
        self._drawer_open = not self._drawer_open
        self.drawer.setVisible(self._drawer_open)
        self.drawer_btn.setText("▴" if self._drawer_open else "▾")
        self.adjustSize()

    def append_log(self, text: str) -> None:
        cursor = self.drawer.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(text)
        self.drawer.setTextCursor(cursor)
        self.drawer.ensureCursorVisible()

    def set_status_text(self, status: str, mode: str) -> None:
        self._mode = mode
        self.orb.set_mode(mode)
        self.status_label.setText(f"KursorAI  ·  {status}")

    def set_paused_visual(self, paused: bool) -> None:
        self.pause_btn.setText("▶" if paused else "⏸")

    def set_cursor_visual(self, active: bool) -> None:
        self.cursor_btn.setStyleSheet(
            "QPushButton {"
            f"  color: {'#FB7185' if active else '#94A3B8'};"
            f"  background: {'rgba(239, 68, 68, 65)' if active else 'rgba(42, 14, 22, 185)'};"
            f"  border: 1px solid {'rgba(248, 113, 113, 215)' if active else 'rgba(148, 163, 184, 55)'};"
            "  border-radius: 15px; font-size: 13px; font-weight: bold;"
            "}"
        )

    def tick(self, phase: float) -> None:
        self._phase = phase
        self.orb.advance(phase)
        self.update()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, _event) -> None:  # type: ignore[override]
        self._drag_offset = None

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        geo = self.pill_frame.geometry()
        rect = QRectF(geo)
        radius = rect.height() / 2.0
        pulse = 0.5 + 0.5 * math.sin(self._phase)

        # Smooth multi-step ambient drop/outer crimson-red glow (anti-aliased, zero jagged pixels)
        for pad, base_alpha in ((10, 16), (6, 30), (3, 50)):
            alpha = int(base_alpha * (0.30 if self._mode == "paused" else (0.85 + 0.30 * pulse)))
            glow_rect = rect.adjusted(-pad, -pad, pad, pad)
            painter.setBrush(QColor(239, 68, 68, min(255, alpha)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(glow_rect, radius + pad, radius + pad)

        # Frosted dark-ruby glass pill body with glossy specular top highlight
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        body_grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        body_grad.setColorAt(0.0, QColor(34, 12, 20, 245))
        body_grad.setColorAt(0.45, QColor(22, 8, 14, 246))
        body_grad.setColorAt(1.0, QColor(12, 4, 8, 248))
        painter.fillPath(path, body_grad)

        # Glossy top highlight sheen inside pill
        painter.save()
        painter.setClipPath(path)
        gloss = QLinearGradient(rect.topLeft(), QPointF(rect.left(), rect.top() + rect.height() * 0.45))
        gloss.setColorAt(0.0, QColor(255, 228, 232, 34))
        gloss.setColorAt(1.0, QColor(255, 228, 232, 0))
        painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), rect.height() * 0.45), gloss)
        painter.restore()

        # Crisp luminous crimson-rose gradient pill border
        border_grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if self._mode == "paused":
            border_grad.setColorAt(0.0, QColor(148, 163, 184, 130))
            border_grad.setColorAt(1.0, QColor(100, 116, 139, 95))
        else:
            border_grad.setColorAt(0.0, QColor(254, 165, 175, int(210 + 45 * pulse)))
            border_grad.setColorAt(0.5, QColor(239, 68, 68, int(195 + 50 * pulse)))
            border_grad.setColorAt(1.0, QColor(220, 38, 38, int(210 + 45 * pulse)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(border_grad, 1.6))
        painter.drawRoundedRect(rect.adjusted(0.8, 0.8, -0.8, -0.8), radius, radius)


def _ensure_qt_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "KursorAI.Desktop.Assistant"
            )
        except Exception:
            pass
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
        app = QApplication([])
    return app


def prompt_api_key_dialog() -> str:
    """Show a sleek dark-glass KursorAI setup dialog to capture GEMINI_API_KEY."""
    _ensure_qt_app()
    _, ico_path, _ = ensure_kursor_assets()
    dlg = QDialog()
    dlg.setWindowTitle("KursorAI — Setup")
    dlg.setWindowIcon(QIcon(str(ico_path)))
    dlg.setFixedWidth(440)
    dlg.setStyleSheet(
        "QDialog { background: #12060B; color: #FFF1F2; }"
        "QLabel { color: #FECDD3; font-family: 'Nirmala UI'; }"
        "QLineEdit { background: #260D15; color: #FFF1F2; border: 1px solid #EF4444; "
        "  border-radius: 8px; padding: 8px 10px; font-size: 13px; }"
        "QPushButton { background: #DC2626; color: white; border: none; border-radius: 8px; "
        "  padding: 8px 16px; font-weight: bold; }"
        "QPushButton:hover { background: #FB7185; color: #1F070D; }"
    )
    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(12)

    title = QLabel("Welcome to KursorAI")
    title.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
    title.setStyleSheet("color: #FCA5A5;")
    layout.addWidget(title)

    subtitle = QLabel("Paste your Google AI Studio GEMINI_API_KEY to start:")
    layout.addWidget(subtitle)

    entry = QLineEdit()
    entry.setEchoMode(QLineEdit.EchoMode.Password)
    entry.setPlaceholderText("AIza...")
    layout.addWidget(entry)

    btn_row = QHBoxLayout()
    btn_row.addStretch(1)
    ok_btn = QPushButton("Save & Launch")
    ok_btn.clicked.connect(dlg.accept)
    btn_row.addWidget(ok_btn)
    layout.addLayout(btn_row)

    if dlg.exec() == QDialog.DialogCode.Accepted:
        return entry.text().strip()
    return ""


class TargetFlashOverlay(QWidget):
    """Crisp click-through crimson targeting reticle flashed briefly before every Win32 click."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("KursorAI Target Reticle")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.resize(92, 92)
        self._start = 0.0
        self._duration = 0.34
        self._active = False

    def flash_at(self, px: int, py: int) -> None:
        self._start = time.monotonic()
        self._active = True
        self.move(int(px) - self.width() // 2, int(py) - self.height() // 2)
        self.show()
        self.update()

    def tick(self) -> None:
        if not self._active:
            return
        if time.monotonic() - self._start >= self._duration:
            self._active = False
            self.hide()
            return
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        if not self._active:
            return
        p = max(0.0, min(1.0, (time.monotonic() - self._start) / self._duration))
        alpha = int((1.0 - p) * 240)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        r = 14.0 + p * 24.0
        painter.setPen(QPen(QColor(251, 113, 133, alpha), 2.5))
        painter.setBrush(QColor(225, 29, 72, int(alpha * 0.16)))
        painter.drawEllipse(QPointF(cx, cy), r, r)
        painter.setPen(QPen(QColor(255, 241, 242, alpha), 1.6))
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            painter.drawLine(
                QPointF(cx + dx * (r - 6), cy + dy * (r - 6)),
                QPointF(cx + dx * (r + 5), cy + dy * (r + 5)),
            )


class CaptionOverlay(QWidget):
    """Frameless click-through live subtitle pill for Reels, Shorts & desktop demos."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("KursorAI Live Captions")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._enabled = False
        self._hide_at = 0.0
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        self.label = QLabel("")
        self.label.setWordWrap(True)
        self.label.setMaximumWidth(760)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setFont(QFont("Nirmala UI", 12, QFont.Weight.Bold))
        self.label.setStyleSheet(
            "QLabel { color: #FFF1F2; background: rgba(16, 6, 10, 224); "
            "  border: 1px solid rgba(251, 113, 133, 165); border-radius: 16px; padding: 10px 20px; }"
        )
        layout.addWidget(self.label)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        if not self._enabled:
            self.hide()

    def show_caption(self, text: str, *, role: str = "ai") -> None:
        if not self._enabled:
            return
        clean = " ".join(text.split())
        if not clean:
            return
        color = "#FDA4AF" if role == "user" else "#FFF1F2"
        self.label.setStyleSheet(
            f"QLabel {{ color: {color}; background: rgba(16, 6, 10, 228); "
            "  border: 1px solid rgba(251, 113, 133, 175); border-radius: 16px; padding: 10px 20px; }"
        )
        self.label.setText(clean[-180:])
        self.adjustSize()
        screen = QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = geo.x() + max(0, (geo.width() - self.width()) // 2)
            y = geo.y() + geo.height() - self.height() - 26
            self.move(x, y)
        self._hide_at = time.monotonic() + 4.5
        self.show()

    def tick(self) -> None:
        if self.isVisible() and time.monotonic() >= self._hide_at:
            self.hide()


class SixEyesRevealOverlay(QWidget):
    """Click-through centered Gojo Six Eyes / Azure Core reveal overlay (blindfold-lift animation)."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("KursorAI Optical Core")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.resize(260, 220)
        self._state = OpticalCoreState(theme="six_eyes")
        self._phase = 0.0
        self._auto_hide_at = 0.0
        self._label = ""

    def play_awaken(
        self,
        *,
        theme: str = "six_eyes",
        reason: str = "user_command",
        motion_intensity: int = 2,
        reduced_motion: bool = False,
        hold_seconds: float = 1.9,
    ) -> None:
        self._state.theme = theme if theme in {"six_eyes", "azure_core"} else "six_eyes"
        self._state.motion_intensity = max(1, min(4, int(motion_intensity)))
        self._state.reduced_motion = bool(reduced_motion)
        self._state.reveal_progress = 0.0 if not reduced_motion else 1.0
        self._state.awaken_blend = 0.0 if not reduced_motion else 1.0
        self._state.trigger_awaken(reason=reason)
        self._label = (
            "SIX EYES · AWAKENED"
            if self._state.theme == "six_eyes"
            else "AZURE CORE · DEEP MODE"
        )
        if reason == "deep_reasoning":
            self._label += "  (Hydrogen)"
        screen = QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            self.move(
                geo.x() + (geo.width() - self.width()) // 2,
                geo.y() + int(geo.height() * 0.22),
            )
        self._auto_hide_at = time.monotonic() + (0.8 if reduced_motion else hold_seconds)
        self.show()
        self.update()

    def dismiss(self) -> None:
        self._state.trigger_standard()
        self._auto_hide_at = 0.0
        self.hide()

    def tick(self, phase: float) -> None:
        if not self.isVisible():
            return
        self._phase = phase
        self._state.step()
        if self._auto_hide_at > 0.0 and time.monotonic() >= self._auto_hide_at:
            self.hide()
            self._auto_hide_at = 0.0
            return
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() / 2.0, self.height() / 2.0 - 10.0
        paint_optical_core(
            painter,
            cx,
            cy,
            64.0,
            theme=self._state.theme,
            awaken_blend=self._state.awaken_blend,
            reveal_progress=self._state.reveal_progress,
            phase=self._phase,
            show_blindfold=True,
        )
        if self._label:
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            painter.setPen(QColor(224, 242, 254, int(230 * max(0.35, self._state.reveal_progress))))
            painter.drawText(
                QRectF(0, self.height() - 32, self.width(), 24),
                Qt.AlignmentFlag.AlignCenter,
                self._label,
            )


def show_confirmation_dialog(summary: str, parent: QWidget | None = None) -> bool:
    """Modal dark-glass approval dialog for destructive/sensitive actions in windowless mode."""
    dlg = QDialog(parent)
    dlg.setWindowTitle("KursorAI — Action Approval")
    dlg.setFixedWidth(440)
    dlg.setStyleSheet(
        "QDialog { background: #100509; color: #FFF1F2; }"
        "QLabel { color: #FECDD3; font-family: 'Segoe UI'; }"
        "QPushButton { background: #2A0E17; color: #FFE4E6; border: 1px solid #FB7185; "
        "  border-radius: 8px; padding: 7px 16px; font-weight: bold; }"
        "QPushButton#allowBtn { background: #E11D48; color: #FFFFFF; }"
    )
    lay = QVBoxLayout(dlg)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(12)
    head = QLabel("Allow this action?")
    head.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
    head.setStyleSheet("color: #FDA4AF;")
    lay.addWidget(head)
    body = QLabel(summary)
    body.setWordWrap(True)
    lay.addWidget(body)
    row = QHBoxLayout()
    row.addStretch(1)
    deny_btn = QPushButton("Deny")
    deny_btn.clicked.connect(dlg.reject)
    allow_btn = QPushButton("Allow Once")
    allow_btn.setObjectName("allowBtn")
    allow_btn.clicked.connect(dlg.accept)
    row.addWidget(deny_btn)
    row.addWidget(allow_btn)
    lay.addLayout(row)
    return dlg.exec() == QDialog.DialogCode.Accepted


class KursorSettingsDialog(QDialog):
    """Crimson dark-glass settings panel covering all README CLI flags and .env options."""

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._initial_config = config
        self.wants_restart = False
        _, ico_path, _ = ensure_kursor_assets()
        self.setWindowTitle("KursorAI — Settings & Flags")
        self.setWindowIcon(QIcon(str(ico_path)))
        self.setMinimumWidth(520)
        self.setMaximumHeight(720)
        self.setStyleSheet(
            "QDialog { background: #100509; color: #FFF1F2; }"
            "QLabel { color: #FECDD3; font-family: 'Segoe UI'; font-size: 12px; }"
            "QGroupBox { color: #FDA4AF; font-family: 'Segoe UI'; font-size: 12px; font-weight: bold; "
            "  border: 1px solid rgba(244, 63, 94, 85); border-radius: 10px; margin-top: 10px; padding: 12px 10px 10px 10px; }"
            "QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; }"
            "QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background: #230B13; color: #FFF1F2; "
            "  border: 1px solid rgba(244, 63, 94, 120); border-radius: 7px; padding: 5px 8px; font-size: 12px; }"
            "QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border: 1px solid #FB7185; }"
            "QComboBox QAbstractItemView { background: #1D0910; color: #FFF1F2; selection-background-color: #BE123C; }"
            "QCheckBox { color: #FFE4E6; font-family: 'Segoe UI'; font-size: 12px; spacing: 8px; }"
            "QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px; "
            "  border: 1px solid rgba(251, 113, 133, 150); background: #230B13; }"
            "QCheckBox::indicator:checked { background: #E11D48; border-color: #FDA4AF; }"
            "QScrollArea { border: none; background: transparent; }"
            "QPushButton { background: #2A0E17; color: #FFE4E6; border: 1px solid rgba(251, 113, 133, 110); "
            "  border-radius: 8px; padding: 7px 14px; font-weight: bold; font-size: 12px; }"
            "QPushButton:hover { background: #4C1223; border-color: #FB7185; }"
            "QPushButton#primaryBtn { background: #E11D48; color: #FFFFFF; border: 1px solid #FDA4AF; }"
            "QPushButton#primaryBtn:hover { background: #FB7185; color: #1F070D; }"
        )
        self._build_ui()
        self.load_config(config)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        header = QLabel("KursorAI Settings & Launch Flags")
        header.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        header.setStyleSheet("color: #FDA4AF;")
        root.addWidget(header)

        subtitle = QLabel("Customize every CLI flag and .env setting directly from the GUI. Changes save locally to .env.")
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet("color: #E2A8B3; font-size: 11px;")
        root.addWidget(subtitle)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        body = QVBoxLayout(container)
        body.setContentsMargins(0, 4, 4, 4)
        body.setSpacing(10)

        # --- Group 1: API & Models ---
        grp_api = QGroupBox("API Key & Models")
        form_api = QFormLayout(grp_api)
        form_api.setSpacing(8)

        key_row = QHBoxLayout()
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("AIza...")
        self.show_key_btn = QPushButton("Show")
        self.show_key_btn.setFixedWidth(64)
        self.show_key_btn.clicked.connect(self._toggle_key_visibility)
        key_row.addWidget(self.api_key_edit, stretch=1)
        key_row.addWidget(self.show_key_btn)
        form_api.addRow("GEMINI_API_KEY:", key_row)

        self.live_model_edit = QLineEdit()
        form_api.addRow("Live Model:", self.live_model_edit)

        self.vision_model_edit = QLineEdit()
        form_api.addRow("Vision / Heavy Model:", self.vision_model_edit)

        self.fast_model_edit = QLineEdit()
        form_api.addRow("Fast Brain Model:", self.fast_model_edit)

        self.stt_model_edit = QLineEdit()
        form_api.addRow("Transcribe STT Model:", self.stt_model_edit)

        self.voice_combo = QComboBox()
        self.voice_combo.setEditable(True)
        self.voice_combo.addItems(["Puck", "Charon", "Kore", "Fenrir", "Aoede", "Leda", "Orus", "Zephyr"])
        form_api.addRow("Voice Name:", self.voice_combo)
        body.addWidget(grp_api)

        # --- Group 2: Vision & Performance ---
        grp_perf = QGroupBox("Vision & Performance")
        form_perf = QFormLayout(grp_perf)
        form_perf.setSpacing(8)

        self.thinking_combo = QComboBox()
        self.thinking_combo.addItems(["MINIMAL", "LOW", "MEDIUM", "HIGH"])
        form_perf.addRow("Thinking Level (--thinking):", self.thinking_combo)

        think_hint = QLabel("Keep MINIMAL for reliable instant tool calling (LOW/MEDIUM/HIGH may stall actions).")
        think_hint.setWordWrap(True)
        think_hint.setStyleSheet("color: #FDA4AF; font-size: 11px;")
        form_perf.addRow("", think_hint)

        self.fps_spin = QDoubleSpinBox()
        self.fps_spin.setRange(1.0, 30.0)
        self.fps_spin.setSingleStep(0.5)
        self.fps_spin.setDecimals(1)
        self.fps_spin.setSuffix(" FPS")
        form_perf.addRow("Screen FPS (--fps):", self.fps_spin)

        self.max_dim_spin = QSpinBox()
        self.max_dim_spin.setRange(512, 1920)
        self.max_dim_spin.setSingleStep(64)
        self.max_dim_spin.setSuffix(" px")
        form_perf.addRow("Capture Max Dim:", self.max_dim_spin)

        self.jpeg_spin = QSpinBox()
        self.jpeg_spin.setRange(30, 95)
        self.jpeg_spin.setSingleStep(1)
        form_perf.addRow("JPEG Quality:", self.jpeg_spin)
        body.addWidget(grp_perf)

        # --- Group 3: Flags & Safety ---
        grp_flags = QGroupBox("Launch Flags & Safety")
        lay_flags = QVBoxLayout(grp_flags)
        lay_flags.setSpacing(7)

        self.chk_screen = QCheckBox("Enable live screen streaming  (uncheck = --no-screen)")
        self.chk_proactive = QCheckBox("Proactive video reactions  (--proactive-video)")
        self.chk_stt = QCheckBox("Use front-end STT gemini-3.5-transcribe-live  (--stt / off = --direct-audio)")
        self.chk_text_only = QCheckBox("Text-only mode, disable mic & speakers  (--text-only)")
        self.chk_cursor_skin = QCheckBox("Enable rotating crimson cursor skin  (uncheck = --no-cursor-skin)")
        self.chk_hud = QCheckBox("Show floating HUD window on launch  (uncheck = --no-gui)")
        self.chk_confirm = QCheckBox("Confirm destructive shell commands  (CONFIRM_DESTRUCTIVE)")
        self.chk_caption = QCheckBox("Live floating subtitle captions  (--caption / great for Reels & demos)")

        for chk in (
            self.chk_screen,
            self.chk_proactive,
            self.chk_stt,
            self.chk_text_only,
            self.chk_cursor_skin,
            self.chk_hud,
            self.chk_confirm,
            self.chk_caption,
        ):
            lay_flags.addWidget(chk)
        body.addWidget(grp_flags)

        # --- Group 4: Voice Gating, Language & Updates ---
        grp_voice = QGroupBox("Voice Mode, Language & Updates")
        form_voice = QFormLayout(grp_voice)
        form_voice.setSpacing(8)

        self.listen_mode_combo = QComboBox()
        self.listen_mode_combo.addItems(["always", "push_to_talk", "wake_word"])
        form_voice.addRow("Listen Mode (--listen-mode):", self.listen_mode_combo)

        self.ptt_edit = QLineEdit()
        self.ptt_edit.setPlaceholderText("f8")
        form_voice.addRow("Push-to-Talk Key:", self.ptt_edit)

        self.wake_word_edit = QLineEdit()
        self.wake_word_edit.setPlaceholderText("hey kursor")
        form_voice.addRow("Wake Word:", self.wake_word_edit)

        self.lang_combo = QComboBox()
        self.lang_combo.addItems(["hinglish", "hindi", "english"])
        form_voice.addRow("Language Preset (--lang):", self.lang_combo)

        tools_row = QHBoxLayout()
        self.update_btn = QPushButton("Check for Updates")
        self.update_btn.clicked.connect(self._on_check_updates)
        self.update_status = QLabel("")
        self.update_status.setStyleSheet("color: #FDA4AF; font-size: 11px;")
        self.update_status.setOpenExternalLinks(True)
        tools_row.addWidget(self.update_btn)
        tools_row.addWidget(self.update_status, stretch=1)
        form_voice.addRow("Version:", tools_row)

        self.clear_mem_btn = QPushButton("Clear Local Memory")
        self.clear_mem_btn.clicked.connect(self._on_clear_memory)
        form_voice.addRow("SQLite Memory:", self.clear_mem_btn)
        body.addWidget(grp_voice)

        # --- Group 5: Optical Core, Presence & Tactile Audio (v1.3.0) ---
        grp_opt = QGroupBox("Optical Core, Presence & Sound FX")
        form_opt = QFormLayout(grp_opt)
        form_opt.setSpacing(8)

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["crimson_cloud", "six_eyes", "azure_core"])
        form_opt.addRow("Optical Theme:", self.theme_combo)

        self.motion_spin = QSpinBox()
        self.motion_spin.setRange(1, 4)
        form_opt.addRow("Motion Intensity (1-4):", self.motion_spin)

        self.chk_reduced_motion = QCheckBox("Reduced motion (skip reveal animations)")
        form_opt.addRow("", self.chk_reduced_motion)

        self.chk_quiet_startup = QCheckBox("Quiet startup (jump straight to Ambient)")
        form_opt.addRow("", self.chk_quiet_startup)

        self.presence_combo = QComboBox()
        self.presence_combo.addItems(list(PRESENCE_MODES))
        form_opt.addRow("Presence Mode:", self.presence_combo)

        self.excluded_edit = QLineEdit()
        self.excluded_edit.setPlaceholderText("1password,bitwarden,keepass,lastpass")
        form_opt.addRow("Excluded Apps (CSV):", self.excluded_edit)

        self.chk_sfx = QCheckBox("Enable procedural tactile sound FX (muted in Quiet/Recording)")
        form_opt.addRow("", self.chk_sfx)

        self.sfx_vol_spin = QDoubleSpinBox()
        self.sfx_vol_spin.setRange(0.0, 1.0)
        self.sfx_vol_spin.setSingleStep(0.05)
        self.sfx_vol_spin.setDecimals(2)
        form_opt.addRow("SFX Volume (0-1):", self.sfx_vol_spin)

        self.master_vol_spin = QDoubleSpinBox()
        self.master_vol_spin.setRange(0.0, 1.0)
        self.master_vol_spin.setSingleStep(0.05)
        self.master_vol_spin.setDecimals(2)
        form_opt.addRow("Master Volume (0-1):", self.master_vol_spin)
        body.addWidget(grp_opt)

        scroll.setWidget(container)
        root.addWidget(scroll, stretch=1)

        note = QLabel("Tip: Cursor skin toggles immediately on Save. Model, FPS, audio & flag changes apply on Restart.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #FDA4AF; font-size: 11px;")
        root.addWidget(note)

        btn_row = QHBoxLayout()
        reset_btn = QPushButton("Reset Defaults")
        reset_btn.clicked.connect(self.reset_defaults)
        btn_row.addWidget(reset_btn)
        btn_row.addStretch(1)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self._accept_save_only)
        btn_row.addWidget(save_btn)

        restart_btn = QPushButton("Save & Restart")
        restart_btn.setObjectName("primaryBtn")
        restart_btn.clicked.connect(self._accept_save_restart)
        btn_row.addWidget(restart_btn)
        root.addLayout(btn_row)

    def _toggle_key_visibility(self) -> None:
        hidden = self.api_key_edit.echoMode() == QLineEdit.EchoMode.Password
        self.api_key_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password
        )
        self.show_key_btn.setText("Hide" if hidden else "Show")

    def _accept_save_only(self) -> None:
        self.wants_restart = False
        self.accept()

    def _accept_save_restart(self) -> None:
        self.wants_restart = True
        self.accept()

    def load_config(self, cfg: AppConfig) -> None:
        self.api_key_edit.setText(cfg.api_key)
        self.live_model_edit.setText(cfg.live_model)
        self.vision_model_edit.setText(cfg.vision_model)
        self.fast_model_edit.setText(cfg.fast_brain_model)
        self.stt_model_edit.setText(cfg.transcribe_model)
        self.voice_combo.setCurrentText(cfg.voice_name)
        idx = self.thinking_combo.findText(cfg.thinking_level.upper())
        self.thinking_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.fps_spin.setValue(float(cfg.screen_fps))
        self.max_dim_spin.setValue(int(cfg.screen_max_dim))
        self.jpeg_spin.setValue(int(cfg.jpeg_quality))
        self.chk_screen.setChecked(cfg.enable_screen)
        self.chk_proactive.setChecked(cfg.proactive_video)
        self.chk_stt.setChecked(cfg.use_transcribe_live)
        self.chk_text_only.setChecked(cfg.text_only)
        self.chk_cursor_skin.setChecked(cfg.enable_cursor_skin)
        self.chk_hud.setChecked(cfg.enable_hud)
        self.chk_confirm.setChecked(cfg.confirm_destructive)
        self.chk_caption.setChecked(cfg.caption_mode)
        m_idx = self.listen_mode_combo.findText((cfg.listen_mode or "always").lower())
        self.listen_mode_combo.setCurrentIndex(m_idx if m_idx >= 0 else 0)
        self.ptt_edit.setText(cfg.ptt_hotkey)
        self.wake_word_edit.setText(cfg.wake_word)
        l_idx = self.lang_combo.findText((cfg.language_preset or "hinglish").lower())
        self.lang_combo.setCurrentIndex(l_idx if l_idx >= 0 else 0)
        t_idx = self.theme_combo.findText((cfg.optical_theme or "crimson_cloud").lower())
        self.theme_combo.setCurrentIndex(t_idx if t_idx >= 0 else 0)
        self.motion_spin.setValue(int(cfg.motion_intensity))
        self.chk_reduced_motion.setChecked(bool(cfg.reduced_motion))
        self.chk_quiet_startup.setChecked(bool(cfg.quiet_startup))
        p_idx = self.presence_combo.findText((cfg.presence_mode or "active").lower())
        self.presence_combo.setCurrentIndex(p_idx if p_idx >= 0 else 0)
        self.excluded_edit.setText(",".join(cfg.excluded_apps))
        self.chk_sfx.setChecked(bool(cfg.sfx_enabled))
        self.sfx_vol_spin.setValue(float(cfg.sfx_volume))
        self.master_vol_spin.setValue(float(cfg.master_volume))

    def _on_check_updates(self) -> None:
        from updater import check_for_updates

        info = check_for_updates()
        if not info.ok:
            self.update_status.setText(info.error[:72])
        elif info.update_available:
            self.update_status.setText(
                f"<a style='color:#FDA4AF' href='{info.release_url}'>Update v{info.latest_version} available!</a>"
            )
        else:
            self.update_status.setText(f"Up to date (v{info.current_version})")

    def _on_clear_memory(self) -> None:
        from memory_macros import MemoryMacroStore

        removed = MemoryMacroStore().clear_memories()
        self.update_status.setText(f"Cleared {removed} local memory item(s).")

    def reset_defaults(self) -> None:
        """Restore recommended default values while preserving the current API key."""
        self.load_config(AppConfig(api_key=self.api_key_edit.text().strip()))

    def to_env_dict(self) -> dict[str, str]:
        """Collect all GUI fields as .env key/value strings."""
        return {
            "GEMINI_API_KEY": self.api_key_edit.text().strip(),
            "GEMINI_LIVE_MODEL": self.live_model_edit.text().strip() or "gemini-4-live",
            "GEMINI_VISION_MODEL": self.vision_model_edit.text().strip() or "gemini-4-hydrogen",
            "GEMINI_FAST_BRAIN_MODEL": self.fast_model_edit.text().strip() or "gemini-3.8-flash",
            "GEMINI_TRANSCRIBE_MODEL": self.stt_model_edit.text().strip() or "gemini-3.5-transcribe-live",
            "GEMINI_VOICE_NAME": self.voice_combo.currentText().strip() or "Puck",
            "GEMINI_THINKING_LEVEL": self.thinking_combo.currentText().strip().upper() or "MINIMAL",
            "SCREEN_FPS": f"{self.fps_spin.value():g}",
            "SCREEN_MAX_DIM": str(self.max_dim_spin.value()),
            "JPEG_QUALITY": str(self.jpeg_spin.value()),
            "ENABLE_SCREEN": "true" if self.chk_screen.isChecked() else "false",
            "PROACTIVE_VIDEO": "true" if self.chk_proactive.isChecked() else "false",
            "USE_TRANSCRIBE_LIVE": "true" if self.chk_stt.isChecked() else "false",
            "TEXT_ONLY": "true" if self.chk_text_only.isChecked() else "false",
            "ENABLE_CURSOR_SKIN": "true" if self.chk_cursor_skin.isChecked() else "false",
            "ENABLE_HUD": "true" if self.chk_hud.isChecked() else "false",
            "CONFIRM_DESTRUCTIVE": "true" if self.chk_confirm.isChecked() else "false",
            "LISTEN_MODE": self.listen_mode_combo.currentText().strip().lower() or "always",
            "PTT_HOTKEY": self.ptt_edit.text().strip().lower() or "f8",
            "WAKE_WORD": self.wake_word_edit.text().strip().lower() or "hey kursor",
            "LANGUAGE_PRESET": self.lang_combo.currentText().strip().lower() or "hinglish",
            "CAPTION_MODE": "true" if self.chk_caption.isChecked() else "false",
            "OPTICAL_THEME": self.theme_combo.currentText().strip().lower() or "crimson_cloud",
            "MOTION_INTENSITY": str(self.motion_spin.value()),
            "REDUCED_MOTION": "true" if self.chk_reduced_motion.isChecked() else "false",
            "QUIET_STARTUP": "true" if self.chk_quiet_startup.isChecked() else "false",
            "PRESENCE_MODE": self.presence_combo.currentText().strip().lower() or "active",
            "EXCLUDED_APPS": ",".join(
                p.strip().lower() for p in self.excluded_edit.text().split(",") if p.strip()
            ),
            "SFX_ENABLED": "true" if self.chk_sfx.isChecked() else "false",
            "SFX_VOLUME": f"{self.sfx_vol_spin.value():.2f}",
            "MASTER_VOLUME": f"{self.master_vol_spin.value():.2f}",
        }


def compute_spiral_cursor_pos(
    start: tuple[float, float],
    end: tuple[float, float],
    progress: float,
    *,
    max_radius: float = 195.0,
    turns: float = 2.0,
) -> tuple[float, float]:
    """Compute a 60 FPS spiral trajectory from `start` (center icon) to `end` (real cursor)."""
    t = max(0.0, min(1.0, float(progress)))
    if t <= 0.0:
        return (float(start[0]), float(start[1]))
    if t >= 1.0:
        return (float(end[0]), float(end[1]))

    # Quintic smootherstep for buttery acceleration and zero-jerk touchdown
    u = t * t * t * (t * (t * 6.0 - 15.0) + 10.0)
    bx = start[0] + (end[0] - start[0]) * u
    by = start[1] + (end[1] - start[1]) * u

    spiral_r = max_radius * math.sin(math.pi * t) * (1.0 - 0.30 * t)
    theta = (2.0 * math.pi * turns * t) - (math.pi / 2.0)
    return (
        bx + spiral_r * math.cos(theta),
        by + spiral_r * math.sin(theta),
    )


def _ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)


class _StartupCloudOverlay(QWidget):
    """60 FPS fullscreen transparent overlay displaying the big centered red KursorAI icon & spiral trail."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("KursorAI Intro Cloud")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        screen = QApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())
        self._scale = 0.2
        self._opacity = 0.0
        self._inner_ptr_alpha = 1.0
        self._trail_global: list[tuple[float, float]] = []

    def center_global(self) -> tuple[float, float]:
        geo = self.geometry()
        return (geo.x() + geo.width() / 2.0, geo.y() + geo.height() / 2.0)

    def set_frame_state(
        self,
        *,
        scale: float,
        opacity: float,
        inner_ptr_alpha: float,
        trail_global: list[tuple[float, float]],
    ) -> None:
        self._scale = scale
        self._opacity = opacity
        self._inner_ptr_alpha = inner_ptr_alpha
        self._trail_global = trail_global
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        if self._opacity <= 0.01:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setOpacity(self._opacity)

        geo = self.geometry()
        cx, cy = self.width() / 2.0, self.height() / 2.0

        # Glowing crimson spiral light ribbon behind the flying cursor
        n_pts = len(self._trail_global)
        if n_pts >= 2:
            for i in range(1, n_pts):
                frac = i / max(1, n_pts - 1)
                x0, y0 = self._trail_global[i - 1][0] - geo.x(), self._trail_global[i - 1][1] - geo.y()
                x1, y1 = self._trail_global[i][0] - geo.x(), self._trail_global[i][1] - geo.y()
                pen_outer = QPen(QColor(239, 68, 68, int(130 * frac)), 9.0 * frac + 1.5)
                pen_outer.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen_outer)
                painter.drawLine(QPointF(x0, y0), QPointF(x1, y1))

                pen_core = QPen(QColor(255, 228, 232, int(210 * frac)), 3.2 * frac + 0.8)
                pen_core.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen_core)
                painter.drawLine(QPointF(x0, y0), QPointF(x1, y1))

        # Big centered shiny crimson KursorAI cloud
        base_r = max(92.0, min(self.width(), self.height()) * 0.145)
        r = base_r * self._scale

        aura = QRadialGradient(QPointF(cx, cy), r * 1.48)
        aura.setColorAt(0.0, QColor(239, 68, 68, 170))
        aura.setColorAt(0.55, QColor(220, 38, 38, 68))
        aura.setColorAt(1.0, QColor(239, 68, 68, 0))
        painter.setBrush(aura)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx, cy), r * 1.48, r * 1.48)

        cloud = KursorOrbWidget._cloud_path(cx, cy, r)
        cloud_fill = QRadialGradient(QPointF(cx - r * 0.15, cy - r * 0.18), r * 1.15)
        cloud_fill.setColorAt(0.0, QColor(254, 185, 192))
        cloud_fill.setColorAt(0.50, QColor(239, 68, 68))
        cloud_fill.setColorAt(1.0, QColor(180, 22, 38))
        painter.setBrush(cloud_fill)
        painter.setPen(QPen(QColor(255, 244, 245, 250), 4.5))
        painter.drawPath(cloud)

        # Glossy dome highlight clipped inside cloud
        painter.save()
        painter.setClipPath(cloud)
        sheen = QLinearGradient(QPointF(cx, cy - r), QPointF(cx, cy))
        sheen.setColorAt(0.0, QColor(255, 255, 255, 130))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setBrush(sheen)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(cx - r * 0.72, cy - r * 0.90, r * 1.44, r * 0.88))
        painter.restore()

        # Inner dark ruby pointer right before it detaches out of the cloud
        if self._inner_ptr_alpha > 0.01:
            painter.save()
            painter.setOpacity(self._opacity * self._inner_ptr_alpha)
            ptr = KursorOrbWidget._rounded_pointer_path(cx, cy, r * 0.96)
            painter.setBrush(QColor(38, 4, 12))
            painter.setPen(QPen(QColor(255, 224, 228, 195), 2.5))
            painter.drawPath(ptr)
            painter.restore()


class _StartupFlyingCursorOverlay(QWidget):
    """60 FPS cross-monitor UHD sprite pointer with exact travel-direction rotation & cartoon spring."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("KursorAI Intro Cursor")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._box = 152
        self.resize(self._box, self._box)
        self._scale = 1.0
        self._scale_x = 1.0
        self._scale_y = 1.0
        self._angle_deg = 0.0
        self._opacity = 0.0
        self._spring = CartoonSpringCursor(initial_angle=0.0)
        self._prev_xy: tuple[float, float] | None = None
        self._prev_t = time.monotonic()
        ensure_kursor_assets()
        raw_sprite = QPixmap(str(ASSETS_DIR / "kursor_pointer_hd.png"))
        self._sprite = (
            raw_sprite.scaled(
                384,
                384,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            if raw_sprite.width() > 384
            else raw_sprite
        )

    def launch_kick(self) -> None:
        self._spring.impulse(angle_kick=260.0, squash_kick=0.34)
        self._prev_t = time.monotonic()

    def update_motion(self, gx: float, gy: float, *, scale: float, opacity: float) -> None:
        now = time.monotonic()
        dt = now - self._prev_t
        self._prev_t = now
        if self._prev_xy is None:
            dx, dy = 0.0, 0.0
        else:
            dx, dy = gx - self._prev_xy[0], gy - self._prev_xy[1]
        self._prev_xy = (gx, gy)

        ang, sx, sy = self._spring.step(dx, dy, dt, resting_angle=-135.0)
        half = self._box / 2.0
        self.move(int(round(gx - half)), int(round(gy - half)))
        self._scale = scale
        self._angle_deg = ang
        self._scale_x = sx
        self._scale_y = sy
        self._opacity = opacity
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        if self._opacity <= 0.01:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(self._opacity)
        half = self._box / 2.0

        aura = QRadialGradient(QPointF(half, half), 42.0 * self._scale)
        aura.setColorAt(0.0, QColor(254, 165, 175, 200))
        aura.setColorAt(0.50, QColor(239, 68, 68, 110))
        aura.setColorAt(1.0, QColor(239, 68, 68, 0))
        painter.setBrush(aura)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(half, half), 44.0 * self._scale, 44.0 * self._scale)

        if not self._sprite.isNull():
            painter.save()
            painter.translate(half, half)
            painter.rotate(self._angle_deg)
            painter.scale(self._scale_x, self._scale_y)
            draw_sz = 56.0 * self._scale
            painter.drawPixmap(
                QRectF(-draw_sz / 2.0, -draw_sz / 2.0, draw_sz, draw_sz),
                self._sprite,
                QRectF(self._sprite.rect()),
            )
            painter.restore()


def run_kursor_desktop_app(
    *,
    hud: LiveOverlayHUD,
    run_agent_coro: Callable[[], None],
    enable_cursor_skin: bool = True,
    config: AppConfig | None = None,
    on_restart: Callable[[], None] | None = None,
) -> int:
    """Run the PySide6 KursorAI floating UI, 60 FPS startup spiral, edge glow, cursor skin, and tray."""
    app = _ensure_qt_app()
    app.setQuitOnLastWindowClosed(False)
    _, ico_path, _ = ensure_kursor_assets()
    app.setWindowIcon(QIcon(str(ico_path)))

    cursor_mgr = CursorSkinManager()
    app.aboutToQuit.connect(lambda: cursor_mgr.restore(force=True))

    paused_state = [False]
    cursor_state = [enable_cursor_skin]
    stop_requested = [False]

    edge_glow = ScreenEdgeGlowOverlay()
    cursor_aura = CursorAuraOverlay()
    cursor_aura.set_cursor_manager(cursor_mgr)
    target_flash = TargetFlashOverlay()
    caption_overlay = CaptionOverlay()
    caption_enabled = [bool(config.caption_mode) if config is not None else False]
    caption_overlay.set_enabled(caption_enabled[0])
    six_eyes_overlay = SixEyesRevealOverlay()
    optical_state = OpticalCoreState(
        theme=config.optical_theme if config is not None else "crimson_cloud",
        motion_intensity=config.motion_intensity if config is not None else 2,
        reduced_motion=config.reduced_motion if config is not None else False,
    )
    edge_glow.hide()
    cursor_aura.set_enabled_aura(False)

    def _handle_stop() -> None:
        stop_requested[0] = True
        if hud.on_stop is not None:
            hud.on_stop()
        hud.close()
        cursor_mgr.restore(force=True)
        app.quit()

    def _handle_prompt(text: str) -> None:
        if hud.on_prompt is not None:
            hud.on_prompt(text)

    def _handle_toggle_pause() -> None:
        paused_state[0] = not paused_state[0]
        if hud.on_toggle_pause is not None:
            hud.on_toggle_pause(paused_state[0])
        pill.set_paused_visual(paused_state[0])
        if paused_state[0]:
            cursor_mgr.restore()
            cursor_aura.set_enabled_aura(False)
            pill.set_status_text("Paused", "paused")
        else:
            if cursor_state[0]:
                cursor_mgr.activate(watch_exit=True)
                cursor_aura.set_enabled_aura(True)
            pill.set_status_text("Listening", "listening")

    def _handle_toggle_cursor() -> None:
        if cursor_mgr.is_active:
            cursor_mgr.restore()
            cursor_state[0] = False
        else:
            cursor_state[0] = cursor_mgr.activate(watch_exit=True)
        cursor_aura.set_enabled_aura(cursor_state[0] and not paused_state[0])
        pill.set_cursor_visual(cursor_state[0])

    def _handle_open_settings() -> None:
        base_cfg = config if config is not None else AppConfig.from_env(enable_cursor_skin=cursor_state[0])
        current_cfg = AppConfig.from_env_file(fallback=base_cfg)
        dlg = KursorSettingsDialog(current_cfg, parent=pill)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        updates = dlg.to_env_dict()
        save_env_settings(updates)
        hud.append("\n[Settings] Saved configuration to .env.")
        want_skin = updates["ENABLE_CURSOR_SKIN"] == "true"
        if want_skin != cursor_mgr.is_active:
            if want_skin and not paused_state[0]:
                cursor_state[0] = cursor_mgr.activate(watch_exit=True)
            else:
                cursor_mgr.restore()
                cursor_state[0] = False
            cursor_aura.set_enabled_aura(cursor_state[0] and not paused_state[0])
            pill.set_cursor_visual(cursor_state[0])
        want_caption = updates.get("CAPTION_MODE", "false") == "true"
        caption_enabled[0] = want_caption
        caption_overlay.set_enabled(want_caption)
        optical_state.theme = updates.get("OPTICAL_THEME", "crimson_cloud")
        optical_state.motion_intensity = max(1, min(4, int(updates.get("MOTION_INTENSITY", "2"))))
        optical_state.reduced_motion = updates.get("REDUCED_MOTION", "false") == "true"
        pill.orb.set_optical_state(
            optical_state.theme,
            awaken_blend=optical_state.awaken_blend,
            reveal_progress=1.0,
        )
        if dlg.wants_restart and on_restart is not None:
            stop_requested[0] = True
            if hud.on_stop is not None:
                hud.on_stop()
            hud.close()
            cursor_mgr.restore(force=True)
            on_restart()
            app.quit()

    pill = KursorPillWindow(
        on_prompt=_handle_prompt,
        on_toggle_pause=_handle_toggle_pause,
        on_toggle_cursor=_handle_toggle_cursor,
        on_stop=_handle_stop,
        on_open_settings=_handle_open_settings,
    )
    pill.orb.set_optical_state(optical_state.theme, awaken_blend=0.0, reveal_progress=1.0)
    pill.set_cursor_visual(cursor_state[0])
    pill.setWindowOpacity(0.0)
    pill.show()

    if enable_cursor_skin:
        cursor_mgr.set_hidden_during_intro(True, watch_exit=True)
    intro_cloud = _StartupCloudOverlay()
    intro_cursor = _StartupFlyingCursorOverlay()
    intro_cloud.show()
    intro_cursor.hide()
    intro_start = time.monotonic()
    intro_trail: list[tuple[float, float]] = []
    intro_landed = [False]
    intro_done = [False]

    def _finish_intro(*, activate_skin: bool = True) -> None:
        if intro_done[0]:
            return
        intro_done[0] = True
        intro_cursor.hide()
        intro_cloud.hide()
        intro_cursor.deleteLater()
        intro_cloud.deleteLater()
        if not activate_skin or stop_requested[0] or hud._closed.is_set():
            return
        pill.setWindowOpacity(1.0)
        if not paused_state[0]:
            edge_glow.show()
            if enable_cursor_skin and not cursor_mgr.is_active:
                cursor_state[0] = cursor_mgr.activate(watch_exit=True)
            cursor_aura.set_enabled_aura(cursor_state[0])
            pill.set_cursor_visual(cursor_state[0])

    # System tray menu
    tray = QSystemTrayIcon(QIcon(str(ico_path)), parent=app)
    tray.setToolTip("KursorAI (Gemini 4 Live)")
    menu = QMenu()
    act_toggle_pill = QAction("Show / Hide Floating Bar", menu)
    act_toggle_pill.triggered.connect(lambda: pill.setVisible(not pill.isVisible()))
    def _handle_toggle_captions() -> None:
        caption_enabled[0] = not caption_enabled[0]
        caption_overlay.set_enabled(caption_enabled[0])
        save_env_settings({"CAPTION_MODE": "true" if caption_enabled[0] else "false"})
        hud.append(f"\n[Captions] {'ON' if caption_enabled[0] else 'OFF'}")

    def _handle_awaken_toggle() -> None:
        target = "standard" if optical_state.mode == "awakened" else "awakened"
        if target == "awakened":
            optical_state.trigger_awaken(reason="user_command")
            overlay_theme = optical_state.theme if optical_state.theme in {"six_eyes", "azure_core"} else "six_eyes"
            six_eyes_overlay.play_awaken(
                theme=overlay_theme,
                reason="user_command",
                motion_intensity=optical_state.motion_intensity,
                reduced_motion=optical_state.reduced_motion,
            )
            pill.orb.set_optical_state(overlay_theme, awaken_blend=1.0, reveal_progress=1.0)
        else:
            optical_state.trigger_standard()
            six_eyes_overlay.dismiss()
            pill.orb.set_optical_state(optical_state.theme, awaken_blend=0.0, reveal_progress=1.0)

    presence_menu = menu.addMenu("Presence Mode")
    for pm in PRESENCE_MODES:
        p_act = QAction(pm.title(), presence_menu)
        p_act.triggered.connect(lambda _checked=False, m=pm: (
            hud.set_presence_mode(m),
            save_env_settings({"PRESENCE_MODE": m}),
        ))
        presence_menu.addAction(p_act)

    act_awaken = QAction("Awaken / Standard Six Eyes", menu)
    act_awaken.triggered.connect(_handle_awaken_toggle)
    act_toggle_cursor = QAction("Toggle Rounded Cursor Skin", menu)
    act_toggle_cursor.triggered.connect(_handle_toggle_cursor)
    act_toggle_captions = QAction("Toggle Live Captions (CC)", menu)
    act_toggle_captions.triggered.connect(_handle_toggle_captions)
    act_settings = QAction("Settings & Flags...", menu)
    act_settings.triggered.connect(_handle_open_settings)
    act_pause = QAction("Pause / Resume", menu)
    act_pause.triggered.connect(_handle_toggle_pause)
    act_quit = QAction("Quit KursorAI", menu)
    act_quit.triggered.connect(_handle_stop)
    for act in (act_toggle_pill, act_awaken, act_toggle_cursor, act_toggle_captions, act_settings, act_pause, act_quit):
        menu.addAction(act)
    tray.setContextMenu(menu)
    tray.show()

    # Supervised background worker: auto-recovers from transient errors instead of exiting.
    log_path = Path(__file__).resolve().parent / "logs" / "kursor.log"

    def _supervised_worker() -> None:
        while not stop_requested[0] and not hud._closed.is_set():
            try:
                run_agent_coro()
                return
            except Exception as exc:
                msg = str(exc)
                try:
                    log_path.parent.mkdir(parents=True, exist_ok=True)
                    with log_path.open("a", encoding="utf-8") as fh:
                        fh.write(f"\n[Worker Exception] {msg}\n")
                except OSError:
                    pass
                if "authentication failed" in msg.lower():
                    hud.set_status("API Key Error — check .env")
                    hud.append(f"\n[Auth Error] {msg}")
                    while not stop_requested[0] and not hud._closed.is_set():
                        time.sleep(0.5)
                    return
                if stop_requested[0] or hud._closed.is_set():
                    return
                hud.set_status("Reconnecting...")
                hud.append(f"\n[Auto-Recover] {msg}")
                time.sleep(1.5)

    worker = threading.Thread(target=_supervised_worker, daemon=True)
    worker.start()

    phase = [0.0]
    tick_count = [0]
    current_mode = ["listening"]

    def _frame_tick() -> None:
        tick_count[0] += 1
        phase[0] += 0.16
        for kind, payload in hud.drain_events():
            if kind == "close":
                _finish_intro(activate_skin=False)
                cursor_mgr.restore(force=True)
                tray.hide()
                app.quit()
                return
            if kind == "append":
                pill.append_log(str(payload))
            elif kind == "status":
                st = str(payload)
                lower = st.lower()
                if "paused" in lower:
                    current_mode[0] = "paused"
                elif "running" in lower or "clicking" in lower or "speaking" in lower:
                    current_mode[0] = "running"
                else:
                    current_mode[0] = "listening"
                pill.set_status_text(st, current_mode[0])
            elif kind == "ripple" and isinstance(payload, tuple):
                cursor_aura.trigger_ripple(int(payload[0]), int(payload[1]))
            elif kind == "flash" and isinstance(payload, tuple):
                target_flash.flash_at(int(payload[0]), int(payload[1]))
            elif kind == "caption" and isinstance(payload, tuple):
                caption_overlay.show_caption(str(payload[1]), role=str(payload[0]))
            elif kind == "optical" and isinstance(payload, tuple):
                omode, oreason = str(payload[0]), str(payload[1])
                if omode == "awakened":
                    optical_state.trigger_awaken(reason=oreason)
                    ov_theme = optical_state.theme if optical_state.theme in {"six_eyes", "azure_core"} else "six_eyes"
                    six_eyes_overlay.play_awaken(
                        theme=ov_theme,
                        reason=oreason,
                        motion_intensity=optical_state.motion_intensity,
                        reduced_motion=optical_state.reduced_motion,
                    )
                    pill.orb.set_optical_state(ov_theme, awaken_blend=1.0, reveal_progress=1.0)
                else:
                    optical_state.trigger_standard()
                    six_eyes_overlay.dismiss()
                    pill.orb.set_optical_state(optical_state.theme, awaken_blend=0.0, reveal_progress=1.0)
            elif kind == "presence":
                pm = str(payload).lower()
                if pm in {"quiet", "dnd", "recording", "meeting"}:
                    pill.set_status_text(f"Mode: {pm.title()}", "paused")
                else:
                    pill.set_status_text("Listening" if pm == "active" else f"Mode: {pm.title()}", "listening")
            elif kind == "confirm" and isinstance(payload, tuple):
                summary, done_ev, holder = payload
                holder[0] = show_confirmation_dialog(str(summary), parent=pill)
                done_ev.set()

        if optical_state.step():
            pill.orb.set_optical_state(
                optical_state.theme if optical_state.theme != "crimson_cloud" or optical_state.mode == "standard" else "six_eyes",
                awaken_blend=optical_state.awaken_blend,
                reveal_progress=1.0,
            )
        six_eyes_overlay.tick(phase[0])
        target_flash.tick()
        caption_overlay.tick()

        if not worker.is_alive():
            _finish_intro(activate_skin=False)
            cursor_mgr.restore(force=True)
            tray.hide()
            app.quit()
            return

        if not intro_done[0]:
            elapsed = time.monotonic() - intro_start
            start_pt = intro_cloud.center_global()
            cur_pt = QCursor.pos()
            end_pt = (float(cur_pt.x()), float(cur_pt.y()))

            if elapsed < 0.36:
                pop_t = elapsed / 0.36
                intro_cloud.set_frame_state(
                    scale=0.22 + 0.78 * _ease_out_back(pop_t),
                    opacity=min(1.0, pop_t * 1.35),
                    inner_ptr_alpha=1.0,
                    trail_global=[],
                )
            elif elapsed < 1.46:
                flight_t = (elapsed - 0.36) / 1.10
                px, py = compute_spiral_cursor_pos(start_pt, end_pt, flight_t)
                intro_trail.append((px, py))
                if len(intro_trail) > 22:
                    del intro_trail[:-22]

                fade_inner = max(0.0, 1.0 - flight_t * 10.0)
                intro_cloud.set_frame_state(
                    scale=1.0 + 0.025 * math.sin(flight_t * math.pi * 2.0),
                    opacity=1.0,
                    inner_ptr_alpha=fade_inner,
                    trail_global=intro_trail,
                )
                if not intro_cursor.isVisible():
                    intro_cursor.launch_kick()
                    intro_cursor.show()
                fly_scale = 1.60 - 0.72 * flight_t
                intro_cursor.update_motion(
                    px,
                    py,
                    scale=fly_scale,
                    opacity=1.0,
                )
            elif elapsed < 1.80:
                end_t = (elapsed - 1.46) / 0.34
                if not intro_landed[0]:
                    intro_landed[0] = True
                    intro_cursor.hide()
                    if enable_cursor_skin:
                        cursor_state[0] = cursor_mgr.activate(watch_exit=True)
                    pill.set_cursor_visual(cursor_state[0])
                    cursor_aura.set_enabled_aura(cursor_state[0])
                    cursor_aura.trigger_ripple(int(end_pt[0]), int(end_pt[1]))
                    edge_glow.show()
                intro_cloud.set_frame_state(
                    scale=1.0 + 0.12 * end_t,
                    opacity=max(0.0, 1.0 - end_t),
                    inner_ptr_alpha=0.0,
                    trail_global=intro_trail[-max(0, int((1.0 - end_t) * len(intro_trail))):],
                )
                pill.setWindowOpacity(min(1.0, end_t))
            else:
                _finish_intro()

        if intro_landed[0] or intro_done[0]:
            effective_mode = "paused" if paused_state[0] else current_mode[0]
            cursor_aura.tick(phase[0], ai_working=(effective_mode == "running"))
            if tick_count[0] % 3 == 0:
                pill.tick(phase[0])
                edge_glow.set_state(phase[0], effective_mode)

    timer = QTimer()
    timer.setTimerType(Qt.TimerType.PreciseTimer)
    timer.timeout.connect(_frame_tick)
    timer.start(16)  # Crisp 60 FPS startup spiral + smooth ongoing cursor tracking

    try:
        return app.exec()
    finally:
        stop_requested[0] = True
        _finish_intro(activate_skin=False)
        cursor_mgr.restore(force=True)
        tray.hide()
