"""Safety controls: emergency kill switch and destructive-action confirmation."""

from __future__ import annotations

import re
import sys
import threading
from typing import Callable

from pynput import keyboard

_DESTRUCTIVE_PATTERNS = [
    re.compile(r"\b(rm|del|erase|rmdir|rd|format|diskpart|cipher)\b", re.IGNORECASE),
    re.compile(r"\bRemove-Item\b", re.IGNORECASE),
    re.compile(r"\b(shutdown|restart-computer|stop-computer)\b", re.IGNORECASE),
    re.compile(r"\b(reg\s+delete|taskkill|Stop-Process)\b", re.IGNORECASE),
    re.compile(r"\b(Set-ExecutionPolicy|Clear-Content|Clear-RecycleBin)\b", re.IGNORECASE),
]


def is_destructive_command(command: str) -> bool:
    """Return True if a shell command matches known destructive patterns."""
    return any(pattern.search(command) for pattern in _DESTRUCTIVE_PATTERNS)


def _match_key_name(key: keyboard.Key | keyboard.KeyCode | None, name: str) -> bool:
    """Return True if a pynput key event matches a configured hotkey name (e.g. 'f8', 'space')."""
    if key is None:
        return False
    target = (name or "f8").strip().lower().split("+")[-1]
    if isinstance(key, keyboard.Key):
        return key.name.lower() == target
    ch = getattr(key, "char", None)
    return bool(ch and ch.lower() == target)


class SafetyController:
    """Coordinates emergency stop (F9), optional Push-to-Talk hotkey, and user confirmations."""

    def __init__(
        self,
        *,
        confirm_destructive: bool = True,
        on_abort: Callable[[], None] | None = None,
        ptt_hotkey: str = "f8",
        gui_confirm_callback: Callable[[str], bool] | None = None,
    ) -> None:
        self.confirm_destructive = confirm_destructive
        self.on_abort = on_abort
        self.ptt_hotkey = (ptt_hotkey or "f8").strip().lower()
        self.gui_confirm_callback = gui_confirm_callback
        self.abort_event = threading.Event()
        self.ptt_held = threading.Event()
        self._listener: keyboard.Listener | None = None

    def start_hotkey_listener(self) -> None:
        """Start background listener for dedicated F9 emergency stop and Push-to-Talk key."""
        if self._listener is not None:
            return

        def on_press(key: keyboard.Key | keyboard.KeyCode | None) -> None:
            if key == keyboard.Key.f9:
                self.trigger_abort("F9 pressed")
                return
            if _match_key_name(key, self.ptt_hotkey):
                self.ptt_held.set()

        def on_release(key: keyboard.Key | keyboard.KeyCode | None) -> None:
            if _match_key_name(key, self.ptt_hotkey):
                self.ptt_held.clear()

        self._listener = keyboard.Listener(
            on_press=on_press,
            on_release=on_release,
            daemon=True,
        )
        self._listener.start()

    def stop_hotkey_listener(self) -> None:
        """Stop the global hotkey listener if running."""
        self.ptt_held.clear()
        if self._listener is not None:
            self._listener.stop()
            self._listener = None

    def trigger_abort(self, reason: str = "User requested stop") -> None:
        """Flag emergency abort and invoke optional callback."""
        if not self.abort_event.is_set():
            print(f"\n[SAFETY STOP] {reason}. Halting active actions.")
        self.abort_event.set()
        if self.on_abort is not None:
            self.on_abort()

    def reset_abort(self) -> None:
        """Clear abort flag when starting a fresh session or after recovery."""
        self.abort_event.clear()

    def confirm_action(self, summary: str) -> bool:
        """Prompt via GUI approval dialog (windowless) or console before destructive actions."""
        if self.abort_event.is_set():
            return False
        if not self.confirm_destructive:
            return True
        if self.gui_confirm_callback is not None:
            try:
                return bool(self.gui_confirm_callback(summary))
            except Exception:
                return False
        if sys.stdin is None or getattr(sys.stdin, "closed", True):
            return False
        try:
            reply = input(f"\n[SAFETY CONFIRM] Allow: {summary}? [y/N]: ").strip().lower()
        except (EOFError, RuntimeError):
            return False
        return reply in {"y", "yes"}
