"""Real-time Windows screen capture (multi-monitor + X/Y grid) and PCM audio I/O."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import ctypes
import io
import threading
import time
from dataclasses import dataclass

import mss
import sounddevice as sd
from PIL import Image, ImageDraw, ImageFont


def enable_dpi_awareness() -> None:
    """Ensure Windows reports physical pixel coordinates across monitors."""
    try:
        shcore = getattr(ctypes.windll, "shcore", None)
        if shcore is not None:
            shcore.SetProcessDpiAwareness(2)
            return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


enable_dpi_awareness()


@dataclass(frozen=True)
class MonitorInfo:
    """Physical screen rectangle for a single Windows display."""

    index: int
    left: int
    top: int
    width: int
    height: int
    is_primary: bool = False


@dataclass(frozen=True)
class MonitorTile:
    """Placement of one monitor inside the vertically stacked composite frame sent to Live API."""

    monitor: MonitorInfo
    img_y: int
    tile_w: int
    tile_h: int
    canvas_w: int
    canvas_h: int


@dataclass(frozen=True)
class ScreenFrame:
    """JPEG-encoded desktop frame along with all captured monitor rectangles."""

    jpeg_bytes: bytes
    width: int
    height: int
    left: int = 0
    top: int = 0
    monitors: tuple[MonitorInfo, ...] = ()
    thumb_bytes: bytes = b""
    tiles: tuple[MonitorTile, ...] = ()


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def get_cursor_position() -> tuple[int, int] | None:
    """Return current physical mouse cursor (x, y) or None if unavailable."""
    try:
        pt = _POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
            return int(pt.x), int(pt.y)
    except Exception:
        pass
    return None


def get_all_monitors() -> list[MonitorInfo]:
    """Return physical bounds for all connected displays (1-based index)."""
    mss_cls = getattr(mss, "MSS", mss.mss)
    with mss_cls() as sct:
        raw_monitors = sct.monitors
        if len(raw_monitors) <= 1:
            m = raw_monitors[0]
            return [
                MonitorInfo(
                    index=1,
                    left=int(m["left"]),
                    top=int(m["top"]),
                    width=int(m["width"]),
                    height=int(m["height"]),
                    is_primary=True,
                )
            ]
        return [
            MonitorInfo(
                index=idx,
                left=int(m["left"]),
                top=int(m["top"]),
                width=int(m["width"]),
                height=int(m["height"]),
                is_primary=bool(m.get("is_primary", idx == 1)),
            )
            for idx, m in enumerate(raw_monitors[1:], start=1)
        ]


_THREAD_LOCAL = threading.local()
_CAPTURE_LOCK = threading.Lock()


def _init_capture_thread_com() -> None:
    """Initialize capture worker thread in MTA apartment to prevent 0x8001010d COM notices."""
    try:
        ctypes.windll.ole32.CoInitializeEx(None, 0x0)  # COINIT_MULTITHREADED
    except Exception:
        pass


_CAPTURE_EXECUTOR = ThreadPoolExecutor(
    max_workers=1,
    thread_name_prefix="kursor-capture",
    initializer=_init_capture_thread_com,
)
_TEMPLATE_CACHE: dict[tuple[tuple[int, int, int, int, bool], ...], tuple[Image.Image, list[tuple[int, int, int]]]] = {}


def _is_input_desktop_accessible() -> bool:
    """Return False when Windows secure desktop (UAC / Lock Screen) blocks GDI capture."""
    try:
        user32 = ctypes.windll.user32
        hdesk = user32.OpenInputDesktop(0, False, 0x0001)
        if hdesk:
            user32.CloseDesktop(hdesk)
            return True
        return False
    except Exception:
        return True


def is_excluded_app_focused(excluded_apps: tuple[str, ...] | list[str]) -> str | None:
    """Return the matched excluded app name if the foreground window is private/excluded."""
    terms = [t.strip().lower() for t in (excluded_apps or ()) if t and t.strip()]
    if not terms:
        return None
    try:
        import os

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        title = ""
        length = user32.GetWindowTextLengthW(hwnd)
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip().lower()
        proc_name = ""
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value:
            hproc = kernel32.OpenProcess(0x1000, False, int(pid.value))
            if hproc:
                try:
                    pbuf = ctypes.create_unicode_buffer(512)
                    plen = ctypes.c_ulong(512)
                    if kernel32.QueryFullProcessImageNameW(hproc, 0, pbuf, ctypes.byref(plen)):
                        proc_name = os.path.basename(pbuf.value).lower()
                finally:
                    kernel32.CloseHandle(hproc)
        haystack = f"{title} {proc_name}"
        for term in terms:
            if term in haystack:
                return term
    except Exception:
        return None
    return None


def _get_sct(cache_key: tuple[int, int, int] = (0, 0, 0)):
    """Return a reusable thread-local mss instance keyed by monitor geometry to avoid DIB churn."""
    pool = getattr(_THREAD_LOCAL, "scts", None)
    if pool is None:
        pool = {}
        _THREAD_LOCAL.scts = pool
    sct = pool.get(cache_key)
    if sct is None:
        mss_cls = getattr(mss, "MSS", mss.mss)
        sct = mss_cls()
        pool[cache_key] = sct
    return sct


def _drop_sct(cache_key: tuple[int, int, int]) -> None:
    pool = getattr(_THREAD_LOCAL, "scts", None)
    if not pool:
        return
    sct = pool.pop(cache_key, None)
    if sct is not None:
        try:
            sct.close()
        except Exception:
            pass


def _grab_monitor_safe(idx: int, mon: dict[str, int]) -> Image.Image:
    """Grab one monitor cleanly using a size-matched MSS instance so CreateDIBSection never churns."""
    w, h = int(mon["width"]), int(mon["height"])
    key = (int(idx), w, h)
    sct = _get_sct(key)
    try:
        raw = sct.grab(mon)
        return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    except Exception:
        _drop_sct(key)
        raise


def _get_composite_template(
    layout: list[tuple[MonitorInfo, int, int]],
    target_w: int,
) -> tuple[Image.Image, list[tuple[int, int, int]]]:
    """Build and cache composite background + monitor banners (zero per-frame text drawing)."""
    key = tuple((m.index, m.width, m.height, tw_h[0], m.is_primary) for m, *tw_h in layout)
    cached = _TEMPLATE_CACHE.get(key)
    if cached is not None:
        return cached

    banner_h = 20
    gap = 4
    total_h = sum(banner_h + th for _, _, th in layout) + max(0, len(layout) - 1) * gap
    template = Image.new("RGB", (target_w, total_h), (17, 24, 39))
    draw = ImageDraw.Draw(template)
    font = ImageFont.load_default()

    offsets: list[tuple[int, int, int]] = []
    y_off = 0
    for mon, tw, th in layout:
        img_y = y_off + banner_h
        offsets.append((img_y, tw, th))
        y_norm_start = int(round((img_y / max(1, total_h)) * 1000))
        y_norm_end = int(round(((img_y + th) / max(1, total_h)) * 1000))
        role = "PRIMARY" if mon.is_primary else "SECONDARY"
        draw.text(
            (6, y_off + 4),
            f"MONITOR {mon.index} ({role} {mon.width}x{mon.height}) [x:0..1000, y:{y_norm_start}..{y_norm_end}]",
            fill=(147, 197, 253),
            font=font,
        )
        y_off = img_y + th + gap

    result = (template, offsets)
    _TEMPLATE_CACHE[key] = result
    return result


def capture_screen_jpeg(
    *,
    max_dim: int = 768,
    quality: int = 55,
    monitor_index: int | None = None,
) -> ScreenFrame:
    """Capture all monitors stacked vertically at 10+ FPS with cursor marker."""
    if not _is_input_desktop_accessible():
        raise RuntimeError("Desktop temporarily inaccessible (UAC or lock screen).")
    cursor = get_cursor_position()
    with _CAPTURE_LOCK:
        sct = _get_sct((0, 0, 0))
        raw_monitors = sct.monitors
        if len(raw_monitors) <= 1:
            selected = [(1, raw_monitors[0])]
        elif monitor_index is not None and 1 <= monitor_index < len(raw_monitors):
            selected = [(monitor_index, raw_monitors[monitor_index])]
        else:
            selected = list(enumerate(raw_monitors[1:], start=1))

        target_w = max(512, min(max_dim, 1280))
        resized_tiles: list[Image.Image] = []
        layout: list[tuple[MonitorInfo, int, int]] = []
        infos: list[MonitorInfo] = []

        for idx, m in selected:
            info = MonitorInfo(
                index=idx,
                left=int(m["left"]),
                top=int(m["top"]),
                width=int(m["width"]),
                height=int(m["height"]),
                is_primary=bool(m.get("is_primary", idx == 1)),
            )
            infos.append(info)
            img = _grab_monitor_safe(idx, m)
            if img.width != target_w:
                scaled_h = max(1, int(round(img.height * (target_w / img.width))))
                img = img.resize((target_w, scaled_h), Image.Resampling.BILINEAR)
            resized_tiles.append(img)
            layout.append((info, img.width, img.height))

    template, offsets = _get_composite_template(layout, target_w)
    composite = template.copy()
    for img, (img_y, _, _) in zip(resized_tiles, offsets):
        composite.paste(img, (0, img_y))

    if cursor is not None:
        cx, cy = cursor
        draw: ImageDraw.ImageDraw | None = None
        for info, (img_y, tw, th) in zip(infos, offsets):
            if info.left <= cx < info.left + info.width and info.top <= cy < info.top + info.height:
                rx = int(round(((cx - info.left) / info.width) * tw))
                ry = img_y + int(round(((cy - info.top) / info.height) * th))
                draw = draw or ImageDraw.Draw(composite)
                draw.ellipse([rx - 7, ry - 7, rx + 7, ry + 7], outline=(239, 68, 68), width=2)
                draw.ellipse([rx - 2, ry - 2, rx + 2, ry + 2], fill=(239, 68, 68))
                break

    thumb = composite.convert("L").resize((32, 32), Image.Resampling.BILINEAR).tobytes()
    buf = io.BytesIO()
    composite.save(buf, format="JPEG", quality=quality)
    primary = infos[0]
    cw, ch = composite.size
    tiles = tuple(
        MonitorTile(
            monitor=info,
            img_y=img_y,
            tile_w=tw,
            tile_h=th,
            canvas_w=cw,
            canvas_h=ch,
        )
        for info, (img_y, tw, th) in zip(infos, offsets)
    )
    return ScreenFrame(
        jpeg_bytes=buf.getvalue(),
        width=primary.width,
        height=primary.height,
        left=primary.left,
        top=primary.top,
        monitors=tuple(infos),
        thumb_bytes=thumb,
        tiles=tiles,
    )


def capture_raw_monitor_jpeg(
    *,
    monitor_index: int = 1,
    max_dim: int = 1280,
    quality: int = 85,
) -> ScreenFrame:
    """Capture a single clean monitor image (no grid/banner) for exact UI grounding."""
    if not _is_input_desktop_accessible():
        raise RuntimeError("Desktop temporarily inaccessible (UAC or lock screen).")
    with _CAPTURE_LOCK:
        sct = _get_sct((0, 0, 0))
        raw_monitors = sct.monitors
        if len(raw_monitors) <= 1:
            idx, m = 1, raw_monitors[0]
        else:
            idx = max(1, min(int(monitor_index), len(raw_monitors) - 1))
            m = raw_monitors[idx]

        info = MonitorInfo(
            index=idx,
            left=int(m["left"]),
            top=int(m["top"]),
            width=int(m["width"]),
            height=int(m["height"]),
            is_primary=bool(m.get("is_primary", idx == 1)),
        )
        img = _grab_monitor_safe(idx, m)
    if max(img.width, img.height) > max_dim:
        img.thumbnail((max_dim, max_dim), Image.Resampling.BILINEAR)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return ScreenFrame(
        jpeg_bytes=buf.getvalue(),
        width=info.width,
        height=info.height,
        left=info.left,
        top=info.top,
        monitors=(info,),
    )


async def capture_screen_jpeg_async(
    *,
    max_dim: int = 768,
    quality: int = 55,
    monitor_index: int | None = None,
) -> ScreenFrame:
    """Run screen capture on a dedicated single GDI thread to prevent Windows DIB leaks."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        _CAPTURE_EXECUTOR,
        lambda: capture_screen_jpeg(
            max_dim=max_dim,
            quality=quality,
            monitor_index=monitor_index,
        ),
    )


class AudioDuplex:
    """Manages 16kHz mono mic input and lock-protected 24kHz mono speaker output."""

    def __init__(
        self,
        *,
        input_rate: int = 16000,
        output_rate: int = 24000,
        chunk_ms: int = 100,
        echo_tail_sec: float = 0.35,
    ) -> None:
        self.input_rate = input_rate
        self.output_rate = output_rate
        self.input_frames = int(input_rate * chunk_ms / 1000)
        self.echo_tail_sec = echo_tail_sec

        self._in_queue: asyncio.Queue[bytes] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()
        self._out_buffer = bytearray()
        self._odd_byte = b""
        self._playing_until = 0.0
        self._in_stream: sd.RawInputStream | None = None
        self._out_stream: sd.RawOutputStream | None = None

    @property
    def is_playing(self) -> bool:
        """Return True while audio is queued/playing or within the short echo tail."""
        with self._lock:
            return len(self._out_buffer) > 0 or time.monotonic() < self._playing_until

    def start(self, loop: asyncio.AbstractEventLoop) -> asyncio.Queue[bytes]:
        """Start microphone and speaker audio streams cleanly (closing any prior streams)."""
        self.stop()
        self._loop = loop
        self._in_queue = asyncio.Queue(maxsize=64)

        def input_callback(indata, _frames, _time_info, _status) -> None:
            loop_ref = self._loop
            queue_ref = self._in_queue
            if loop_ref is None or queue_ref is None or loop_ref.is_closed():
                return
            payload = bytes(indata)

            def _push() -> None:
                if queue_ref.full():
                    try:
                        queue_ref.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                queue_ref.put_nowait(payload)

            try:
                loop_ref.call_soon_threadsafe(_push)
            except RuntimeError:
                pass

        def output_callback(outdata, frames, _time_info, _status) -> None:
            needed = frames * 2  # 16-bit mono = 2 bytes per sample
            outdata[:] = self.drain_pcm(needed)

        self._in_stream = sd.RawInputStream(
            samplerate=self.input_rate,
            blocksize=self.input_frames,
            channels=1,
            dtype="int16",
            callback=input_callback,
        )
        self._out_stream = sd.RawOutputStream(
            samplerate=self.output_rate,
            channels=1,
            dtype="int16",
            callback=output_callback,
        )
        self._in_stream.start()
        self._out_stream.start()
        return self._in_queue

    def play_pcm(self, pcm_bytes: bytes) -> None:
        """Queue 24kHz 16-bit mono PCM audio bytes safely, preserving int16 alignment."""
        if not pcm_bytes:
            return
        with self._lock:
            data = self._odd_byte + pcm_bytes
            if len(data) % 2 == 1:
                self._odd_byte = data[-1:]
                data = data[:-1]
            else:
                self._odd_byte = b""
            if data:
                self._out_buffer.extend(data)

    def drain_pcm(self, needed_bytes: int) -> bytes:
        """Drain up to `needed_bytes` of aligned PCM audio immediately (zero-padded if idle)."""
        with self._lock:
            available = len(self._out_buffer)
            if available >= needed_bytes:
                chunk = bytes(self._out_buffer[:needed_bytes])
                del self._out_buffer[:needed_bytes]
                self._playing_until = time.monotonic() + self.echo_tail_sec
                return chunk
            if available > 0:
                chunk = bytes(self._out_buffer) + (b"\x00" * (needed_bytes - available))
                self._out_buffer.clear()
                self._playing_until = time.monotonic() + self.echo_tail_sec
                return chunk
            return b"\x00" * needed_bytes

    def clear_playback(self) -> None:
        """Immediately flush queued output audio (used on barge-in interruption)."""
        with self._lock:
            self._out_buffer.clear()
            self._odd_byte = b""
            self._playing_until = 0.0

    def stop(self) -> None:
        """Stop and close audio streams."""
        for stream in (self._in_stream, self._out_stream):
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass
        self._in_stream = None
        self._out_stream = None
        self.clear_playback()
