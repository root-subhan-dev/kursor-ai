"""Gemini 4 Live real-time desktop assistant orchestrator."""

from __future__ import annotations

import asyncio
import contextlib
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
from google import genai
from google.genai import types

from config import LANGUAGE_INSTRUCTIONS, MUTED_PRESENCE_MODES, PRESENCE_MODES, AppConfig
from optical_core import StartupReadinessTracker
from screen_audio import (
    _CAPTURE_EXECUTOR,
    AudioDuplex,
    MonitorInfo,
    MonitorTile,
    capture_screen_jpeg,
    get_all_monitors,
    is_excluded_app_focused,
)
from desktop_tools import DesktopToolkit, get_live_tool_declarations
from safety import SafetyController
from sound_fx import SoundFXEngine
from ui_hud import LiveOverlayHUD

_LOG_PATH = Path(__file__).resolve().parent / "logs" / "kursor.log"
_AUTH_ERROR_RE = re.compile(
    r"(API_KEY_INVALID|UNAUTHENTICATED|PERMISSION_DENIED|\bHTTP\s*(?:401|403)\b)",
    re.IGNORECASE,
)

SYSTEM_INSTRUCTION = (
    "You are a calm, helpful Windows desktop assistant powered by Gemini 4 Live. "
    "The user may speak or type in Hindi, Hinglish, or English—reply naturally in the same language, "
    "speaking clearly at a normal, relaxed pace. "
    "You can see the user's live desktop screen stream and hear their voice. "
    "TOOL RULES:\n"
    "1. CHROME / BROWSER TASKS: For ANY request to open a new tab, search inside a new tab, open a URL, "
    "or close a tab in Chrome/Edge (e.g. 'Chrome mein naya tab banao aur search karo'), ALWAYS call "
    "`browser_task(action='new_tab_search', query_or_url=..., browser='chrome')` in ONE call. It focuses the "
    "existing browser cleanly, opens a brand-new tab (`Ctrl+T`), and searches there without touching old tabs "
    "or opening duplicate browser windows. To open or focus any desktop app (SAP Logon, Notepad, Settings), call "
    "`open_app(target=...)`. To close any app, ALWAYS call `close_app(target=...)`—never Alt+F4.\n"
    "2. ONLY use mouse or keyboard tools when the user actually asks you to click, type, "
    "scroll, or interact with the UI. For questions or conversation, answer verbally without touching "
    "the mouse or keyboard.\n"
    "3. ACCURATE CLICKING & TYPING:\n"
    "   - If the user says 'yahan click karo' / 'jahan mera pointer/mouse hai' / 'click here', ALWAYS call "
    "`click_at_cursor(button='left', clicks=1 or 2)` immediately (0ms, exact mouse location)!\n"
    "   - For small text, menus, SAP Favorites/tree items, or form fields, call `click_element(target=..., monitor=...)` "
    "or `type_in_element(...)` **WITHOUT** `x_norm`/`y_norm` so precision single-monitor grounding locates the exact target!\n"
    "   - If you DO pass `x_norm`/`y_norm` (0..1000), read them directly from the FULL stacked image (each monitor's banner "
    "shows its exact `[y:..]` range; do NOT subtract Monitor 2's offset!).\n"
    "   - Use `clicks=2` for SAP Favorites, tree items, and connection list entries. Never claim 'maine sahi jagah click kar diya' "
    "unless the refreshed screen actually opened/changed—if a click missed, NEVER repeat the same `x_norm`/`y_norm`; omit them to re-ground!\n"
    "   - Pass `clear_first=True` to `type_in_element` when replacing existing text in a form field. Never click your own 'Gemini 4 Live' HUD.\n"
    "4. Always use `browser_task`, `click_element`, `type_in_element`, `type_text`, `press_key`, `press_hotkey`, or "
    "`scroll_screen` directly instead of `visual_computer_task`.\n"
    "5. COMPLETE EXECUTION & ZERO PREMATURE CHAT: Call `open_app`, `close_app`, or `browser_task` ONLY ONCE per "
    "step. NEVER narrate 'clicking element' or claim 'Done' BEFORE your tools execute and return `{\"ok\": true}`. "
    "Complete EVERY step of a multi-step user request cleanly before stopping.\n"
    "6. HEAVY / SCRIPTING / CODE DELEGATION: Whenever the user asks to write a script (podcast script, Python/PowerShell/HTML code), "
    "debug errors, draft long content, or solve a complex multi-step problem beyond fast voice control, ALWAYS call "
    "`delegate_heavy_task(task=..., preferred_model=..., paste_into_active_window=..., save_path=...)` immediately! "
    "Use `preferred_model='gemini-4-hydrogen'` for heavy/coding/deep tasks and `'gemini-3.8-flash'` for fast script/content generation "
    "(automatic failover applies). If Notepad or an editor is requested, open/focus it first and set `paste_into_active_window=True`.\n"
    "7. SAP GUI & MULTI-FIELD FORMS EXPERTISE:\n"
    "   - T-CODES: To open any SAP transaction (e.g. `FBL5N` customer line items, `FD10N` customer balance, `FAGLL03` G/L line items, "
    "`FBL1N` vendor line items, `MM03` material, `SE16N` table display, `VA03` sales order, `VF03` billing), ALWAYS call "
    "`sap_action(action='run_tcode', value='<TCODE>')` (uses `Ctrl+/` + `/n<TCODE>` + `Enter`). Never click random toolbar icons!\n"
    "   - CODES VS NAMES: In SAP selection screens, `Customer`, `Vendor`, `G/L Account`, and `Material` expect an account CODE/ID, "
    "NOT a full business name! If the user gives a NAME (like 'Acme Corp') without a code, do NOT type the full name straight into "
    "the code box and press F8—click the field, press `F4` (`sap_action(action='matchcode')`) to open Matchcode search, search `*Acme*`, "
    "and ask/select the exact customer code.\n"
    "   - MULTI-FIELD FORMS: Whenever filling 2+ fields on one screen (like Company Code `1000`, Customer code, From Date `01.04.2026`, "
    "To Date `17.12.2026`), ALWAYS use ONE `fill_form(fields=[...], monitor=...)` call instead of firing multiple `type_in_element` calls "
    "in parallel! Use `DD.MM.YYYY` dates in SAP. Put every value strictly in its OWN matching box. Never press `F8` (`submit_key='f8'`) "
    "until you have checked every required field is correct!"
)

_THINKING_MAP = {
    "MINIMAL": types.ThinkingLevel.MINIMAL,
    "LOW": types.ThinkingLevel.LOW,
    "MEDIUM": types.ThinkingLevel.MEDIUM,
    "HIGH": types.ThinkingLevel.HIGH,
}


def build_live_config(
    config: AppConfig,
    *,
    resumption_handle: str | None = None,
) -> types.LiveConnectConfig:
    """Build a verified LiveConnectConfig for Gemini 4 Live."""
    level_name = (config.thinking_level or "MINIMAL").strip().upper()
    if level_name not in _THINKING_MAP:
        level_name = "MINIMAL"
    thinking_level = _THINKING_MAP[level_name]
    thinking_cfg = (
        None
        if level_name == "MINIMAL"
        else types.ThinkingConfig(thinking_level=thinking_level)
    )
    lang_note = LANGUAGE_INSTRUCTIONS.get(
        (config.language_preset or "hinglish").strip().lower(),
        LANGUAGE_INSTRUCTIONS["hinglish"],
    )
    system_text = f"{SYSTEM_INSTRUCTION}\n8. LANGUAGE PREFERENCE: {lang_note}"
    return types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(
                    voice_name=config.voice_name
                )
            )
        ),
        thinking_config=thinking_cfg,
        media_resolution=types.MediaResolution.MEDIA_RESOLUTION_HIGH,
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(
                start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
                prefix_padding_ms=80,
                silence_duration_ms=280,
            ),
            turn_coverage=types.TurnCoverage.TURN_INCLUDES_ALL_INPUT,
        ),
        system_instruction=types.Content(
            parts=[types.Part(text=system_text)]
        ),
        tools=get_live_tool_declarations(),
        input_audio_transcription=types.AudioTranscriptionConfig(
            language_codes=list(config.transcribe_languages),
            custom_vocabulary=list(config.custom_vocabulary),
        ),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        proactivity=types.ProactivityConfig(
            proactive_audio=True,
            proactive_video=config.proactive_video,
        ),
        context_window_compression=types.ContextWindowCompressionConfig(
            sliding_window=types.SlidingWindow()
        ),
        session_resumption=(
            types.SessionResumptionConfig(handle=resumption_handle)
            if resumption_handle
            else types.SessionResumptionConfig()
        ),
    )


def build_transcribe_config(config: AppConfig) -> types.LiveConnectConfig:
    """Build a verified LiveConnectConfig for Gemini 3.5 Transcribe Live."""
    return types.LiveConnectConfig(
        response_modalities=[types.Modality.TEXT],
        input_audio_transcription=types.AudioTranscriptionConfig(
            mode="SMART",
            language_codes=list(config.transcribe_languages),
            custom_vocabulary=list(config.custom_vocabulary),
        ),
    )


class KursorAIAgent:
    """Runs the live bidirectional voice, screen-streaming, and desktop-action loops."""

    def __init__(self, config: AppConfig) -> None:
        if not config.api_key:
            raise ValueError(
                "Missing GEMINI_API_KEY (or GOOGLE_API_KEY). Add it to .env or environment variables."
            )
        self.config = config
        self.client = genai.Client(
            api_key=config.api_key,
            http_options={"api_version": "v1beta"},
        )
        self.audio = AudioDuplex(
            input_rate=config.input_sample_rate,
            output_rate=config.output_sample_rate,
            chunk_ms=config.audio_chunk_ms,
        )
        self.safety = SafetyController(
            confirm_destructive=config.confirm_destructive,
            on_abort=self.audio.clear_playback,
            ptt_hotkey=config.ptt_hotkey,
        )
        self._last_monitor_bounds: tuple[int, int, int, int] = (0, 0, 1920, 1080)
        self._last_monitors: list[MonitorInfo] = []
        self._last_tiles: tuple[MonitorTile, ...] = ()
        self._wake_active_until: float = 0.0
        self._presence_mode: str = config.presence_mode if config.presence_mode in PRESENCE_MODES else "active"
        self.sfx = SoundFXEngine(
            enabled=config.sfx_enabled,
            sfx_volume=config.sfx_volume,
            master_volume=config.master_volume,
            presence_mode=self._presence_mode,
        )
        self.readiness = StartupReadinessTracker(quiet_startup=config.quiet_startup)
        self.readiness.mark_ready("config", True)
        self.readiness.mark_ready("memory", True)
        self.hud: LiveOverlayHUD | None = (
            LiveOverlayHUD(
                on_stop=lambda: self.safety.trigger_abort("HUD Stop clicked"),
                on_prompt=self.submit_prompt,
                on_toggle_pause=self.set_paused,
            )
            if config.enable_hud
            else None
        )
        if self.hud is not None:
            self.safety.gui_confirm_callback = self.hud.request_confirmation
        self.toolkit = DesktopToolkit(
            safety=self.safety,
            client=self.client,
            vision_model=config.vision_model,
            fast_brain_model=config.fast_brain_model,
            get_monitor_bounds=lambda: self._last_monitor_bounds,
            get_monitors=lambda: self._last_monitors or get_all_monitors(),
            get_screen_tiles=lambda: self._last_tiles,
            on_target_flash=lambda x, y: (
                self.hud.trigger_target_flash(x, y) if self.hud is not None else None
            ),
            on_optical_mode=self.set_optical_mode,
            on_presence_mode=self.set_presence_mode,
        )
        self._resumption_handle: str | None = None
        self._active_tasks: set[asyncio.Task[None]] = set()
        self._tool_exec_lock = asyncio.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._ui_prompt_queue: asyncio.Queue[str] | None = None
        self._paused = False

    def set_optical_mode(self, mode: str, reason: str = "user_command") -> None:
        """Honest on-demand optical state transition (Six Eyes / Azure Core)."""
        cleaned = (mode or "standard").strip().lower()
        if cleaned == "awakened":
            self.sfx.play("six_eyes_awaken")
        else:
            self.sfx.play("dismiss")
        if self.hud is not None:
            self.hud.trigger_optical_mode(cleaned, reason=reason)

    def set_presence_mode(self, mode: str) -> None:
        """Switch presence mode to mute speech/SFX or block screen observation cleanly."""
        cleaned = (mode or "active").strip().lower()
        if cleaned not in PRESENCE_MODES:
            return
        self._presence_mode = cleaned
        self.sfx.update_settings({"presence_mode": cleaned})
        if cleaned in MUTED_PRESENCE_MODES:
            self.audio.clear_playback()
        if self.hud is not None:
            self.hud.set_presence_mode(cleaned)
            self.hud.set_status(f"Mode: {cleaned.title()}" if cleaned != "active" else "Listening")
        self._log(f"\n[Presence] Switched mode -> {cleaned}")

    def submit_prompt(self, text: str) -> None:
        """Thread-safe submission of a text prompt from the desktop UI pill."""
        cleaned = text.strip()
        if not cleaned or self._loop is None or self._ui_prompt_queue is None:
            return
        self._loop.call_soon_threadsafe(self._ui_prompt_queue.put_nowait, cleaned)

    def set_paused(self, paused: bool) -> None:
        """Pause or resume mic/screen streaming."""
        self._paused = bool(paused)
        if self._paused:
            self.audio.clear_playback()

    def _log(self, text: str, *, newline: bool = True) -> None:
        print(text, end="\n" if newline else "", flush=True)
        try:
            _LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            if _LOG_PATH.exists() and _LOG_PATH.stat().st_size > 512_000:
                _LOG_PATH.write_text("", encoding="utf-8")
            with _LOG_PATH.open("a", encoding="utf-8") as fh:
                fh.write(text + ("\n" if newline else ""))
        except OSError:
            pass
        if self.hud is not None:
            self.hud.append(text, newline=newline)

    async def run(self) -> None:
        """Run the assistant with automatic session resumption until stopped."""
        self.safety.start_hotkey_listener()
        if self.hud is not None:
            self.hud.start()
        stt_label = (
            "text-only"
            if self.config.text_only
            else (self.config.transcribe_model if self.config.use_transcribe_live else "direct-audio")
        )
        thinking_label = (self.config.thinking_level or "MINIMAL").strip().upper()
        if thinking_label not in _THINKING_MAP:
            thinking_label = "MINIMAL"
        self._log(
            f"[Ready] Brain: {self.config.live_model} | Thinking: {thinking_label} | STT: {stt_label} | "
            f"Screen: {'ON' if self.config.enable_screen else 'OFF'} "
            f"({self.config.screen_fps} FPS) | "
            "Emergency Stop: F9 | Type a prompt anytime + Enter (or 'quit')."
        )
        if thinking_label != "MINIMAL":
            self._log(
                f"[Warning] GEMINI_THINKING_LEVEL={thinking_label} can stall or fail tool calls "
                "on gemini-4-live ('system error'). Set GEMINI_THINKING_LEVEL=MINIMAL in .env / Settings."
            )
        quota_backoff = 2.5
        try:
            while not self.safety.abort_event.is_set():
                try:
                    await self._run_single_session()
                    if self.safety.abort_event.is_set():
                        break
                    quota_backoff = 2.5
                    self._log("\n[Live API] Session ended; reconnecting...")
                    if self.hud is not None and not self._paused:
                        self.hud.set_status("Reconnecting...")
                    await asyncio.sleep(0.4)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    if self.safety.abort_event.is_set():
                        break
                    err_text = str(exc)
                    if _AUTH_ERROR_RE.search(err_text):
                        raise RuntimeError(
                            f"Gemini API authentication failed: {err_text}"
                        ) from exc
                    # Clear potentially stale resumption handle before retrying a failed session.
                    self._resumption_handle = None
                    low = err_text.lower()
                    is_quota = any(
                        tok in low for tok in ("quota", "1011", "429", "resource_exhausted")
                    )
                    delay = quota_backoff if is_quota else 1.0
                    if is_quota:
                        quota_backoff = min(15.0, quota_backoff * 1.6)
                    self._log(f"\n[Session Reconnect ({delay:.1f}s)] {exc}")
                    if self.hud is not None and not self._paused:
                        self.hud.set_status(
                            f"Quota Limit — cooling {int(round(delay))}s"
                            if is_quota
                            else "Reconnecting..."
                        )
                    await asyncio.sleep(delay)
        finally:
            if self.hud is not None and self.safety.abort_event.is_set():
                self.hud.close()
            self.audio.stop()
            self.safety.stop_hotkey_listener()

    async def _run_single_session(self) -> None:
        live_cfg = build_live_config(
            self.config,
            resumption_handle=self._resumption_handle,
        )
        loop = asyncio.get_running_loop()
        self._loop = loop
        self._ui_prompt_queue = asyncio.Queue()
        mic_queue: asyncio.Queue[bytes] | None = None
        if not self.config.text_only:
            mic_queue = self.audio.start(loop)

        try:
            async with self.client.aio.live.connect(
                model=self.config.live_model,
                config=live_cfg,
            ) as session:
                if self.hud is not None and not self._paused:
                    self.hud.set_status("Listening")
                if self.config.enable_screen:
                    frame = await self._send_screen_frame(session, force=True)
                    self._log(
                        f"[Screen] Streaming {len(frame.monitors) or 1} monitor(s) to {self.config.live_model}."
                    )
                tasks = [
                    asyncio.create_task(self._receive_loop(session), name="receive"),
                    asyncio.create_task(self._ui_input_loop(session), name="ui_input"),
                ]
                if sys.stdin is not None and not sys.stdin.closed:
                    tasks.append(
                        asyncio.create_task(self._text_input_loop(session), name="text_input")
                    )
                if mic_queue is not None:
                    mic_coro = (
                        self._transcribe_session_loop(session, mic_queue)
                        if self.config.use_transcribe_live
                        else self._mic_loop(session, mic_queue)
                    )
                    tasks.append(asyncio.create_task(mic_coro, name="mic"))
                if self.config.enable_screen:
                    tasks.append(
                        asyncio.create_task(self._screen_loop(session), name="screen")
                    )

                done, pending = await asyncio.wait(
                    tasks, return_when=asyncio.FIRST_COMPLETED
                )
                for task in pending:
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task
                for task in list(self._active_tasks):
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task
                for task in done:
                    exc = task.exception()
                    if exc and not isinstance(exc, asyncio.CancelledError):
                        raise exc
        finally:
            self.audio.stop()

    def _check_wake_word(self, transcript: str) -> bool:
        """Return True if wake-word mode is inactive, window is open, or phrase matches."""
        if self.config.listen_mode != "wake_word":
            return True
        now = time.monotonic()
        low = transcript.strip().lower()
        phrase = (self.config.wake_word or "hey kursor").strip().lower()
        aliases = {phrase, "hey cursor", "हे कर्सर", "kursor"}
        if any(a and a in low for a in aliases):
            self._wake_active_until = now + 14.0
            return True
        if now <= self._wake_active_until:
            self._wake_active_until = now + 10.0
            return True
        return False

    async def _mic_loop(self, session: Any, mic_queue: asyncio.Queue[bytes]) -> None:
        mime = f"audio/pcm;rate={self.config.input_sample_rate}"
        while not self.safety.abort_event.is_set():
            chunk = await mic_queue.get()
            ptt_blocked = (
                self.config.listen_mode == "push_to_talk"
                and not self.safety.ptt_held.is_set()
            )
            if self._paused or self.audio.is_playing or ptt_blocked:
                await session.send_realtime_input(
                    audio=types.Blob(data=b"\x00" * len(chunk), mime_type=mime)
                )
                continue
            await session.send_realtime_input(
                audio=types.Blob(data=chunk, mime_type=mime)
            )

    async def _transcribe_mic_loop(
        self,
        transcribe_session: Any,
        mic_queue: asyncio.Queue[bytes],
    ) -> None:
        mime = f"audio/pcm;rate={self.config.input_sample_rate}"
        spoke = False
        silent_chunks = 0
        while not self.safety.abort_event.is_set():
            chunk = await mic_queue.get()
            if self._paused or self.audio.is_playing:
                await transcribe_session.send_realtime_input(
                    audio=types.Blob(data=b"\x00" * len(chunk), mime_type=mime)
                )
                spoke = False
                silent_chunks = 0
                continue
            await transcribe_session.send_realtime_input(
                audio=types.Blob(data=chunk, mime_type=mime)
            )
            samples = np.frombuffer(chunk, dtype=np.int16)
            if samples.size:
                rms = float(np.sqrt(np.mean(samples.astype(np.float32) ** 2)))
                if rms >= 320.0:
                    spoke = True
                    silent_chunks = 0
                elif spoke and rms < 220.0:
                    silent_chunks += 1
                    if silent_chunks >= 5:
                        await transcribe_session.send_realtime_input(audio_stream_end=True)
                        spoke = False
                        silent_chunks = 0

    async def _transcribe_receive_loop(
        self,
        transcribe_session: Any,
        main_session: Any,
    ) -> None:
        while not self.safety.abort_event.is_set():
            got_message = False
            should_reconnect = False
            async for message in transcribe_session.receive():
                got_message = True
                if self.safety.abort_event.is_set():
                    return
                if message.go_away:
                    should_reconnect = True
                    break
                content = message.server_content
                if not content:
                    continue
                if (
                    self.hud is not None
                    and content.interim_input_transcription
                    and content.interim_input_transcription.text
                ):
                    self.hud.set_status(
                        f"Hearing: {content.interim_input_transcription.text[:48]}"
                    )
                if content.input_transcription and content.input_transcription.text:
                    transcript = content.input_transcription.text.strip()
                    if transcript:
                        self._log(f"\nYou: {transcript}")
                        if self.hud is not None:
                            self.hud.set_status("Listening (Gemini 4 Live)")
                        self.audio.clear_playback()
                        await self._send_user_prompt(main_session, transcript)
            if should_reconnect or not got_message:
                break

    async def _transcribe_session_loop(
        self,
        main_session: Any,
        mic_queue: asyncio.Queue[bytes],
    ) -> None:
        transcribe_cfg = build_transcribe_config(self.config)
        while not self.safety.abort_event.is_set():
            try:
                async with self.client.aio.live.connect(
                    model=self.config.transcribe_model,
                    config=transcribe_cfg,
                ) as transcribe_session:
                    subtasks = [
                        asyncio.create_task(
                            self._transcribe_mic_loop(transcribe_session, mic_queue),
                            name="stt_mic",
                        ),
                        asyncio.create_task(
                            self._transcribe_receive_loop(transcribe_session, main_session),
                            name="stt_recv",
                        ),
                    ]
                    done, pending = await asyncio.wait(
                        subtasks, return_when=asyncio.FIRST_COMPLETED
                    )
                    for task in pending:
                        task.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await task
                    for task in done:
                        exc = task.exception()
                        if exc and not isinstance(exc, asyncio.CancelledError):
                            raise exc
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if self.safety.abort_event.is_set():
                    break
                self._log(f"\n[Transcribe Reconnect] {exc}")
                await asyncio.sleep(0.5)

    async def _send_screen_frame(self, session: Any, *, force: bool = False) -> Any:
        if self._presence_mode == "privacy":
            return None
        excluded = is_excluded_app_focused(self.config.excluded_apps)
        if excluded:
            if self.hud is not None:
                self.hud.set_status(f"Privacy shield ({excluded})")
            return None
        loop = asyncio.get_running_loop()
        frame = await loop.run_in_executor(
            _CAPTURE_EXECUTOR,
            lambda: capture_screen_jpeg(
                max_dim=self.config.screen_max_dim,
                quality=self.config.jpeg_quality,
            ),
        )
        self._last_monitor_bounds = (frame.left, frame.top, frame.width, frame.height)
        if frame.monitors:
            self._last_monitors = list(frame.monitors)
        if getattr(frame, "tiles", None):
            self._last_tiles = tuple(frame.tiles)

        now = time.monotonic()
        last_t = getattr(self, "_last_frame_time", 0.0)
        last_thumb = getattr(self, "_last_sent_thumb", b"")
        should_send = force or not last_thumb or (now - last_t) >= 2.5

        if not should_send:
            cur_thumb = getattr(frame, "thumb_bytes", b"")
            if cur_thumb and len(cur_thumb) == len(last_thumb):
                a = np.frombuffer(cur_thumb, dtype=np.uint8).astype(np.int16)
                b = np.frombuffer(last_thumb, dtype=np.uint8).astype(np.int16)
                mean_diff = float(np.mean(np.abs(a - b)))
                should_send = mean_diff >= 2.2
            else:
                should_send = frame.jpeg_bytes != getattr(self, "_last_sent_frame", None)

        if should_send:
            await session.send_realtime_input(
                video=types.Blob(data=frame.jpeg_bytes, mime_type="image/jpeg")
            )
            self._last_sent_frame = frame.jpeg_bytes
            self._last_sent_thumb = getattr(frame, "thumb_bytes", b"")
            self._last_frame_time = now
        return frame

    async def _send_user_prompt(self, session: Any, text: str) -> None:
        if self.config.enable_screen:
            last_t = getattr(self, "_last_frame_time", 0.0)
            if (time.monotonic() - last_t) > 0.45:
                await self._send_screen_frame(session, force=True)
        await session.send_realtime_input(text=text)

    async def _screen_loop(self, session: Any) -> None:
        interval = 1.0 / max(0.2, self.config.screen_fps)
        while not self.safety.abort_event.is_set():
            started = time.monotonic()
            if not self._paused:
                try:
                    await self._send_screen_frame(session, force=False)
                except Exception as exc:
                    msg = str(exc).lower()
                    if any(k in msg for k in ("1011", "quota", "closed", "connection", "going away")):
                        raise
                    self._log(f"\n[Screen Capture Error] {exc}")
            elapsed = time.monotonic() - started
            await asyncio.sleep(max(0.0, interval - elapsed))

    async def _ui_input_loop(self, session: Any) -> None:
        if self._ui_prompt_queue is None:
            return
        while not self.safety.abort_event.is_set():
            text = await self._ui_prompt_queue.get()
            if text.lower() in {"quit", "exit", "/stop"}:
                self.safety.trigger_abort("User stopped from UI")
                return
            self._log(f"\nYou: {text}")
            self.audio.clear_playback()
            await self._send_user_prompt(session, text)

    async def _text_input_loop(self, session: Any) -> None:
        loop = asyncio.get_running_loop()
        text_queue: asyncio.Queue[str] = asyncio.Queue()

        def _stdin_reader() -> None:
            while not self.safety.abort_event.is_set():
                try:
                    line = sys.stdin.readline()
                except Exception:
                    break
                if not line:
                    break
                loop.call_soon_threadsafe(text_queue.put_nowait, line)

        threading.Thread(target=_stdin_reader, daemon=True).start()

        while not self.safety.abort_event.is_set():
            line = await text_queue.get()
            text = line.strip()
            if not text:
                continue
            if text.lower() in {"quit", "exit", "/stop"}:
                self.safety.trigger_abort("User typed quit")
                return
            await self._send_user_prompt(session, text)

    async def _execute_tool_calls(self, session: Any, function_calls: list[Any]) -> None:
        async with self._tool_exec_lock:
            responses: list[types.FunctionResponse] = []
            mutated_ui = False
            ui_tools = {
                "open_app",
                "sap_action",
                "fill_form",
                "browser_task",
                "click_at_cursor",
                "click_element",
                "type_in_element",
                "click_screen",
                "press_key",
                "press_hotkey",
                "scroll_screen",
            }
            for call in function_calls:
                if self.hud is not None:
                    self.hud.set_status(f"Running: {call.name}")
                is_deep = call.name == "delegate_heavy_task"
                if is_deep:
                    self.sfx.play("route_deep")
                    if self.hud is not None and self.config.optical_theme != "crimson_cloud":
                        self.hud.trigger_optical_mode("awakened", reason="deep_reasoning")
                else:
                    self.sfx.play("task_start")
                self._log(f"\n[Action] {call.name}({call.args})")
                result = await self.toolkit.dispatch(call.name, dict(call.args or {}))
                self._log(f"[Result] {call.name} -> {result}")
                if is_deep and self.hud is not None and self.config.optical_theme != "crimson_cloud":
                    self.hud.trigger_optical_mode("standard", reason="")
                if result.get("ok"):
                    if call.name not in {"set_optical_mode", "set_presence_mode"}:
                        self.sfx.play("verified_ok")
                else:
                    self.sfx.play("error")
                if result.get("ok") and call.name in ui_tools:
                    mutated_ui = True
                if self.hud is not None and result.get("ok"):
                    if "x" in result and "y" in result:
                        self.hud.trigger_click_ripple(int(result["x"]), int(result["y"]))
                    elif isinstance(result.get("clicked_at"), list) and len(result["clicked_at"]) == 2:
                        self.hud.trigger_click_ripple(
                            int(result["clicked_at"][0]), int(result["clicked_at"][1])
                        )
                responses.append(
                    types.FunctionResponse(
                        id=call.id,
                        name=call.name,
                        response={"result": result},
                    )
                )
            if mutated_ui and self.config.enable_screen and not self.safety.abort_event.is_set():
                with contextlib.suppress(Exception):
                    await asyncio.sleep(0.05)
                    await self._send_screen_frame(session, force=True)
            if self.hud is not None and not self._paused:
                self.hud.set_status("Listening")
            if responses and not self.safety.abort_event.is_set():
                try:
                    await session.send_tool_response(function_responses=responses)
                except Exception as exc:
                    self._log(f"\n[Tool Response Error] {exc}")

    async def _receive_loop(self, session: Any) -> None:
        while not self.safety.abort_event.is_set():
            got_message = False
            should_reconnect = False
            async for message in session.receive():
                got_message = True
                if self.safety.abort_event.is_set():
                    return

                if message.session_resumption_update:
                    handle = getattr(message.session_resumption_update, "new_handle", None)
                    if handle:
                        self._resumption_handle = handle

                if message.go_away:
                    self._log("\n[Live API] Server GoAway received; reconnecting smoothly...")
                    should_reconnect = True
                    break

                content = message.server_content
                if content:
                    if content.interrupted:
                        self.audio.clear_playback()
                    if content.input_transcription and content.input_transcription.text:
                        transcript = content.input_transcription.text.strip()
                        if transcript:
                            if not self._check_wake_word(transcript):
                                if self.hud is not None:
                                    self.hud.set_status(f"Say '{self.config.wake_word}'")
                                continue
                            self._log(f"\nYou: {transcript}")
                            if self.hud is not None:
                                self.hud.set_caption(f"You: {transcript}", role="user")
                    if content.output_transcription and content.output_transcription.text:
                        out_txt = content.output_transcription.text
                        self._log(out_txt, newline=False)
                        if self.hud is not None and out_txt.strip():
                            self.hud.set_caption(out_txt.strip(), role="ai")
                    if not self.config.text_only and content.model_turn:
                        muted_presence = self._presence_mode in MUTED_PRESENCE_MODES
                        for part in content.model_turn.parts:
                            if part.inline_data and part.inline_data.data:
                                if not muted_presence:
                                    if self.hud is not None and not self._paused:
                                        self.hud.set_status("Speaking")
                                    self.audio.play_pcm(part.inline_data.data)
                    if getattr(content, "turn_complete", False) and self.hud is not None and not self._paused:
                        self.hud.set_status("Listening")

                if message.tool_call and message.tool_call.function_calls:
                    task = asyncio.create_task(
                        self._execute_tool_calls(session, list(message.tool_call.function_calls))
                    )
                    self._active_tasks.add(task)
                    task.add_done_callback(self._active_tasks.discard)

            if should_reconnect or not got_message:
                break
