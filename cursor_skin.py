"""Generates and manages the rounded glowing KursorAI Windows cursor skin and app icons."""

from __future__ import annotations

import atexit
import ctypes
import ctypes.wintypes as wt
import math
import os
import signal
import struct
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32.LoadCursorFromFileW.argtypes = [wt.LPCWSTR]
_user32.LoadCursorFromFileW.restype = wt.HANDLE
_user32.SetSystemCursor.argtypes = [wt.HANDLE, wt.DWORD]
_user32.SetSystemCursor.restype = wt.BOOL
_user32.CopyIcon.argtypes = [wt.HANDLE]
_user32.CopyIcon.restype = wt.HANDLE
_user32.SystemParametersInfoW.argtypes = [wt.UINT, wt.UINT, wt.LPVOID, wt.UINT]
_user32.SystemParametersInfoW.restype = wt.BOOL
_kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_kernel32.OpenProcess.restype = wt.HANDLE
_kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
_kernel32.WaitForSingleObject.restype = wt.DWORD
_kernel32.CloseHandle.argtypes = [wt.HANDLE]
_kernel32.CloseHandle.restype = wt.BOOL

_SPI_SETCURSORS = 0x0057
_SPIF_SENDCHANGE = 0x0002
_OCR_NORMAL = 32512
_OCR_HAND = 32649
_OCR_APPSTARTING = 32650
_SKINNED_CURSOR_IDS = (_OCR_NORMAL, _OCR_HAND, _OCR_APPSTARTING)
_ROTATION_STEP_DEG = 15  # 24 pre-baked 12x-supersampled rotated cursor frames
_DEFAULT_REST_ANGLE_DEG = -135.0
_SYNCHRONIZE = 0x00100000
_INFINITE = 0xFFFFFFFF

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
CURSOR_MARKER_PATH = ASSETS_DIR / ".cursor_active"


def _draw_rounded_pointer(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    *,
    fill: tuple[int, int, int, int],
    radius: float,
) -> None:
    """Draw a clean rounded-corner triangle pointer using circles + polygon."""
    draw.polygon(pts, fill=fill)
    for x, y in pts:
        draw.ellipse([x - radius, y - radius, x + radius, y + radius], fill=fill)
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * radius, dx / length * radius
        draw.polygon(
            [
                (x1 + nx, y1 + ny),
                (x2 + nx, y2 + ny),
                (x2 - nx, y2 - ny),
                (x1 - nx, y1 - ny),
            ],
            fill=fill,
        )


def render_kursor_cursor_image(
    size: int = 48,
    *,
    angle_deg: float = _DEFAULT_REST_ANGLE_DEG,
) -> Image.Image:
    """Render a symmetric, razor-sharp supersampled crimson KursorAI dart pointer at `angle_deg`."""
    scale = 12 if size <= 64 else (4 if size <= 256 else 2)
    s = size * scale
    canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    # Symmetric sleek dart facing +X (0 deg) centered at (0.5*s, 0.5*s), tip at 0.84*s (+0.34*s)
    _draw_rounded_pointer(
        draw,
        [(s * 0.84, s * 0.50), (s * 0.22, s * 0.22), (s * 0.32, s * 0.50), (s * 0.22, s * 0.78)],
        fill=(239, 68, 68, 255),
        radius=s * 0.045,
    )
    _draw_rounded_pointer(
        draw,
        [(s * 0.80, s * 0.50), (s * 0.25, s * 0.26), (s * 0.34, s * 0.50), (s * 0.25, s * 0.74)],
        fill=(255, 255, 255, 255),
        radius=s * 0.032,
    )
    _draw_rounded_pointer(
        draw,
        [(s * 0.74, s * 0.50), (s * 0.29, s * 0.31), (s * 0.37, s * 0.50), (s * 0.29, s * 0.69)],
        fill=(45, 5, 14, 255),
        radius=s * 0.020,
    )
    if abs(angle_deg) > 0.01:
        canvas = canvas.rotate(-float(angle_deg), resample=Image.Resampling.BICUBIC, expand=False)
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def _rotated_cursor_hotspot(size: int, angle_deg: float) -> tuple[int, int]:
    """Compute exact (x, y) click hotspot at the tip of the rotated symmetric dart."""
    rad = math.radians(float(angle_deg))
    hx = int(round((size * 0.5) + (size * 0.34) * math.cos(rad)))
    hy = int(round((size * 0.5) + (size * 0.34) * math.sin(rad)))
    return (max(0, min(size - 1, hx)), max(0, min(size - 1, hy)))


def render_kursor_blank_cursor_image(size: int = 32) -> Image.Image:
    """Transparent cursor used solely during the 1.1s intro spiral so only 1 cursor is visible."""
    return Image.new("RGBA", (size, size), (0, 0, 0, 0))


def render_kursor_logo(size: int = 1444) -> Image.Image:
    """Render a supersampled 1444p glossy crimson cloud + dark ruby pointer KursorAI emblem."""
    scale = 2 if size >= 512 else 3
    s = size * scale
    canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # Larger, fuller cloud lobes filling the icon frame cleanly with zero edge clipping
    puffs = [
        (0.50, 0.32, 0.242),
        (0.29, 0.47, 0.210),
        (0.71, 0.47, 0.210),
        (0.37, 0.65, 0.220),
        (0.63, 0.65, 0.220),
        (0.50, 0.52, 0.275),
    ]

    # Outer vibrant crimson-red ambient glow
    aura = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    a_draw = ImageDraw.Draw(aura)
    for cx, cy, rr in puffs:
        a_draw.ellipse(
            [(cx - rr) * s, (cy - rr) * s, (cx + rr) * s, (cy + rr) * s],
            fill=(244, 63, 94, 210),
        )
    aura = aura.filter(ImageFilter.GaussianBlur(radius=s * 0.040))
    canvas = Image.alpha_composite(canvas, aura)

    # Crisp luminous white-rose glass rim
    rim = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    r_draw = ImageDraw.Draw(rim)
    for cx, cy, rr in puffs:
        r_draw.ellipse(
            [(cx - rr) * s, (cy - rr) * s, (cx + rr) * s, (cy + rr) * s],
            fill=(255, 245, 246, 252),
        )
    canvas = Image.alpha_composite(canvas, rim)

    # Deep ruby -> vibrant scarlet-red body mask
    inner = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    i_draw = ImageDraw.Draw(inner)
    body_mask = Image.new("L", (s, s), 0)
    m_draw = ImageDraw.Draw(body_mask)
    for cx, cy, rr in puffs:
        r_in = rr * 0.90
        box = [(cx - r_in) * s, (cy - r_in) * s, (cx + r_in) * s, (cy + r_in) * s]
        i_draw.ellipse(box, fill=(210, 20, 46, 255))
        m_draw.ellipse(box, fill=255)

    # Radiant neon coral-crimson inner core bloom
    center_glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    cg_draw = ImageDraw.Draw(center_glow)
    cg_draw.ellipse(
        [s * 0.19, s * 0.18, s * 0.81, s * 0.78],
        fill=(255, 68, 88, 250),
    )
    cg_draw.ellipse(
        [s * 0.30, s * 0.27, s * 0.70, s * 0.65],
        fill=(255, 148, 162, 215),
    )
    center_glow = center_glow.filter(ImageFilter.GaussianBlur(radius=s * 0.065))
    center_glow.putalpha(ImageChops.darker(center_glow.getchannel("A"), body_mask))
    inner = Image.alpha_composite(inner, center_glow)

    # Silky top-dome specular glass shine (smooth fade, no hard oval edge)
    sheen = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sh_draw = ImageDraw.Draw(sheen)
    sh_draw.ellipse(
        [s * 0.24, s * 0.09, s * 0.76, s * 0.36],
        fill=(255, 240, 242, 125),
    )
    sheen = sheen.filter(ImageFilter.GaussianBlur(radius=s * 0.045))
    sheen.putalpha(ImageChops.darker(sheen.getchannel("A"), body_mask))
    inner = Image.alpha_composite(inner, sheen)
    canvas = Image.alpha_composite(canvas, inner)

    # Sleek rounded obsidian-ruby pointer with thin bright coral-white edge glow
    ptr = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    p_draw = ImageDraw.Draw(ptr)
    _draw_rounded_pointer(
        p_draw,
        [(s * 0.382, s * 0.382), (s * 0.642, s * 0.464), (s * 0.464, s * 0.654)],
        fill=(255, 215, 222, 175),
        radius=s * 0.046,
    )
    _draw_rounded_pointer(
        p_draw,
        [(s * 0.39, s * 0.39), (s * 0.635, s * 0.465), (s * 0.465, s * 0.645)],
        fill=(34, 4, 11, 255),
        radius=s * 0.042,
    )
    canvas = Image.alpha_composite(canvas, ptr)
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def write_cur_file(rgba_img: Image.Image, out_path: Path, hotspot: tuple[int, int] = (8, 8)) -> Path:
    """Encode an RGBA Pillow image as a 32-bit ARGB Windows .cur file."""
    img = rgba_img.convert("RGBA")
    w, h = img.size
    flipped = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    r, g, b, a = flipped.split()
    bgra = Image.merge("RGBA", (b, g, r, a)).tobytes()

    # 1bpp AND mask padded to 4-byte rows (all 0s since alpha channel carries transparency)
    row_bytes = ((w + 31) // 32) * 4
    and_mask = b"\x00" * (row_bytes * h)

    # BITMAPINFOHEADER (40 bytes): height is 2*h for XOR + AND masks
    bmi = struct.pack(
        "<IiiHHIIiiII",
        40,
        w,
        h * 2,
        1,
        32,
        0,
        len(bgra) + len(and_mask),
        0,
        0,
        0,
        0,
    )
    dib_payload = bmi + bgra + and_mask

    # ICONDIR (6 bytes: reserved=0, type=2 for cursor, count=1)
    header = struct.pack("<HHH", 0, 2, 1)
    # ICONDIRENTRY (16 bytes)
    entry = struct.pack(
        "<BBBBHHII",
        w if w < 256 else 0,
        h if h < 256 else 0,
        0,
        0,
        int(hotspot[0]),
        int(hotspot[1]),
        len(dib_payload),
        6 + 16,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(header + entry + dib_payload)
    return out_path


def ensure_kursor_assets(*, force: bool = False) -> tuple[Path, Path, Path]:
    """Ensure upscaled cursor (.cur), rotated bank, UHD pointer sprite, app icon, and logo exist."""
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    rot_dir = ASSETS_DIR / "cursor_rot"
    cur_path = ASSETS_DIR / "kursor_cursor_v2.cur"
    blank_path = ASSETS_DIR / "kursor_blank.cur"
    ptr_png_path = ASSETS_DIR / "kursor_pointer_hd.png"
    ico_path = ASSETS_DIR / "kursor_app.ico"
    png_path = ASSETS_DIR / "kursor_logo.png"

    if force or not cur_path.exists():
        cur_img = render_kursor_cursor_image(48, angle_deg=_DEFAULT_REST_ANGLE_DEG)
        write_cur_file(cur_img, cur_path, hotspot=_rotated_cursor_hotspot(48, _DEFAULT_REST_ANGLE_DEG))

    if force or not ptr_png_path.exists():
        # Ultra-crisp 1444x1444 0-deg sprite for smooth Qt rotation during startup spiral
        render_kursor_cursor_image(1444, angle_deg=0.0).save(ptr_png_path, format="PNG")

    if force or not blank_path.exists():
        write_cur_file(render_kursor_blank_cursor_image(32), blank_path, hotspot=(16, 16))

    rot_dir.mkdir(parents=True, exist_ok=True)
    for deg in range(0, 360, _ROTATION_STEP_DEG):
        rpath = rot_dir / f"cur_{deg:03d}.cur"
        if force or not rpath.exists():
            img = render_kursor_cursor_image(48, angle_deg=float(deg))
            write_cur_file(img, rpath, hotspot=_rotated_cursor_hotspot(48, float(deg)))

    if force or not png_path.exists() or not ico_path.exists():
        logo = render_kursor_logo(1444)
        logo.save(png_path, format="PNG")
        logo.save(
            ico_path,
            format="ICO",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )

    return cur_path, ico_path, png_path


def restore_system_cursors() -> bool:
    """Restore Windows default system cursors immediately and remove active marker."""
    ok = bool(_user32.SystemParametersInfoW(_SPI_SETCURSORS, 0, None, _SPIF_SENDCHANGE))
    try:
        CURSOR_MARKER_PATH.unlink(missing_ok=True)
    except OSError:
        pass
    return ok


def watch_parent_and_restore(parent_pid: int) -> None:
    """Block until `parent_pid` exits (even via crash/Task Manager), then restore cursors."""
    handle = _kernel32.OpenProcess(_SYNCHRONIZE, False, int(parent_pid))
    if not handle:
        if CURSOR_MARKER_PATH.exists():
            restore_system_cursors()
        return
    try:
        _kernel32.WaitForSingleObject(handle, _INFINITE)
    finally:
        _kernel32.CloseHandle(handle)
    if CURSOR_MARKER_PATH.exists():
        restore_system_cursors()


class CursorSkinManager:
    """Applies the rounded glowing KursorAI cursor skin and restores Windows defaults safely."""

    def __init__(self) -> None:
        self._active = False
        self._hidden = False
        self._cur_path: Path | None = None
        self._blank_path: Path | None = None
        self._rot_handles: dict[int, int] = {}
        self._last_rot_bucket: int | None = None
        self._hooks_registered = False
        self._guard_proc: subprocess.Popen[bytes] | None = None
        self._console_handler_ref = None

    @property
    def is_active(self) -> bool:
        return self._active

    def _register_exit_hooks(self) -> None:
        if self._hooks_registered:
            return
        self._hooks_registered = True
        atexit.register(lambda: self.restore(force=True))

        for sig_name in ("SIGINT", "SIGTERM", "SIGBREAK"):
            sig = getattr(signal, sig_name, None)
            if sig is None:
                continue
            try:
                prev = signal.getsignal(sig)

                def _sig_handler(signum, frame, _prev=prev) -> None:  # type: ignore[no-untyped-def]
                    self.restore(force=True)
                    if callable(_prev):
                        _prev(signum, frame)
                    elif _prev == signal.SIG_DFL:
                        raise SystemExit(0)

                signal.signal(sig, _sig_handler)
            except (ValueError, OSError):
                pass

        try:
            handler_type = ctypes.WINFUNCTYPE(wt.BOOL, wt.DWORD)

            def _ctrl_handler(_ctrl_type: int) -> bool:
                if self._active or CURSOR_MARKER_PATH.exists():
                    restore_system_cursors()
                return False

            self._console_handler_ref = handler_type(_ctrl_handler)
            _kernel32.SetConsoleCtrlHandler(self._console_handler_ref, True)
        except Exception:
            pass

    def _start_crash_guard(self) -> None:
        if self._guard_proc is not None and self._guard_proc.poll() is None:
            return
        exe = Path(sys.executable)
        pyw = exe.with_name("pythonw.exe")
        runner = str(pyw if pyw.exists() else exe)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        try:
            self._guard_proc = subprocess.Popen(
                [runner, str(Path(__file__).resolve()), "--watch-pid", str(os.getpid())],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                creationflags=flags,
                close_fds=True,
            )
        except OSError:
            self._guard_proc = None

    def _stop_crash_guard(self) -> None:
        proc = self._guard_proc
        self._guard_proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    def _apply_cursor_handle(self, handle: int) -> bool:
        ok_any = False
        for cursor_id in _SKINNED_CURSOR_IDS:
            copy_h = _user32.CopyIcon(handle)
            if copy_h and _user32.SetSystemCursor(copy_h, cursor_id):
                ok_any = True
        return ok_any

    def _apply_cursor_file(self, path: Path) -> bool:
        handle = _user32.LoadCursorFromFileW(str(path))
        if not handle:
            return False
        return self._apply_cursor_handle(handle)

    def _ensure_rot_handles(self) -> None:
        if self._rot_handles:
            return
        rot_dir = ASSETS_DIR / "cursor_rot"
        for deg in range(0, 360, _ROTATION_STEP_DEG):
            rpath = rot_dir / f"cur_{deg:03d}.cur"
            if rpath.exists():
                h = _user32.LoadCursorFromFileW(str(rpath))
                if h:
                    self._rot_handles[deg] = int(h)

    def set_hidden_during_intro(self, hidden: bool, *, watch_exit: bool = True) -> None:
        """Temporarily hide OS cursor during the 1.1s startup spiral so only 1 cursor is visible."""
        want = bool(hidden)
        if want == self._hidden:
            return
        if want:
            cur_path, _, _ = ensure_kursor_assets()
            self._cur_path = cur_path
            self._blank_path = cur_path.with_name("kursor_blank.cur")
            self._register_exit_hooks()
            if self._blank_path.exists() and self._apply_cursor_file(self._blank_path):
                self._hidden = True
                try:
                    CURSOR_MARKER_PATH.parent.mkdir(parents=True, exist_ok=True)
                    CURSOR_MARKER_PATH.write_text(str(os.getpid()), encoding="utf-8")
                except OSError:
                    pass
                if watch_exit:
                    self._start_crash_guard()
        else:
            self._hidden = False
            self._last_rot_bucket = None

    def set_rotation_angle(self, angle_deg: float) -> None:
        """Rotate the live Windows hardware cursor cleanly to the nearest 15-deg 4K frame (zero double cursor)."""
        if not self._active or self._hidden:
            return
        self._ensure_rot_handles()
        if not self._rot_handles:
            return
        bucket = (int(round(angle_deg / _ROTATION_STEP_DEG)) * _ROTATION_STEP_DEG) % 360
        if bucket == self._last_rot_bucket:
            return
        handle = self._rot_handles.get(bucket)
        if handle and self._apply_cursor_handle(handle):
            self._last_rot_bucket = bucket

    def activate(self, *, watch_exit: bool = False) -> bool:
        """Apply the rounded KursorAI cursor skin to normal, link-select, and busy-start pointers."""
        cur_path, _, _ = ensure_kursor_assets()
        self._cur_path = cur_path
        self._blank_path = cur_path.with_name("kursor_blank.cur")
        self._hidden = False
        self._last_rot_bucket = None
        self._register_exit_hooks()
        self._ensure_rot_handles()

        ok_any = self._apply_cursor_file(cur_path)
        self._active = ok_any
        if ok_any:
            try:
                CURSOR_MARKER_PATH.parent.mkdir(parents=True, exist_ok=True)
                CURSOR_MARKER_PATH.write_text(str(os.getpid()), encoding="utf-8")
            except OSError:
                pass
            if watch_exit:
                self._start_crash_guard()
        return ok_any

    def restore(self, *, force: bool = False) -> None:
        """Restore the default Windows system cursors."""
        if not self._active and not self._hidden and not force and not CURSOR_MARKER_PATH.exists():
            self._stop_crash_guard()
            return
        restore_system_cursors()
        self._active = False
        self._hidden = False
        self._last_rot_bucket = None
        self._stop_crash_guard()


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--watch-pid":
        try:
            watch_parent_and_restore(int(sys.argv[2]))
        except ValueError:
            pass
    elif "--restore" in sys.argv:
        restore_system_cursors()
