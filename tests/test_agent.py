"""Unit tests for the Gemini 4 Live desktop assistant."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from google.genai import types

import win32_input
from agent import KursorAIAgent, build_live_config, build_transcribe_config
from config import AppConfig
from desktop_tools import (
    DesktopToolkit,
    find_windows_shortcut,
    get_live_tool_declarations,
    norm_to_pixel,
    parse_box_2d_center,
)
from main import parse_args
from safety import SafetyController, is_destructive_command
from screen_audio import AudioDuplex, MonitorInfo
from ui_hud import LiveOverlayHUD


@pytest.fixture(autouse=True)
def _isolate_agent_log(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    import agent as agent_mod

    monkeypatch.setattr(agent_mod, "_LOG_PATH", tmp_path / "kursor.log")


class _FakeInputBackend:
    def __init__(
        self,
        *,
        cursor_blocked: bool = False,
        protected_point: bool = False,
        protected_fg: bool = False,
    ) -> None:
        self.cursor_blocked = cursor_blocked
        self.protected_point = protected_point
        self.protected_fg = protected_fg
        self.clicks: list[tuple[int, int, str, int]] = []
        self.moves: list[tuple[int, int]] = []
        self.drags: list[tuple[int, int, int, int, str]] = []
        self.scrolls: list[tuple[str, int]] = []
        self.keys: list[tuple[str, int]] = []
        self.hotkeys: list[list[str]] = []
        self.typed: list[tuple[str, bool]] = []

    def get_window_at(self, _px: int, _py: int) -> tuple[int, int, str]:
        if self.protected_point:
            return (999, 1234, "Gemini 4 Live")
        return (100, 5678, "Notepad")

    def get_foreground_window_info(self) -> tuple[int, int, str]:
        if self.protected_fg:
            return (999, 1234, "Gemini 4 Live")
        return (100, 5678, "Notepad")

    def is_protected_window(self, _hwnd: int, _pid: int, title: str) -> bool:
        return title == "Gemini 4 Live"

    def get_cursor_pos(self) -> tuple[int, int]:
        return (1234, 567)

    def move_cursor(self, px: int, py: int) -> str | None:
        if self.cursor_blocked:
            return "Cursor stayed at (100, 100); foreground window may be running as Administrator."
        self.moves.append((px, py))
        return None

    def mouse_click(self, px: int, py: int, *, button: str = "left", clicks: int = 1) -> str | None:
        if self.cursor_blocked:
            return "Cursor stayed at (100, 100); foreground window may be running as Administrator."
        self.clicks.append((px, py, button, clicks))
        return None

    def mouse_drag(
        self, sx: int, sy: int, ex: int, ey: int, *, button: str = "left"
    ) -> str | None:
        if self.cursor_blocked:
            return "Blocked"
        self.drags.append((sx, sy, ex, ey, button))
        return None

    def mouse_scroll(self, direction: str, ticks: int = 5) -> None:
        self.scrolls.append((direction, ticks))

    def press_key(self, key: str, presses: int = 1) -> None:
        self.keys.append((key, presses))

    def press_hotkey(self, keys: list[str]) -> None:
        self.hotkeys.append(list(keys))

    def type_unicode_text(self, text: str, *, press_enter: bool = False) -> None:
        self.typed.append((text, press_enter))


def test_norm_to_pixel_clamps_and_scales_multimonitor() -> None:
    assert norm_to_pixel(0, 0, 1920, 1080) == (0, 0)
    assert norm_to_pixel(500, 500, 1920, 1080) == (960, 540)
    assert norm_to_pixel(1000, 1000, 1920, 1080) == (1919, 1079)
    assert norm_to_pixel(-25, 1500, 1920, 1080) == (0, 1079)
    assert norm_to_pixel(500, 500, 1366, 768, left=1920, top=0) == (2603, 384)


def test_parse_box_2d_center() -> None:
    assert parse_box_2d_center('{"box_2d": [200, 400, 400, 600]}') == (500.0, 300.0)
    assert parse_box_2d_center('[{"box_2d": [330, 219, 444, 344]}]') == (281.5, 387.0)
    assert parse_box_2d_center("{}") is None
    assert parse_box_2d_center("not-json") is None


def test_win32_input_resolve_vk_and_virtual_coords() -> None:
    assert win32_input.resolve_vk("enter") == (0x0D, False)
    assert win32_input.resolve_vk("ctrl") == (0x11, False)
    with patch("win32_input.user32.GetSystemMetrics", side_effect=[0, 0, 3286, 1080]):
        nx, ny = win32_input._to_virtual_desk_coords(0, 0)
        assert (nx, ny) == (0, 0)


def test_win32_input_send_inputs_mocked() -> None:
    sent_batches: list[int] = []
    with patch("win32_input._send_inputs", side_effect=lambda batch: sent_batches.append(len(batch))), patch(
        "win32_input.user32.SetCursorPos"
    ), patch("win32_input.get_cursor_pos", return_value=(500, 500)):
        assert win32_input.mouse_click(500, 500) is None
        win32_input.press_hotkey(["ctrl", "c"])
        win32_input.type_unicode_text("Hi\n", press_enter=True)
    assert len(sent_batches) >= 4


def test_is_destructive_command_detects_risky_commands() -> None:
    assert is_destructive_command("Remove-Item -Recurse C:\\temp") is True
    assert is_destructive_command("del /f secret.txt") is True
    assert is_destructive_command("taskkill /IM notepad.exe /F") is True
    assert is_destructive_command("Get-Process | Select-Object -First 5") is False


def test_build_live_config_gemini_4_live_defaults() -> None:
    cfg = AppConfig(api_key="test-key")
    assert cfg.screen_fps == 10.0
    assert cfg.thinking_level == "MINIMAL"
    assert cfg.screen_max_dim == 1024
    live_cfg = build_live_config(cfg)
    assert live_cfg.response_modalities == [types.Modality.AUDIO]
    assert live_cfg.thinking_config is None
    assert live_cfg.media_resolution == types.MediaResolution.MEDIA_RESOLUTION_HIGH
    assert live_cfg.proactivity is not None
    assert live_cfg.proactivity.proactive_audio is True
    assert live_cfg.proactivity.proactive_video is False
    assert live_cfg.tools is not None
    decls = live_cfg.tools[0].function_declarations
    assert decls is not None
    assert all(d.behavior == types.Behavior.NON_BLOCKING for d in decls)


def test_build_live_config_low_thinking_sets_thinking_config() -> None:
    cfg = AppConfig(api_key="test-key", thinking_level="LOW", proactive_video=True)
    live_cfg = build_live_config(cfg, resumption_handle="abc-123")
    assert live_cfg.thinking_config is not None
    assert live_cfg.thinking_config.thinking_level == types.ThinkingLevel.LOW
    assert live_cfg.proactivity is not None
    assert live_cfg.proactivity.proactive_video is True
    assert live_cfg.session_resumption is not None
    assert live_cfg.session_resumption.handle == "abc-123"


def test_agent_requires_api_key() -> None:
    cfg = AppConfig(api_key="")
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        KursorAIAgent(cfg)


def test_toolkit_dispatch_click_and_safety_abort() -> None:
    safety = SafetyController(confirm_destructive=True)
    backend = _FakeInputBackend()
    toolkit = DesktopToolkit(
        safety=safety,
        input_backend=backend,
        get_monitors=lambda: [
            MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True)
        ],
    )

    res = asyncio.run(toolkit.dispatch("click_screen", {"x_norm": 500, "y_norm": 250}))
    assert res["ok"] is True
    assert res["x"] == 960
    assert res["y"] == 270
    assert backend.clicks == [(960, 270, "left", 1)]

    safety.trigger_abort("test")
    aborted = asyncio.run(toolkit.dispatch("get_active_window", {}))
    assert aborted["ok"] is False
    assert "Aborted" in aborted["error"]


def test_toolkit_click_element_and_type_in_element() -> None:
    safety = SafetyController(confirm_destructive=False)
    backend = _FakeInputBackend()
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(
        text='[{"box_2d": [200, 400, 400, 600]}]'
    )
    toolkit = DesktopToolkit(
        safety=safety,
        client=mock_client,
        input_backend=backend,
        get_monitors=lambda: [
            MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True)
        ],
    )
    fake_raw = SimpleNamespace(
        jpeg_bytes=b"jpg",
        width=1920,
        height=1080,
        left=0,
        top=0,
        monitors=(MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True),),
    )
    with patch("desktop_tools.capture_raw_monitor_jpeg", return_value=fake_raw):
        res = asyncio.run(
            toolkit.dispatch(
                "type_in_element",
                {"target": "Search bar", "text": "hello", "monitor": 1, "press_enter": True},
            )
        )
    assert res["ok"] is True
    assert res["clicked_at"] == [960, 324]
    assert backend.clicks == [(960, 324, "left", 1)]
    assert backend.typed == [("hello", True)]


def test_toolkit_detects_uipi_blocked_cursor() -> None:
    safety = SafetyController(confirm_destructive=False)
    backend = _FakeInputBackend(cursor_blocked=True)
    toolkit = DesktopToolkit(
        safety=safety,
        input_backend=backend,
        get_monitors=lambda: [
            MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True)
        ],
    )
    res = asyncio.run(toolkit.dispatch("click_screen", {"x_norm": 500, "y_norm": 500}))
    assert res["ok"] is False
    assert "Administrator" in res["error"]


def test_toolkit_blocks_destructive_powershell_when_declined() -> None:
    safety = SafetyController(confirm_destructive=True)
    toolkit = DesktopToolkit(safety=safety, input_backend=_FakeInputBackend())
    with patch("builtins.input", return_value="n"):
        res = asyncio.run(
            toolkit.dispatch("run_powershell", {"command": "Remove-Item foo.txt"})
        )
    assert res["ok"] is False
    assert "safety policy" in res["error"]


def test_visual_computer_task_fallback_loop() -> None:
    safety = SafetyController(confirm_destructive=False)
    mock_client = MagicMock()
    step1 = SimpleNamespace(
        type="function_call",
        id="call-1",
        name="click_at",
        arguments={"x": 500, "y": 500},
    )
    mock_client.interactions.create.side_effect = [
        SimpleNamespace(id="ix-1", steps=[step1], output_text=""),
        SimpleNamespace(id="ix-2", steps=[], output_text="Clicked target."),
    ]
    backend = _FakeInputBackend()
    toolkit = DesktopToolkit(
        safety=safety,
        client=mock_client,
        vision_model="gemini-4-hydrogen",
        input_backend=backend,
        get_monitors=lambda: [
            MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True)
        ],
    )

    fake_frame = SimpleNamespace(jpeg_bytes=b"jpegdata", width=1920, height=1080)
    with patch("desktop_tools.capture_screen_jpeg", return_value=fake_frame):
        res = asyncio.run(
            toolkit.dispatch("visual_computer_task", {"goal": "Click the center button"})
        )

    assert res["ok"] is True
    assert res["summary"] == "Clicked target."
    assert len(res["actions_taken"]) == 1
    assert backend.clicks == [(960, 540, "left", 1)]


def test_tool_declarations_include_expected_names() -> None:
    tools = get_live_tool_declarations()
    names = {d.name for d in tools[0].function_declarations or []}
    assert {
        "open_app",
        "sap_action",
        "fill_form",
        "browser_task",
        "delegate_heavy_task",
        "click_at_cursor",
        "close_app",
        "click_element",
        "type_in_element",
        "run_powershell",
        "press_hotkey",
        "press_key",
        "type_text",
        "click_screen",
        "move_mouse",
        "drag_mouse",
        "scroll_screen",
        "get_active_window",
        "visual_computer_task",
    } <= names


def test_self_window_shield_blocks_self_click_and_alt_f4() -> None:
    import os

    assert win32_input.is_protected_window(1, os.getpid(), "python") is True
    assert win32_input.is_protected_window(1, 999999, "Gemini 4 Live") is True
    assert win32_input.is_protected_window(1, 999999, "Task Manager") is False

    safety = SafetyController(confirm_destructive=False)
    shield_backend = _FakeInputBackend(protected_point=True, protected_fg=True)
    toolkit = DesktopToolkit(
        safety=safety,
        input_backend=shield_backend,
        get_monitors=lambda: [
            MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True)
        ],
    )
    click_res = asyncio.run(toolkit.dispatch("click_screen", {"x_norm": 500, "y_norm": 500}))
    assert click_res["ok"] is False
    assert "own window" in click_res["error"]

    hotkey_res = asyncio.run(toolkit.dispatch("press_hotkey", {"keys": ["alt", "f4"]}))
    assert hotkey_res["ok"] is False
    assert "own window" in hotkey_res["error"]
    assert shield_backend.clicks == []
    assert shield_backend.hotkeys == []


def test_close_app_targets_task_manager_and_protects_self() -> None:
    safety = SafetyController(confirm_destructive=False)
    toolkit = DesktopToolkit(safety=safety, input_backend=_FakeInputBackend())

    refuse = asyncio.run(toolkit.dispatch("close_app", {"target": "Gemini 4 Live"}))
    assert refuse["ok"] is False
    assert "protected" in refuse["error"]

    with patch(
        "desktop_tools.subprocess.run",
        return_value=SimpleNamespace(returncode=0, stdout="CLOSED:Taskmgr:4321", stderr=""),
    ) as mock_run:
        res = asyncio.run(toolkit.dispatch("close_app", {"target": "Task Manager"}))
    assert res["ok"] is True
    assert res["closed"] == "Taskmgr:4321"
    assert "Taskmgr" in mock_run.call_args.args[0][-1]


def test_mouse_move_drag_type_and_press_key() -> None:
    safety = SafetyController(confirm_destructive=False)
    backend = _FakeInputBackend()
    toolkit = DesktopToolkit(
        safety=safety,
        input_backend=backend,
        get_monitors=lambda: [
            MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True)
        ],
    )
    move_res = asyncio.run(toolkit.dispatch("move_mouse", {"x_norm": 250, "y_norm": 500}))
    drag_res = asyncio.run(
        toolkit.dispatch(
            "drag_mouse",
            {"start_x_norm": 100, "start_y_norm": 100, "end_x_norm": 500, "end_y_norm": 500},
        )
    )
    key_res = asyncio.run(toolkit.dispatch("press_key", {"key": "Enter", "presses": 2}))
    type_res = asyncio.run(toolkit.dispatch("type_text", {"text": "नमस्ते", "press_enter": True}))
    hotkey_res = asyncio.run(toolkit.dispatch("press_hotkey", {"keys": ["ctrl", "t"]}))

    assert move_res == {"ok": True, "monitor": 1, "x": 480, "y": 540}
    assert drag_res["ok"] is True
    assert drag_res["start"] == [192, 108]
    assert drag_res["end"] == [960, 540]
    assert backend.drags == [(192, 108, 960, 540, "left")]
    assert key_res == {"ok": True, "key": "enter", "presses": 2}
    assert backend.keys == [("enter", 2)]
    assert backend.typed == [("नमस्ते", True)]
    assert type_res["ok"] is True
    assert hotkey_res == {"ok": True, "keys": ["ctrl", "t"]}
    assert backend.hotkeys == [["ctrl", "t"]]


def test_cli_parse_args() -> None:
    args = parse_args(
        [
            "--text-only",
            "--no-screen",
            "--no-gui",
            "--no-cursor-skin",
            "--proactive-video",
            "--stt",
            "--fps",
            "2.0",
            "--thinking",
            "HIGH",
        ]
    )
    assert args.text_only is True
    assert args.no_screen is True
    assert args.no_gui is True
    assert args.no_cursor_skin is True
    assert args.proactive_video is True
    assert args.stt is True
    assert args.fps == 2.0
    assert args.thinking == "HIGH"


def test_cursor_skin_assets_and_hud_bridge(tmp_path) -> None:
    from cursor_skin import render_kursor_logo, render_kursor_cursor_image, write_cur_file

    cur_img = render_kursor_cursor_image(40)
    logo_img = render_kursor_logo(64)
    assert cur_img.size == (40, 40)
    assert logo_img.size == (64, 64)
    cur_file = write_cur_file(cur_img, tmp_path / "test.cur", hotspot=(6, 6))
    data = cur_file.read_bytes()
    assert data[:6] == b"\x00\x00\x02\x00\x01\x00"  # valid Windows .cur header

    hud = LiveOverlayHUD()
    hud.set_status("Running: click_element")
    hud.append("Test line")
    hud.trigger_click_ripple(500, 300)
    events = hud.drain_events()
    assert events == [
        ("status", "Running: click_element"),
        ("append", "Test line\n"),
        ("ripple", (500, 300)),
    ]


def test_open_app_deduplicates_rapid_repeat_calls() -> None:
    safety = SafetyController(confirm_destructive=False)
    toolkit = DesktopToolkit(safety=safety, input_backend=_FakeInputBackend())
    with patch("desktop_tools.shutil.which", return_value="C:\\Windows\\System32\\notepad.exe"), patch(
        "desktop_tools.os.startfile", create=True
    ) as mock_start, patch("desktop_tools.time.sleep"):
        r1 = asyncio.run(toolkit.dispatch("open_app", {"target": "Notepad"}))
        r2 = asyncio.run(toolkit.dispatch("open_app", {"target": "notepad"}))
        r3 = asyncio.run(toolkit.dispatch("open_app", {"target": "Notepad"}))
    assert r1["ok"] is True
    assert r2.get("deduplicated") is True
    assert r3.get("deduplicated") is True
    assert mock_start.call_count == 1


def test_build_transcribe_config_uses_smart_mode_and_vocab() -> None:
    cfg = AppConfig(api_key="test-key")
    stt_cfg = build_transcribe_config(cfg)
    assert stt_cfg.response_modalities == [types.Modality.TEXT]
    assert stt_cfg.input_audio_transcription is not None
    assert stt_cfg.input_audio_transcription.mode == types.AudioTranscriptionConfigMode.SMART
    assert stt_cfg.input_audio_transcription.language_codes == ["hi-IN", "en-IN"]
    assert "SAP Logon" in (stt_cfg.input_audio_transcription.custom_vocabulary or [])


def test_transcribe_receive_loop_forwards_final_text_to_main_session() -> None:
    cfg = AppConfig(api_key="test-key", enable_hud=False, enable_screen=True)
    agent = KursorAIAgent(cfg)

    msg1 = SimpleNamespace(
        go_away=None,
        server_content=SimpleNamespace(
            interim_input_transcription=SimpleNamespace(text="SAP"),
            input_transcription=SimpleNamespace(text="SAP Logon kholo."),
        ),
    )
    msg2 = SimpleNamespace(go_away=True, server_content=None)

    class FakeTranscribeSession:
        async def receive(self):
            yield msg1
            yield msg2

    class FakeMainSession:
        def __init__(self) -> None:
            self.sent_texts: list[str] = []
            self.sent_videos: int = 0

        async def send_realtime_input(self, **kwargs) -> None:
            if "video" in kwargs:
                self.sent_videos += 1
            if "text" in kwargs:
                self.sent_texts.append(kwargs["text"])

    main_session = FakeMainSession()
    fake_frame = SimpleNamespace(
        jpeg_bytes=b"img", width=1920, height=1080, left=0, top=0, monitors=()
    )
    with patch("agent.capture_screen_jpeg", return_value=fake_frame):
        asyncio.run(agent._transcribe_receive_loop(FakeTranscribeSession(), main_session))
    assert main_session.sent_videos == 1
    assert main_session.sent_texts == ["SAP Logon kholo."]


def test_audio_duplex_prebuffer_and_alignment() -> None:
    audio = AudioDuplex(output_rate=24000, echo_tail_sec=0.05)
    audio.play_pcm(b"\x01\x02\x03")
    assert audio.is_playing is True
    assert audio.drain_pcm(4) == b"\x01\x02\x00\x00"
    audio.play_pcm(b"\x04\x05\x06")
    assert audio.drain_pcm(4) == b"\x03\x04\x05\x06"
    audio.clear_playback()
    assert audio.is_playing is False
    assert audio.drain_pcm(4) == b"\x00\x00\x00\x00"


def test_find_windows_shortcut_matches_sap_logon(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    programs = tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "SAP Front End"
    programs.mkdir(parents=True)
    lnk = programs / "SAP Logon.lnk"
    lnk.write_bytes(b"")
    monkeypatch.setenv("ProgramData", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "missing"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "missing2"))
    assert find_windows_shortcut("SAP Logon") == str(lnk)
    assert find_windows_shortcut("sap") == str(lnk)


def test_click_screen_routes_to_requested_monitor() -> None:
    safety = SafetyController(confirm_destructive=False)
    backend = _FakeInputBackend()
    mons = [
        MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True),
        MonitorInfo(index=2, left=1920, top=0, width=1366, height=768, is_primary=False),
    ]
    toolkit = DesktopToolkit(
        safety=safety,
        input_backend=backend,
        get_monitors=lambda: mons,
    )
    res = asyncio.run(toolkit.dispatch("click_screen", {"x_norm": 500, "y_norm": 500, "monitor": 2}))
    assert res["ok"] is True
    assert res["monitor"] == 2
    assert res["x"] == 2603
    assert res["y"] == 384
    assert backend.clicks == [(2603, 384, "left", 1)]


def test_open_app_resolves_alias_and_reports_failure() -> None:
    safety = SafetyController(confirm_destructive=False)
    toolkit = DesktopToolkit(safety=safety, input_backend=_FakeInputBackend())
    with patch("desktop_tools.shutil.which", return_value="C:\\Windows\\System32\\notepad.exe"), patch(
        "desktop_tools.os.startfile", create=True
    ) as mock_start:
        res = asyncio.run(toolkit.dispatch("open_app", {"target": "Notepad"}))
    assert res["ok"] is True
    mock_start.assert_called_once_with("C:\\Windows\\System32\\notepad.exe")

    with patch("desktop_tools.shutil.which", return_value=None), patch(
        "desktop_tools.find_windows_shortcut", return_value=None
    ), patch(
        "desktop_tools.os.startfile", side_effect=OSError("not found"), create=True
    ), patch(
        "desktop_tools.subprocess.run",
        return_value=SimpleNamespace(returncode=1, stderr="Start-Process failed"),
    ):
        fail_res = asyncio.run(toolkit.dispatch("open_app", {"target": "NonExistentAppXYZ"}))
    assert fail_res["ok"] is False
    assert "Start-Process failed" in fail_res["error"]


def test_placeholder_api_key_treated_as_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "your_gemini_api_key_here")
    cfg = AppConfig.from_env()
    assert cfg.api_key == ""


def test_receive_loop_persists_across_multiple_turns() -> None:
    cfg = AppConfig(api_key="test-key", text_only=True)
    agent = KursorAIAgent(cfg)

    msg1 = SimpleNamespace(
        session_resumption_update=None,
        go_away=None,
        server_content=SimpleNamespace(
            interrupted=False,
            input_transcription=None,
            output_transcription=SimpleNamespace(text="Turn 1 "),
            model_turn=None,
        ),
        tool_call=None,
    )
    msg2 = SimpleNamespace(
        session_resumption_update=None,
        go_away=None,
        server_content=SimpleNamespace(
            interrupted=False,
            input_transcription=None,
            output_transcription=SimpleNamespace(text="Turn 2"),
            model_turn=None,
        ),
        tool_call=None,
    )
    msg3 = SimpleNamespace(
        session_resumption_update=None,
        go_away=True,
        server_content=None,
        tool_call=None,
    )

    turns = [[msg1], [msg2], [msg3]]

    class FakeSession:
        def __init__(self) -> None:
            self.calls = 0

        async def receive(self):
            batch = turns[self.calls]
            self.calls += 1
            for item in batch:
                yield item

    fake = FakeSession()
    asyncio.run(agent._receive_loop(fake))
    assert fake.calls == 3


def test_cursor_skin_restore_clears_marker_and_handles_force(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    import cursor_skin

    marker = tmp_path / ".cursor_active"
    cur_file = tmp_path / "kursor_cursor_v2.cur"
    ico_file = tmp_path / "kursor_app.ico"
    png_file = tmp_path / "kursor_logo.png"
    cur_file.write_bytes(b"cur")
    monkeypatch.setattr(cursor_skin, "CURSOR_MARKER_PATH", marker)
    monkeypatch.setattr(cursor_skin, "ensure_kursor_assets", lambda force=False: (cur_file, ico_file, png_file))

    spi_calls: list[tuple[int, int, object, int]] = []
    fake_user32 = MagicMock()
    fake_user32.LoadCursorFromFileW.return_value = 101
    fake_user32.CopyIcon.return_value = 102
    fake_user32.SetSystemCursor.return_value = True
    fake_user32.SystemParametersInfoW.side_effect = lambda a, b, c, d: spi_calls.append((a, b, c, d)) or True
    monkeypatch.setattr(cursor_skin, "_user32", fake_user32)

    mgr = cursor_skin.CursorSkinManager()
    assert mgr.activate(watch_exit=False) is True
    assert marker.exists() is True

    # Even if a separate instance or stale state resets _active, force=True restores & cleans marker.
    mgr._active = False
    mgr.restore(force=True)
    assert marker.exists() is False
    assert spi_calls == [(cursor_skin._SPI_SETCURSORS, 0, None, cursor_skin._SPIF_SENDCHANGE)]


def test_safety_ignores_esc_and_handles_missing_stdin(monkeypatch: pytest.MonkeyPatch) -> None:
    from pynput import keyboard

    captured = {}

    class FakeListener:
        def __init__(self, on_press=None, on_release=None, daemon=True) -> None:
            captured["on_press"] = on_press
            captured["on_release"] = on_release

        def start(self) -> None:
            pass

        def stop(self) -> None:
            pass

    monkeypatch.setattr("safety.keyboard.Listener", FakeListener)
    safety = SafetyController(confirm_destructive=True)
    safety.start_hotkey_listener()

    captured["on_press"](keyboard.Key.esc)
    captured["on_press"](keyboard.Key.esc)
    assert safety.abort_event.is_set() is False

    monkeypatch.setattr("safety.sys.stdin", None)
    assert safety.confirm_action("Remove-Item foo") is False

    captured["on_press"](keyboard.Key.f9)
    assert safety.abort_event.is_set() is True


def test_audio_duplex_start_stops_prior_streams(monkeypatch: pytest.MonkeyPatch) -> None:
    created: list[MagicMock] = []

    def _make_stream(**_kwargs):
        s = MagicMock()
        created.append(s)
        return s

    monkeypatch.setattr("screen_audio.sd.RawInputStream", _make_stream)
    monkeypatch.setattr("screen_audio.sd.RawOutputStream", _make_stream)

    audio = AudioDuplex()
    loop = asyncio.new_event_loop()
    try:
        audio.start(loop)
        audio.start(loop)
    finally:
        audio.stop()
        loop.close()

    # First two streams were explicitly stopped/closed before opening the next pair,
    # and all four are stopped cleanly at teardown.
    assert len(created) == 4
    assert all(s.stop.call_count >= 1 and s.close.call_count >= 1 for s in created)


def test_startup_spiral_trajectory_starts_and_lands_exact() -> None:
    from ui_hud import compute_spiral_cursor_pos

    start = (960.0, 540.0)
    end = (2600.0, 320.0)
    assert compute_spiral_cursor_pos(start, end, 0.0) == start
    assert compute_spiral_cursor_pos(start, end, 1.0) == end
    mid_points = [compute_spiral_cursor_pos(start, end, i / 60.0) for i in range(1, 60)]
    # Spiral fans outward around the center path before converging onto the cursor
    assert any(pt[1] < min(start[1], end[1]) - 30.0 for pt in mid_points)
    assert any(pt[1] > max(start[1], end[1]) + 30.0 for pt in mid_points)


def test_cartoon_spring_cursor_steers_and_bounces() -> None:
    from ui_hud import CartoonSpringCursor

    spring = CartoonSpringCursor(initial_angle=0.0)
    # Moving steeply downward (+Y) steers heading toward +94 deg and stretches forward
    ang, sx, sy = 0.0, 1.0, 1.0
    for _ in range(12):
        ang, sx, sy = spring.step(0.0, 28.0, 0.016)
    assert 60.0 <= ang <= 135.0
    assert sx > 1.02
    assert sy < 0.99

    spring.impulse(angle_kick=-200.0, squash_kick=-0.30)
    ang2, sx2, sy2 = spring.step(0.0, 0.0, 0.016)
    assert sx2 < 1.0 or sy2 != 1.0
    assert ang2 != ang


def test_ensure_venv_python_keeps_pythonw_without_console(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    import main as main_mod

    scripts = tmp_path / ".venv" / "Scripts"
    scripts.mkdir(parents=True)
    py = scripts / "python.exe"
    pyw = scripts / "pythonw.exe"
    py.write_bytes(b"")
    pyw.write_bytes(b"")
    fake_main_file = tmp_path / "main.py"
    fake_main_file.write_text("", encoding="utf-8")

    monkeypatch.setattr(main_mod, "__file__", str(fake_main_file))
    monkeypatch.setattr(main_mod.sys, "executable", str(pyw))
    with patch("main.subprocess.call") as mock_call:
        main_mod._ensure_venv_python()
    mock_call.assert_not_called()


def test_browser_task_focuses_existing_and_opens_new_tab() -> None:
    safety = SafetyController(confirm_destructive=False)
    backend = _FakeInputBackend()
    toolkit = DesktopToolkit(safety=safety, input_backend=backend)
    with patch("desktop_tools._focus_existing_window", return_value=(True, "Google Chrome")) as mock_focus, patch.object(
        toolkit, "_open_app"
    ) as mock_open:
        res = asyncio.run(
            toolkit.dispatch(
                "browser_task",
                {"action": "new_tab_search", "query_or_url": "anti-gravity", "browser": "chrome"},
            )
        )
    assert res["ok"] is True
    assert res["opened_new_window"] is False
    mock_focus.assert_called_once_with("chrome")
    mock_open.assert_not_called()
    assert backend.hotkeys == [["ctrl", "t"]]
    assert backend.typed == [("anti-gravity", True)]


def test_delegate_heavy_task_uses_hydrogen_with_flash_fallback(tmp_path) -> None:
    safety = SafetyController(confirm_destructive=False)
    backend = _FakeInputBackend()
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [
        RuntimeError("busy"),
        SimpleNamespace(text="print('hello from 3.8 flash')"),
    ]
    toolkit = DesktopToolkit(
        safety=safety,
        client=mock_client,
        vision_model="gemini-4-hydrogen",
        fast_brain_model="gemini-3.8-flash",
        input_backend=backend,
    )
    out_script = tmp_path / "demo.py"
    res = asyncio.run(
        toolkit.dispatch(
            "delegate_heavy_task",
            {
                "task": "Write hello script",
                "preferred_model": "gemini-4-hydrogen",
                "paste_into_active_window": True,
                "save_path": str(out_script),
            },
        )
    )
    assert res["ok"] is True
    assert res["model_used"] == "gemini-3.8-flash"
    assert res["pasted"] is True
    assert out_script.read_text(encoding="utf-8") == "print('hello from 3.8 flash')"
    assert backend.typed == [("print('hello from 3.8 flash')", False)]


def test_screen_frame_skips_redundant_static_frames() -> None:
    cfg = AppConfig(api_key="test-key", text_only=True, enable_hud=False)
    agent = KursorAIAgent(cfg)

    sent_videos: list[bytes] = []

    class FakeSession:
        async def send_realtime_input(self, **kwargs) -> None:
            if "video" in kwargs:
                sent_videos.append(kwargs["video"].data)

    static_thumb = bytes([100] * 1024)
    shifted_thumb = bytes([140] * 1024)
    f1 = SimpleNamespace(jpeg_bytes=b"img1", width=1920, height=1080, left=0, top=0, monitors=(), thumb_bytes=static_thumb)
    f2 = SimpleNamespace(jpeg_bytes=b"img2", width=1920, height=1080, left=0, top=0, monitors=(), thumb_bytes=static_thumb)
    f3 = SimpleNamespace(jpeg_bytes=b"img3", width=1920, height=1080, left=0, top=0, monitors=(), thumb_bytes=shifted_thumb)

    session = FakeSession()
    with patch("agent.capture_screen_jpeg", side_effect=[f1, f2, f3]):
        asyncio.run(agent._send_screen_frame(session, force=False))
        asyncio.run(agent._send_screen_frame(session, force=False))
        asyncio.run(agent._send_screen_frame(session, force=False))
    assert sent_videos == [b"img1", b"img3"]


def test_click_element_instant_coords_and_clear_first() -> None:
    safety = SafetyController(confirm_destructive=False)
    backend = _FakeInputBackend()
    mock_client = MagicMock()
    toolkit = DesktopToolkit(
        safety=safety,
        client=mock_client,
        input_backend=backend,
        get_monitors=lambda: [
            MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True)
        ],
    )
    res = asyncio.run(
        toolkit.dispatch(
            "type_in_element",
            {
                "target": "User field",
                "text": "DemoUser123!",
                "monitor": 1,
                "x_norm": 500,
                "y_norm": 500,
                "clear_first": True,
                "press_enter": True,
            },
        )
    )
    assert res["ok"] is True
    assert backend.clicks == [(960, 540, "left", 1)]
    assert backend.hotkeys == [["ctrl", "a"]]
    assert backend.keys == [("backspace", 1)]
    assert backend.typed == [("DemoUser123!", True)]
    mock_client.models.generate_content.assert_not_called()


def test_locate_ui_element_failover_and_cache() -> None:
    safety = SafetyController(confirm_destructive=False)
    backend = _FakeInputBackend()
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [
        RuntimeError("503 UNAVAILABLE"),
        SimpleNamespace(text='{"box_2d": [200, 400, 400, 600]}'),
    ]
    toolkit = DesktopToolkit(
        safety=safety,
        client=mock_client,
        grounding_model="gemini-3.5-flash-lite",
        fast_brain_model="gemini-3.8-flash",
        vision_model="gemini-4-hydrogen",
        input_backend=backend,
        get_monitors=lambda: [
            MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True)
        ],
    )
    fake_raw = SimpleNamespace(
        jpeg_bytes=b"jpg",
        width=1920,
        height=1080,
        left=0,
        top=0,
        monitors=(MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True),),
    )
    with patch("desktop_tools.capture_raw_monitor_jpeg", return_value=fake_raw):
        c1 = toolkit._locate_ui_element("Start button", monitor=1)
        c2 = toolkit._locate_ui_element("Start button", monitor=1)
    assert c1 == (500.0, 300.0, 1)
    assert c2 == c1
    assert mock_client.models.generate_content.call_count == 2


def test_sap_action_run_tcode_and_matchcode() -> None:
    safety = SafetyController(confirm_destructive=False)
    backend = _FakeInputBackend()
    toolkit = DesktopToolkit(safety=safety, input_backend=backend)
    with patch("desktop_tools._focus_existing_window", return_value=(True, "SAP Easy Access")):
        r1 = asyncio.run(toolkit.dispatch("sap_action", {"action": "run_tcode", "value": "FBL5N"}))
        r2 = asyncio.run(toolkit.dispatch("sap_action", {"action": "matchcode"}))
        r3 = asyncio.run(toolkit.dispatch("sap_action", {"action": "execute"}))
    assert r1["ok"] is True and r1["tcode"] == "/nFBL5N"
    assert r2["ok"] is True
    assert r3["ok"] is True
    assert backend.hotkeys == [["ctrl", "/"], ["ctrl", "a"]]
    assert backend.typed == [("/nFBL5N", True)]
    assert backend.keys == [("f4", 1), ("f8", 1)]


def test_fill_form_fills_sequentially_and_submits() -> None:
    safety = SafetyController(confirm_destructive=False)
    backend = _FakeInputBackend()
    toolkit = DesktopToolkit(
        safety=safety,
        input_backend=backend,
        get_monitors=lambda: [
            MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True)
        ],
    )
    res = asyncio.run(
        toolkit.dispatch(
            "fill_form",
            {
                "monitor": 1,
                "submit_key": "f8",
                "fields": [
                    {"target": "Company Code", "value": "1000", "x_norm": 290, "y_norm": 193},
                    {"target": "Customer", "value": "100245", "x_norm": 290, "y_norm": 240},
                    {"target": "From Date", "value": "01.04.2026", "x_norm": 290, "y_norm": 362},
                ],
            },
        )
    )
    assert res["ok"] is True
    assert res["submitted_key"] == "f8"
    assert [c[:2] for c in backend.clicks] == [(557, 208), (557, 259), (557, 391)]
    assert backend.typed == [("1000", False), ("100245", False), ("01.04.2026", False)]
    assert backend.keys[-1] == ("f8", 1)


def test_toolkit_dispatch_serializes_concurrent_calls() -> None:
    import time

    safety = SafetyController(confirm_destructive=False)
    toolkit = DesktopToolkit(safety=safety, input_backend=_FakeInputBackend())
    active = 0
    max_active = 0

    def slow_click(*_args, **_kwargs):
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        time.sleep(0.04)
        active -= 1
        return {"ok": True}

    async def run_two():
        with patch.object(toolkit, "_click_screen", side_effect=slow_click):
            return await asyncio.gather(
                toolkit.dispatch("click_screen", {"x_norm": 100, "y_norm": 100}),
                toolkit.dispatch("click_screen", {"x_norm": 200, "y_norm": 200}),
            )

    r1, r2 = asyncio.run(run_two())
    assert r1["ok"] is True and r2["ok"] is True
    assert max_active == 1


def test_composite_norm_to_pixel_fixes_dual_monitor_offsets() -> None:
    from desktop_tools import composite_norm_to_pixel
    from screen_audio import MonitorTile

    m1 = MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True)
    m2 = MonitorInfo(index=2, left=1920, top=0, width=1366, height=768, is_primary=False)
    tiles = (
        MonitorTile(monitor=m1, img_y=20, tile_w=1024, tile_h=576, canvas_w=1024, canvas_h=1196),
        MonitorTile(monitor=m2, img_y=620, tile_w=1024, tile_h=576, canvas_w=1024, canvas_h=1196),
    )
    # Exact failing coordinates from runtime log:
    # Monitor 2 Log On (275, 573) previously clicked y=440; now maps accurately to y~87!
    px2, py2, mon2 = composite_norm_to_pixel(275, 573, tiles, fallback_monitor=2)
    assert mon2 == 2
    assert px2 == 2296
    assert 80 <= py2 <= 95

    # Monitor 1 Favorites item (65, 104) previously clicked y=112; now maps accurately to y~196!
    px1, py1, mon1 = composite_norm_to_pixel(65, 104, tiles, fallback_monitor=1)
    assert mon1 == 1
    assert px1 == 125
    assert 190 <= py1 <= 202


def test_click_element_uses_composite_tiles_and_click_at_cursor() -> None:
    from screen_audio import MonitorTile

    m1 = MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True)
    m2 = MonitorInfo(index=2, left=1920, top=0, width=1366, height=768, is_primary=False)
    tiles = (
        MonitorTile(monitor=m1, img_y=20, tile_w=1024, tile_h=576, canvas_w=1024, canvas_h=1196),
        MonitorTile(monitor=m2, img_y=620, tile_w=1024, tile_h=576, canvas_w=1024, canvas_h=1196),
    )
    backend = _FakeInputBackend()
    toolkit = DesktopToolkit(
        safety=SafetyController(confirm_destructive=False),
        input_backend=backend,
        get_screen_tiles=lambda: tiles,
    )
    r_comp = asyncio.run(
        toolkit.dispatch("click_element", {"target": "Log On", "monitor": 2, "x_norm": 275, "y_norm": 573})
    )
    assert r_comp["ok"] is True
    assert r_comp["coord_mode"] == "composite"
    assert r_comp["monitor"] == 2
    assert 80 <= r_comp["y"] <= 95

    r_cur = asyncio.run(toolkit.dispatch("click_at_cursor", {"button": "left", "clicks": 2}))
    assert r_cur["ok"] is True
    assert r_cur["at_cursor"] is True
    assert backend.clicks[-1] == (1234, 567, "left", 2)


def test_locate_ui_element_falls_back_to_other_monitor() -> None:
    m1 = MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True)
    m2 = MonitorInfo(index=2, left=1920, top=0, width=1366, height=768, is_primary=False)
    toolkit = DesktopToolkit(
        safety=SafetyController(confirm_destructive=False),
        client=MagicMock(),
        input_backend=_FakeInputBackend(),
        get_monitors=lambda: [m1, m2],
    )
    with patch.object(
        toolkit,
        "_locate_on_single_monitor",
        side_effect=[ValueError("not on mon 1"), (400.0, 200.0, 2)],
    ) as mock_loc:
        res = toolkit._locate_ui_element("Log On", monitor=1)
    assert res == (400.0, 200.0, 2)
    assert mock_loc.call_count == 2


def test_save_env_settings_and_config_flags(tmp_path: Path, monkeypatch) -> None:
    from config import AppConfig, read_env_map, save_env_settings

    env_file = tmp_path / ".env"
    env_file.write_text("# Keep comment\nGEMINI_API_KEY=old-key\nCUSTOM_KEEP=1\n", encoding="utf-8")
    for k in (
        "GEMINI_API_KEY",
        "TEXT_ONLY",
        "ENABLE_SCREEN",
        "ENABLE_CURSOR_SKIN",
        "ENABLE_HUD",
        "PROACTIVE_VIDEO",
        "USE_TRANSCRIBE_LIVE",
        "SCREEN_FPS",
        "GEMINI_THINKING_LEVEL",
    ):
        monkeypatch.delenv(k, raising=False)

    save_env_settings(
        {
            "GEMINI_API_KEY": "demo-test-key",
            "TEXT_ONLY": "true",
            "ENABLE_SCREEN": "false",
            "ENABLE_CURSOR_SKIN": "false",
            "ENABLE_HUD": "true",
            "PROACTIVE_VIDEO": "true",
            "USE_TRANSCRIBE_LIVE": "true",
            "SCREEN_FPS": "6.5",
            "GEMINI_THINKING_LEVEL": "LOW",
        },
        env_path=env_file,
    )
    saved_text = env_file.read_text(encoding="utf-8")
    assert "# Keep comment" in saved_text
    assert "CUSTOM_KEEP=1" in saved_text
    assert read_env_map(env_file)["GEMINI_API_KEY"] == "demo-test-key"

    cfg = AppConfig.from_env()
    assert cfg.api_key == "demo-test-key"
    assert cfg.text_only is True
    assert cfg.enable_screen is False
    assert cfg.enable_cursor_skin is False
    assert cfg.enable_hud is True
    assert cfg.proactive_video is True
    assert cfg.use_transcribe_live is True
    assert cfg.screen_fps == pytest.approx(6.5)
    assert cfg.thinking_level == "LOW"

    # Explicit CLI overrides win over .env values
    cli_cfg = AppConfig.from_env(text_only=False, enable_screen=True, screen_fps=12.0)
    assert cli_cfg.text_only is False
    assert cli_cfg.enable_screen is True
    assert cli_cfg.screen_fps == pytest.approx(12.0)


def test_build_live_config_unknown_thinking_falls_back_to_minimal() -> None:
    cfg = AppConfig(api_key="demo-key", thinking_level="INVALID")
    live_cfg = build_live_config(cfg)
    assert live_cfg.thinking_config is None


def test_settings_dialog_roundtrip_and_reset(monkeypatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from config import AppConfig
    from ui_hud import KursorSettingsDialog, _ensure_qt_app

    _ensure_qt_app()
    custom_cfg = AppConfig(
        api_key="demo-key-xyz",
        live_model="gemini-4-live",
        vision_model="gemini-4-hydrogen",
        fast_brain_model="gemini-3.8-flash",
        voice_name="Kore",
        thinking_level="MEDIUM",
        screen_fps=7.5,
        screen_max_dim=1280,
        jpeg_quality=80,
        enable_screen=False,
        proactive_video=True,
        use_transcribe_live=True,
        text_only=True,
        enable_cursor_skin=False,
        enable_hud=True,
        confirm_destructive=False,
    )
    dlg = KursorSettingsDialog(custom_cfg)
    env_dict = dlg.to_env_dict()
    assert env_dict["GEMINI_API_KEY"] == "demo-key-xyz"
    assert env_dict["GEMINI_VOICE_NAME"] == "Kore"
    assert env_dict["GEMINI_THINKING_LEVEL"] == "MEDIUM"
    assert env_dict["SCREEN_FPS"] == "7.5"
    assert env_dict["SCREEN_MAX_DIM"] == "1280"
    assert env_dict["JPEG_QUALITY"] == "80"
    assert env_dict["ENABLE_SCREEN"] == "false"
    assert env_dict["PROACTIVE_VIDEO"] == "true"
    assert env_dict["USE_TRANSCRIBE_LIVE"] == "true"
    assert env_dict["TEXT_ONLY"] == "true"
    assert env_dict["ENABLE_CURSOR_SKIN"] == "false"
    assert env_dict["CONFIRM_DESTRUCTIVE"] == "false"

    dlg.reset_defaults()
    reset_dict = dlg.to_env_dict()
    assert reset_dict["GEMINI_API_KEY"] == "demo-key-xyz"
    assert reset_dict["GEMINI_THINKING_LEVEL"] == "MINIMAL"
    assert reset_dict["SCREEN_FPS"] == "10"
    assert reset_dict["ENABLE_SCREEN"] == "true"
    assert reset_dict["TEXT_ONLY"] == "false"
    assert reset_dict["ENABLE_CURSOR_SKIN"] == "true"
    assert reset_dict["CONFIRM_DESTRUCTIVE"] == "true"
    dlg.close()


def test_from_env_file_ignores_stale_process_env_and_fallback(tmp_path, monkeypatch) -> None:
    from config import AppConfig

    env_file = tmp_path / ".env"
    env_file.write_text(
        "GEMINI_THINKING_LEVEL=MINIMAL\n"
        "SCREEN_FPS=not-a-number\n"
        "ENABLE_SCREEN=false\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "LOW")
    stale_fallback = AppConfig(
        api_key="fallback-key",
        thinking_level="LOW",
        screen_fps=12.0,
        enable_screen=True,
    )
    reloaded = AppConfig.from_env_file(env_file, fallback=stale_fallback)
    assert reloaded.thinking_level == "MINIMAL"
    assert reloaded.api_key == "fallback-key"
    assert reloaded.screen_fps == pytest.approx(12.0)
    assert reloaded.enable_screen is False


def test_from_env_file_handles_bom_quotes_and_comments(tmp_path, monkeypatch) -> None:
    from config import AppConfig, read_env_map, save_env_settings

    env_file = tmp_path / ".env"
    env_file.write_text(
        '\ufeffGEMINI_API_KEY="AIzaDemoKey"\n'
        "GEMINI_THINKING_LEVEL='LOW'\n"
        "SCREEN_FPS=12 # fps comment\n"
        "export ENABLE_SCREEN=false\n"
        "BARE_KEY\n",
        encoding="utf-8",
    )
    parsed = read_env_map(env_file)
    assert parsed["GEMINI_API_KEY"] == "AIzaDemoKey"
    assert parsed["GEMINI_THINKING_LEVEL"] == "LOW"
    assert parsed["SCREEN_FPS"] == "12"
    assert parsed["ENABLE_SCREEN"] == "false"
    assert "BARE_KEY" not in parsed

    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "HIGH")
    reloaded = AppConfig.from_env_file(env_file)
    assert reloaded.api_key == "AIzaDemoKey"
    assert reloaded.thinking_level == "LOW"
    assert reloaded.screen_fps == pytest.approx(12.0)
    assert reloaded.enable_screen is False

    # Updating a BOM-prefixed .env must not duplicate the first key.
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaDemoKey")
    save_env_settings({"GEMINI_API_KEY": "AIzaUpdated", "GEMINI_THINKING_LEVEL": "MINIMAL"}, env_file)
    saved_lines = env_file.read_text(encoding="utf-8").splitlines()
    assert sum(1 for ln in saved_lines if ln.startswith("GEMINI_API_KEY=")) == 1
    assert read_env_map(env_file)["GEMINI_API_KEY"] == "AIzaUpdated"
    assert read_env_map(env_file)["GEMINI_THINKING_LEVEL"] == "MINIMAL"


def test_matches_window_target_excludes_browsers_for_sap() -> None:
    from desktop_tools import _SINGLE_INSTANCE_FOCUS_TERMS, _matches_window_target

    sap_kw = _SINGLE_INSTANCE_FOCUS_TERMS["sap logon"]
    assert not _matches_window_target(
        "sap logon",
        "root-subhan-dev/kursor-ai: SAP GUI automation - Google Chrome",
        "chrome.exe",
        sap_kw,
    )
    assert not _matches_window_target("sap", "SAP Logon docs - Microsoft Edge", "msedge.exe", sap_kw)
    assert not _matches_window_target("sap logon", "SAP Logon - Visual Studio Code", "code.exe", sap_kw)
    assert not _matches_window_target("sap logon", "SAP Logon notes - Notepad", "notepad.exe", sap_kw)
    assert not _matches_window_target("sap", "SAP GUI - File Explorer", "explorer.exe", sap_kw)
    assert not _matches_window_target(
        "sap logon",
        "SAP GUI automation - Google Chrome",
        "",
        sap_kw,
    )
    assert _matches_window_target("sap logon", "SAP Logon 800", "saplogon.exe", sap_kw)
    assert _matches_window_target("sap logon", "SAP Logon 800", "", sap_kw)
    assert _matches_window_target("sap", "Customer Line Item Display", "saplogon.exe", sap_kw)
    assert _matches_window_target("sap", "Customer Line Item Display", "saplgpad.exe", sap_kw)
    # Non-SAP browser matching still works normally
    chrome_kw = _SINGLE_INSTANCE_FOCUS_TERMS["chrome"]
    assert _matches_window_target("chrome", "GitHub - Google Chrome", "chrome.exe", chrome_kw)


def test_restart_current_process_strips_dotenv_keys(monkeypatch) -> None:
    import main as main_mod

    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "LOW")
    monkeypatch.setenv("SCREEN_FPS", "24")
    monkeypatch.setenv("GEMINI_API_KEY", "env-only-key")
    monkeypatch.setenv("KEEP_UNRELATED_VAR", "yes")
    captured: dict[str, object] = {}

    def fake_popen(cmd, env=None, creationflags=0):
        captured["cmd"] = cmd
        captured["env"] = dict(env or {})
        captured["flags"] = creationflags

    with patch("config.read_env_map", return_value={"GEMINI_THINKING_LEVEL": "MINIMAL"}), patch(
        "main.subprocess.Popen", side_effect=fake_popen
    ):
        main_mod._restart_current_process()

    child_env = captured["env"]
    assert isinstance(child_env, dict)
    assert "GEMINI_THINKING_LEVEL" not in child_env
    assert "SCREEN_FPS" not in child_env
    assert child_env["GEMINI_API_KEY"] == "env-only-key"
    assert child_env["KEEP_UNRELATED_VAR"] == "yes"
    assert child_env["KURSORAI_VENV_REEXEC"] == "1"


def test_agent_run_warns_when_thinking_level_not_minimal() -> None:
    cfg = AppConfig(
        api_key="test-key",
        thinking_level="LOW",
        enable_hud=False,
        enable_screen=False,
        text_only=True,
    )
    agent = KursorAIAgent(cfg)
    logged: list[str] = []
    agent._log = lambda text, *, newline=True: logged.append(text)  # type: ignore[method-assign]

    async def fake_session() -> None:
        agent.safety.abort_event.set()

    with patch.object(agent, "_run_single_session", side_effect=fake_session), patch.object(
        agent.safety, "start_hotkey_listener"
    ), patch.object(agent.safety, "stop_hotkey_listener"):
        asyncio.run(agent.run())

    combined = "\n".join(logged)
    assert "Thinking: LOW" in combined
    assert "[Warning] GEMINI_THINKING_LEVEL=LOW" in combined


def test_memory_macro_store_roundtrip_and_run_macro(tmp_path: Path) -> None:
    import json
    from memory_macros import MemoryMacroStore

    store = MemoryMacroStore(db_path=tmp_path / "test_mem.db")
    assert store.remember("default_tcode", "FBL5N")["ok"] is True
    assert store.recall("fbl")[0]["value"] == "FBL5N"
    assert store.forget("default_tcode") is True
    assert store.recall() == []

    backend = _FakeInputBackend()
    toolkit = DesktopToolkit(
        safety=SafetyController(confirm_destructive=False),
        input_backend=backend,
        memory_store=store,
    )
    saved = asyncio.run(
        toolkit.dispatch(
            "save_macro",
            {
                "name": "Morning Demo",
                "steps_json": json.dumps(
                    [
                        {"tool": "press_hotkey", "args": {"keys": ["ctrl", "t"]}},
                        {"tool": "wait", "args": {"seconds": 0.01}},
                        {"tool": "type_text", "args": {"text": "hello", "press_enter": True}},
                    ]
                ),
                "description": "Open tab and type hello",
            },
        )
    )
    assert saved["ok"] is True
    listed = asyncio.run(toolkit.dispatch("list_macros", {}))
    assert listed["count"] == 1
    assert listed["macros"][0]["name"] == "Morning Demo"

    ran = asyncio.run(toolkit.dispatch("run_macro", {"name": "morning demo"}))
    assert ran["ok"] is True
    assert ran["steps_executed"] == 3
    assert backend.hotkeys == [["ctrl", "t"]]
    assert backend.typed == [("hello", True)]


def test_target_flash_hook_fires_before_click() -> None:
    flashes: list[tuple[int, int]] = []
    backend = _FakeInputBackend()
    toolkit = DesktopToolkit(
        safety=SafetyController(confirm_destructive=False),
        input_backend=backend,
        get_monitors=lambda: [MonitorInfo(index=1, left=0, top=0, width=1920, height=1080, is_primary=True)],
        on_target_flash=lambda x, y: flashes.append((x, y)),
    )
    res = asyncio.run(toolkit.dispatch("click_screen", {"x_norm": 500, "y_norm": 250, "monitor": 1}))
    assert res["ok"] is True
    assert flashes == [(960, 270)]
    assert backend.clicks == [(960, 270, "left", 1)]


def test_wake_word_gating_and_window() -> None:
    cfg = AppConfig(api_key="demo-key", listen_mode="wake_word", wake_word="hey kursor", enable_hud=False)
    agent = KursorAIAgent(cfg)
    assert agent._check_wake_word("random background TV chatter") is False
    assert agent._check_wake_word("Hey Kursor open notepad") is True
    # Follow-up speech inside active window passes without repeating wake word
    assert agent._check_wake_word("type hello world") is True


def test_language_preset_and_listen_mode_config(monkeypatch) -> None:
    from config import AppConfig

    monkeypatch.setenv("LANGUAGE_PRESET", "english")
    monkeypatch.setenv("LISTEN_MODE", "push_to_talk")
    monkeypatch.setenv("PTT_HOTKEY", "f7")
    monkeypatch.setenv("WAKE_WORD", "ok kursor")
    monkeypatch.setenv("CAPTION_MODE", "true")
    cfg = AppConfig.from_env()
    assert cfg.language_preset == "english"
    assert cfg.transcribe_languages == ("en-US", "en-IN")
    assert cfg.listen_mode == "push_to_talk"
    assert cfg.ptt_hotkey == "f7"
    assert cfg.wake_word == "ok kursor"
    assert cfg.caption_mode is True


def test_updater_semver_and_check_for_updates_mocked() -> None:
    import io
    import json
    from updater import check_for_updates, is_newer_version, parse_version

    assert parse_version("v1.2.3") == (1, 2, 3)
    assert is_newer_version("v1.3.0", "1.2.0") is True
    assert is_newer_version("v1.2.0", "1.2.0") is False
    assert is_newer_version("v1.1.9", "1.2.0") is False

    fake_body = json.dumps(
        {
            "tag_name": "v2.0.0",
            "html_url": "https://github.com/root-subhan-dev/kursor-ai/releases/tag/v2.0.0",
            "body": "Major upgrade!",
        }
    ).encode("utf-8")

    class _FakeResp:
        def __enter__(self):
            return io.BytesIO(fake_body)

        def __exit__(self, *args):
            return False

    with patch("urllib.request.urlopen", return_value=_FakeResp()):
        info = check_for_updates(current_version="1.2.0")
    assert info.ok is True
    assert info.update_available is True
    assert info.latest_version == "2.0.0"


def test_hud_flash_and_caption_events() -> None:
    from ui_hud import LiveOverlayHUD

    hud = LiveOverlayHUD()
    hud.trigger_target_flash(100, 200)
    hud.set_caption("Hello world", role="user")
    events = hud.drain_events()
    assert ("flash", (100, 200)) in events
    assert ("caption", ("user", "Hello world")) in events


def test_optical_core_state_and_reduced_motion() -> None:
    from optical_core import OpticalCoreState, StartupReadinessTracker

    state = OpticalCoreState(theme="six_eyes", motion_intensity=3, reduced_motion=False)
    assert state.mode == "standard"
    state.trigger_awaken(reason="user_command", now=10.0)
    assert state.mode == "awakened"
    assert state.reason == "user_command"
    assert state.step(now=10.2) is True
    assert 0.0 < state.reveal_progress < 1.0
    assert state.step(now=12.0) is False
    assert state.reveal_progress == 1.0 and state.awaken_blend == 1.0

    # Reduced motion snaps instantaneously
    rm = OpticalCoreState(theme="six_eyes", reduced_motion=True)
    rm.trigger_awaken(reason="deep_reasoning", now=5.0)
    assert rm.reveal_progress == 1.0 and rm.awaken_blend == 1.0
    rm.trigger_standard(now=6.0)
    assert rm.reveal_progress == 0.0 and rm.awaken_blend == 0.0

    tracker = StartupReadinessTracker(quiet_startup=False)
    assert tracker.phase == "DORMANT"
    assert tracker.mark_ready("config") == "INITIAL_ACTIVATION"
    tracker.mark_ready("audio")
    assert tracker.mark_ready("screen") == "ALIGNMENT"
    assert tracker.mark_ready("live_api") == "OPTICAL_ACTIVATION"
    assert tracker.mark_ready("memory") == "READINESS"
    assert tracker.all_ready is True
    assert tracker.skip_to_ambient() == "AMBIENT"


def test_optical_layer_renders_cached_pixmaps(monkeypatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from optical_core import render_optical_layer
    from ui_hud import _ensure_qt_app

    _ensure_qt_app()
    pm_std = render_optical_layer("six_eyes", "standard", size=128)
    pm_awk = render_optical_layer("six_eyes", "awakened", size=128)
    pm_az = render_optical_layer("azure_core", "awakened", size=128)
    assert not pm_std.isNull() and pm_std.width() == 128
    assert not pm_awk.isNull() and pm_awk.width() == 128
    assert not pm_az.isNull() and pm_az.width() == 128
    # Cached identity check (zero per-frame redraw!)
    assert render_optical_layer("six_eyes", "awakened", size=128) is pm_awk


def test_sound_fx_synthesizer_and_presence_muting() -> None:
    import numpy as np
    from sound_fx import SFX_EVENTS, SoundFXEngine, synthesize_cue

    for ev in SFX_EVENTS:
        buf = synthesize_cue(ev)
        assert buf.size > 0
        assert np.all(np.isfinite(buf))
        assert float(np.max(np.abs(buf))) <= 1.0

    sfx = SoundFXEngine(enabled=True, sfx_volume=0.5, master_volume=1.0, presence_mode="active")
    assert sfx.should_play() is True
    for muted in ("quiet", "dnd", "recording", "meeting"):
        sfx.update_settings({"presence_mode": muted})
        assert sfx.should_play() is False
    sfx.update_settings({"presence_mode": "active", "sfx_volume": 0.0})
    assert sfx.should_play() is False


def test_safety_gui_confirm_callback_when_stdin_closed(monkeypatch) -> None:
    import sys

    monkeypatch.setattr(sys, "stdin", None)
    called = []
    safety = SafetyController(
        confirm_destructive=True,
        gui_confirm_callback=lambda summary: (called.append(summary), True)[1],
    )
    assert safety.confirm_action("del temp.txt") is True
    assert called == ["del temp.txt"]

    safety_deny = SafetyController(
        confirm_destructive=True,
        gui_confirm_callback=lambda _summary: False,
    )
    assert safety_deny.confirm_action("del temp.txt") is False


def test_desktop_tools_optical_and_presence_mode() -> None:
    seen_opt: list[tuple[str, str]] = []
    seen_pres: list[str] = []
    toolkit = DesktopToolkit(
        safety=SafetyController(confirm_destructive=False),
        on_optical_mode=lambda m, r: seen_opt.append((m, r)),
        on_presence_mode=lambda m: seen_pres.append(m),
    )
    r1 = asyncio.run(toolkit.dispatch("set_optical_mode", {"mode": "awakened", "reason": "user_command"}))
    assert r1["ok"] is True
    assert seen_opt == [("awakened", "user_command")]

    r_bad = asyncio.run(toolkit.dispatch("set_optical_mode", {"mode": "invalid"}))
    assert r_bad["ok"] is False

    r2 = asyncio.run(toolkit.dispatch("set_presence_mode", {"mode": "recording"}))
    assert r2["ok"] is True
    assert seen_pres == ["recording"]

    r2_bad = asyncio.run(toolkit.dispatch("set_presence_mode", {"mode": "party"}))
    assert r2_bad["ok"] is False


def test_v130_config_and_settings_dialog_roundtrip(monkeypatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from config import AppConfig
    from ui_hud import KursorSettingsDialog, _ensure_qt_app

    monkeypatch.setenv("OPTICAL_THEME", "six_eyes")
    monkeypatch.setenv("MOTION_INTENSITY", "4")
    monkeypatch.setenv("REDUCED_MOTION", "true")
    monkeypatch.setenv("QUIET_STARTUP", "true")
    monkeypatch.setenv("PRESENCE_MODE", "recording")
    monkeypatch.setenv("EXCLUDED_APPS", "1password,keepass")
    monkeypatch.setenv("SFX_ENABLED", "false")
    monkeypatch.setenv("SFX_VOLUME", "0.25")
    monkeypatch.setenv("MASTER_VOLUME", "0.80")
    cfg = AppConfig.from_env()
    assert cfg.optical_theme == "six_eyes"
    assert cfg.motion_intensity == 4
    assert cfg.reduced_motion is True
    assert cfg.quiet_startup is True
    assert cfg.presence_mode == "recording"
    assert cfg.excluded_apps == ("1password", "keepass")
    assert cfg.sfx_enabled is False
    assert cfg.sfx_volume == pytest.approx(0.25)
    assert cfg.master_volume == pytest.approx(0.80)

    _ensure_qt_app()
    dlg = KursorSettingsDialog(cfg)
    d = dlg.to_env_dict()
    assert d["OPTICAL_THEME"] == "six_eyes"
    assert d["MOTION_INTENSITY"] == "4"
    assert d["REDUCED_MOTION"] == "true"
    assert d["PRESENCE_MODE"] == "recording"
    assert d["EXCLUDED_APPS"] == "1password,keepass"
    assert d["SFX_ENABLED"] == "false"
    dlg.reset_defaults()
    rd = dlg.to_env_dict()
    assert rd["OPTICAL_THEME"] == "crimson_cloud"
    assert rd["MOTION_INTENSITY"] == "2"
    assert rd["SFX_ENABLED"] == "true"
    dlg.close()


def test_excluded_app_focused_matches_title_and_proc() -> None:
    import screen_audio

    assert screen_audio.is_excluded_app_focused(()) is None
    # Verify non-empty list returns str or None cleanly without crashing
    res = screen_audio.is_excluded_app_focused(("__unlikely_app_xyz__",))
    assert res is None
