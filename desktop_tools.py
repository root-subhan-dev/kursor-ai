"""Rebuilt Windows desktop automation tools using pure Win32 SendInput and AI UI grounding."""

from __future__ import annotations

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
import ctypes
import ctypes.wintypes as wt
import glob
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
import webbrowser
from typing import Any, Callable, Sequence

from screen_audio import (
    MonitorInfo,
    MonitorTile,
    capture_raw_monitor_jpeg,
    capture_screen_jpeg,
    enable_dpi_awareness,
    get_all_monitors,
)

enable_dpi_awareness()

from google import genai
from google.genai import types

import win32_input
from safety import SafetyController, is_destructive_command

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def norm_to_pixel(
    x_norm: float,
    y_norm: float,
    width: int,
    height: int,
    left: int = 0,
    top: int = 0,
) -> tuple[int, int]:
    """Convert 0..1000 normalized monitor coordinates into physical pixel coordinates."""
    clamped_x = max(0.0, min(1000.0, float(x_norm)))
    clamped_y = max(0.0, min(1000.0, float(y_norm)))
    px = left + min(width - 1, max(0, int(round((clamped_x / 1000.0) * width))))
    py = top + min(height - 1, max(0, int(round((clamped_y / 1000.0) * height))))
    return px, py


def composite_norm_to_pixel(
    x_norm: float,
    y_norm: float,
    tiles: Sequence[MonitorTile],
    fallback_monitor: int = 0,
) -> tuple[int, int, int] | None:
    """Map 0..1000 coordinates of the stacked multi-monitor image to exact physical (px, py, monitor)."""
    if not tiles:
        return None
    clamped_x = max(0.0, min(1000.0, float(x_norm)))
    clamped_y = max(0.0, min(1000.0, float(y_norm)))
    canvas_w = max(1, tiles[0].canvas_w)
    canvas_h = max(1, tiles[0].canvas_h)
    cx = (clamped_x / 1000.0) * canvas_w
    cy = (clamped_y / 1000.0) * canvas_h

    chosen: MonitorTile | None = None
    for tile in tiles:
        if tile.img_y <= cy <= tile.img_y + tile.tile_h:
            chosen = tile
            break
    if chosen is None:
        if fallback_monitor:
            for tile in tiles:
                if tile.monitor.index == int(fallback_monitor):
                    chosen = tile
                    break
        if chosen is None:
            chosen = min(
                tiles,
                key=lambda t: min(abs(cy - t.img_y), abs(cy - (t.img_y + t.tile_h))),
            )

    rx = max(0.0, min(1.0, cx / max(1, chosen.tile_w)))
    ry = max(0.0, min(1.0, (cy - chosen.img_y) / max(1, chosen.tile_h)))
    px = chosen.monitor.left + min(
        chosen.monitor.width - 1, max(0, int(round(rx * chosen.monitor.width)))
    )
    py = chosen.monitor.top + min(
        chosen.monitor.height - 1, max(0, int(round(ry * chosen.monitor.height)))
    )
    return px, py, chosen.monitor.index


def parse_box_2d_center(raw_text: str) -> tuple[float, float] | None:
    """Extract center (x_norm, y_norm) from a JSON box_2d [ymin, xmin, ymax, xmax] response."""
    if not raw_text:
        return None
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError:
        return None

    item = parsed[0] if isinstance(parsed, list) and parsed else parsed
    if not isinstance(item, dict):
        return None
    box = item.get("box_2d")
    if not isinstance(box, list) or len(box) != 4:
        return None
    try:
        ymin, xmin, ymax, xmax = (float(v) for v in box)
    except (TypeError, ValueError):
        return None
    if ymax <= ymin or xmax <= xmin:
        return None
    return (xmin + xmax) / 2.0, (ymin + ymax) / 2.0


def get_live_tool_declarations() -> list[types.Tool]:
    """Return NON_BLOCKING FunctionDeclarations for fast Windows desktop control."""
    declarations = [
        types.FunctionDeclaration(
            name="sap_action",
            description=(
                "DEDICATED SAP GUI control tool. Use this for ALL SAP navigation and shortcuts: "
                "'run_tcode' (focuses active SAP session, presses Ctrl+/, types /n<TCODE> + Enter, e.g. 'FBL5N', 'FD10N', 'FAGLL03'), "
                "'execute' (F8), 'matchcode' (F4 search help for Customer/Vendor/GL/Material code lookup), "
                "'back' (F3), 'save' (Ctrl+S), or 'cancel' (F12)."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "action": types.Schema(
                        type=types.Type.STRING,
                        description="One of: 'run_tcode', 'execute', 'matchcode', 'back', 'save', 'cancel'.",
                    ),
                    "value": types.Schema(
                        type=types.Type.STRING,
                        description="Transaction code (T-code) when action='run_tcode' (e.g. 'FBL5N').",
                    ),
                },
                required=["action"],
            ),
        ),
        types.FunctionDeclaration(
            name="fill_form",
            description=(
                "PREFERRED atomic tool for filling MULTIPLE input fields sequentially without cursor collisions "
                "(e.g. SAP selection screens with Company Code, Customer, From Date, To Date). "
                "Clicks, clears (Ctrl+A + Backspace), and types each field strictly one after another, "
                "then optionally presses `submit_key` (e.g. 'f8' or 'enter')."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "fields": types.Schema(
                        type=types.Type.ARRAY,
                        description="Ordered list of fields to fill strictly one by one.",
                        items=types.Schema(
                            type=types.Type.OBJECT,
                            properties={
                                "target": types.Schema(
                                    type=types.Type.STRING,
                                    description="Field label/description (e.g. 'Company Code field').",
                                ),
                                "value": types.Schema(
                                    type=types.Type.STRING,
                                    description="Exact value to type into that field.",
                                ),
                                "monitor": types.Schema(
                                    type=types.Type.INTEGER,
                                    description="1-based monitor index (optional, inherits top-level monitor).",
                                ),
                                "x_norm": types.Schema(
                                    type=types.Type.INTEGER,
                                    description="Optional 0..1000 horizontal center coordinate.",
                                ),
                                "y_norm": types.Schema(
                                    type=types.Type.INTEGER,
                                    description="Optional 0..1000 vertical center coordinate.",
                                ),
                                "clear_first": types.Schema(
                                    type=types.Type.BOOLEAN,
                                    description="Whether to replace existing text (default true).",
                                ),
                            },
                            required=["target", "value"],
                        ),
                    ),
                    "monitor": types.Schema(
                        type=types.Type.INTEGER,
                        description="Default 1-based monitor index for all fields (default 1).",
                    ),
                    "submit_key": types.Schema(
                        type=types.Type.STRING,
                        description="Optional key to press after ALL fields succeed (e.g. 'f8', 'enter').",
                    ),
                },
                required=["fields"],
            ),
        ),
        types.FunctionDeclaration(
            name="open_app",
            description=(
                "Open or focus a Windows application, Start Menu shortcut, file path, or website URL "
                "(e.g. 'SAP Logon', 'notepad', 'calc', 'chrome', 'https://youtube.com'). If a browser like "
                "Chrome is already open, focuses the existing window instead of launching a duplicate."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "target": types.Schema(
                        type=types.Type.STRING,
                        description="Application name, executable path, file path, or URL.",
                    )
                },
                required=["target"],
            ),
        ),
        types.FunctionDeclaration(
            name="browser_task",
            description=(
                "PREFERRED atomic tool for Chrome/Edge browser tasks: focusing an existing browser, "
                "opening a brand NEW tab (`Ctrl+T`), opening a URL in a new tab, closing a tab (`Ctrl+W`), "
                "or opening a new tab and searching a query WITHOUT overwriting existing tabs or opening a second browser."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "action": types.Schema(
                        type=types.Type.STRING,
                        description="One of: 'new_tab_search', 'new_tab', 'open_url', 'close_tab', 'focus'.",
                    ),
                    "query_or_url": types.Schema(
                        type=types.Type.STRING,
                        description="Search query (e.g. 'anti-gravity') or URL to open in the new tab.",
                    ),
                    "browser": types.Schema(
                        type=types.Type.STRING,
                        description="Browser name: 'chrome' (default) or 'edge'.",
                    ),
                },
                required=["action"],
            ),
        ),
        types.FunctionDeclaration(
            name="delegate_heavy_task",
            description=(
                "Delegate heavy, complex, or code/script-writing tasks beyond live-voice limits to "
                "`gemini-4-hydrogen` (deep reasoning/coding) or `gemini-3.8-flash` (fast script/text writing). "
                "Optionally saves output to `save_path` or pastes directly into the active window (e.g. Notepad/VS Code)."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "task": types.Schema(
                        type=types.Type.STRING,
                        description="Detailed prompt/instructions for the specialized brain model.",
                    ),
                    "preferred_model": types.Schema(
                        type=types.Type.STRING,
                        description="One of: 'auto', 'gemini-4-hydrogen', 'gemini-3.8-flash'.",
                    ),
                    "paste_into_active_window": types.Schema(
                        type=types.Type.BOOLEAN,
                        description="If true, pastes the generated script/text directly into the active window.",
                    ),
                    "save_path": types.Schema(
                        type=types.Type.STRING,
                        description="Optional file path where the generated script/document should be saved.",
                    ),
                },
                required=["task"],
            ),
        ),
        types.FunctionDeclaration(
            name="close_app",
            description=(
                "Safely close a specific running Windows application by name or window title "
                "(e.g. 'Task Manager', 'Notepad', 'Chrome', 'SAP Logon'). Never closes the assistant itself."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "target": types.Schema(
                        type=types.Type.STRING,
                        description="Application name or window title to close.",
                    )
                },
                required=["target"],
            ),
        ),
        types.FunctionDeclaration(
            name="click_at_cursor",
            description=(
                "Click RIGHT AT the user's current mouse cursor position (0ms, exact pixel). "
                "ALWAYS call this when the user points at something and says 'yahan click karo', "
                "'jahan mera pointer hai', or 'click here'."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "button": types.Schema(
                        type=types.Type.STRING,
                        description="Mouse button: 'left' or 'right' (default 'left').",
                    ),
                    "clicks": types.Schema(
                        type=types.Type.INTEGER,
                        description="1 for single click, 2 for double click (default 1).",
                    ),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="click_element",
            description=(
                "Click ANY visible button, link, icon, menu, tab, or field on screen. "
                "OMIT `x_norm`/`y_norm` for tiny/menu/SAP text items so precision single-monitor visual grounding locates them cleanly. "
                "If passing `x_norm`/`y_norm`, read 0..1000 directly from the FULL stacked image (do NOT subtract Monitor 2 offset; banner shows each monitor's exact y range)."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "target": types.Schema(
                        type=types.Type.STRING,
                        description=(
                            "Clear description of the UI element to click (e.g. 'the blue Submit button', "
                            "'Chrome address bar', 'Customer Ledger Report in Favorites')."
                        ),
                    ),
                    "monitor": types.Schema(
                        type=types.Type.INTEGER,
                        description="1-based monitor index (1=primary/top, 2=secondary/bottom).",
                    ),
                    "x_norm": types.Schema(
                        type=types.Type.INTEGER,
                        description="Optional 0..1000 X coordinate of the FULL stacked image (omit for small text/precise grounding).",
                    ),
                    "y_norm": types.Schema(
                        type=types.Type.INTEGER,
                        description="Optional 0..1000 Y coordinate of the FULL stacked image matching the banner range (omit for small text/precise grounding).",
                    ),
                    "button": types.Schema(
                        type=types.Type.STRING,
                        description="Mouse button: 'left' or 'right' (default 'left').",
                    ),
                    "clicks": types.Schema(
                        type=types.Type.INTEGER,
                        description="1 for single click, 2 for double click (use 2 for SAP Favorites/tree items).",
                    ),
                },
                required=["target"],
            ),
        ),
        types.FunctionDeclaration(
            name="type_in_element",
            description=(
                "Click an input box / search bar and type text into it in one step. "
                "OMIT `x_norm`/`y_norm` for small SAP/form fields so clean single-monitor grounding locates the exact box. "
                "If passing `x_norm`/`y_norm`, use FULL stacked image 0..1000 coordinates matching the banner y range."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "target": types.Schema(
                        type=types.Type.STRING,
                        description="Description of the input box or search field.",
                    ),
                    "text": types.Schema(
                        type=types.Type.STRING,
                        description="Text to type into the field.",
                    ),
                    "monitor": types.Schema(
                        type=types.Type.INTEGER,
                        description="1-based monitor index (1=primary/top, 2=secondary/bottom).",
                    ),
                    "x_norm": types.Schema(
                        type=types.Type.INTEGER,
                        description="Optional 0..1000 horizontal center coordinate if clearly visible (instant).",
                    ),
                    "y_norm": types.Schema(
                        type=types.Type.INTEGER,
                        description="Optional 0..1000 vertical center coordinate if clearly visible (instant).",
                    ),
                    "clear_first": types.Schema(
                        type=types.Type.BOOLEAN,
                        description="If true, presses Ctrl+A + Backspace before typing to replace existing text.",
                    ),
                    "press_enter": types.Schema(
                        type=types.Type.BOOLEAN,
                        description="Whether to press Enter after typing (default false).",
                    ),
                },
                required=["target", "text"],
            ),
        ),
        types.FunctionDeclaration(
            name="run_powershell",
            description=(
                "Run a Windows PowerShell command for fast file, system, or app automation."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "command": types.Schema(
                        type=types.Type.STRING,
                        description="The PowerShell command to execute.",
                    )
                },
                required=["command"],
            ),
        ),
        types.FunctionDeclaration(
            name="press_hotkey",
            description=(
                "Press a keyboard shortcut instantly (e.g. ['ctrl', 'c'], ['alt', 'tab'], "
                "['win', 'd'], ['ctrl', 't'])."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "keys": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="Ordered key names to press together.",
                    )
                },
                required=["keys"],
            ),
        ),
        types.FunctionDeclaration(
            name="press_key",
            description=(
                "Press a single keyboard key one or more times (e.g. 'enter', 'tab', 'escape', "
                "'backspace', 'space', 'up', 'down', 'left', 'right', 'win', 'f5')."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "key": types.Schema(
                        type=types.Type.STRING,
                        description="Key name to press.",
                    ),
                    "presses": types.Schema(
                        type=types.Type.INTEGER,
                        description="Number of times to press the key (default 1).",
                    ),
                },
                required=["key"],
            ),
        ),
        types.FunctionDeclaration(
            name="type_text",
            description=(
                "Type text into the currently focused field (supports Unicode/Hindi/English)."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "text": types.Schema(
                        type=types.Type.STRING,
                        description="Text to type at the cursor.",
                    ),
                    "press_enter": types.Schema(
                        type=types.Type.BOOLEAN,
                        description="Whether to press Enter after typing.",
                    ),
                },
                required=["text"],
            ),
        ),
        types.FunctionDeclaration(
            name="click_screen",
            description=(
                "Click at explicit 0..1000 coordinates on a monitor. Prefer `click_element` unless "
                "you already know exact coordinates."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "x_norm": types.Schema(
                        type=types.Type.INTEGER,
                        description="Horizontal coordinate on that monitor (0..1000).",
                    ),
                    "y_norm": types.Schema(
                        type=types.Type.INTEGER,
                        description="Vertical coordinate on that monitor (0..1000).",
                    ),
                    "monitor": types.Schema(
                        type=types.Type.INTEGER,
                        description="1-based monitor index (1=primary, 2=secondary).",
                    ),
                    "button": types.Schema(
                        type=types.Type.STRING,
                        description="Mouse button: 'left' or 'right'.",
                    ),
                    "clicks": types.Schema(
                        type=types.Type.INTEGER,
                        description="Number of clicks (1 or 2).",
                    ),
                },
                required=["x_norm", "y_norm"],
            ),
        ),
        types.FunctionDeclaration(
            name="move_mouse",
            description=(
                "Move the mouse cursor to a normalized position (0..1000) on a monitor without clicking."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "x_norm": types.Schema(
                        type=types.Type.INTEGER,
                        description="Horizontal coordinate (0..1000).",
                    ),
                    "y_norm": types.Schema(
                        type=types.Type.INTEGER,
                        description="Vertical coordinate (0..1000).",
                    ),
                    "monitor": types.Schema(
                        type=types.Type.INTEGER,
                        description="1-based monitor index (1=primary, 2=secondary).",
                    ),
                },
                required=["x_norm", "y_norm"],
            ),
        ),
        types.FunctionDeclaration(
            name="drag_mouse",
            description=(
                "Click and drag the mouse from one normalized coordinate (0..1000) to another on a monitor."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "start_x_norm": types.Schema(type=types.Type.INTEGER),
                    "start_y_norm": types.Schema(type=types.Type.INTEGER),
                    "end_x_norm": types.Schema(type=types.Type.INTEGER),
                    "end_y_norm": types.Schema(type=types.Type.INTEGER),
                    "monitor": types.Schema(type=types.Type.INTEGER),
                    "button": types.Schema(type=types.Type.STRING),
                },
                required=["start_x_norm", "start_y_norm", "end_x_norm", "end_y_norm"],
            ),
        ),
        types.FunctionDeclaration(
            name="scroll_screen",
            description="Scroll the active window up, down, left, or right.",
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "direction": types.Schema(
                        type=types.Type.STRING,
                        description="One of: 'up', 'down', 'left', 'right'.",
                    ),
                    "amount": types.Schema(
                        type=types.Type.INTEGER,
                        description="Wheel notches to scroll (default 5).",
                    ),
                },
                required=["direction"],
            ),
        ),
        types.FunctionDeclaration(
            name="get_active_window",
            description="Get the currently focused window title and monitor resolutions.",
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="visual_computer_task",
            description=(
                "Optional fallback for multi-step visual UI workflows. Prefer `click_element` / `type_in_element`."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "goal": types.Schema(
                        type=types.Type.STRING,
                        description="Clear description of the visual UI task.",
                    )
                },
                required=["goal"],
            ),
        ),
        types.FunctionDeclaration(
            name="remember_fact",
            description=(
                "Save a user preference, frequent SAP T-code, folder path, or alias locally in SQLite memory."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "key": types.Schema(type=types.Type.STRING, description="Short identifier (e.g. 'default_company_code')."),
                    "value": types.Schema(type=types.Type.STRING, description="Value to remember locally."),
                },
                required=["key", "value"],
            ),
        ),
        types.FunctionDeclaration(
            name="recall_memory",
            description="Search saved local memory facts/preferences (leave query empty to list recent).",
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "query": types.Schema(type=types.Type.STRING, description="Optional search term."),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="save_macro",
            description=(
                "Save a reusable multi-step voice macro locally (e.g. 'morning setup'). "
                "steps_json must be a JSON array of {\"tool\": \"...\", \"args\": {...}} objects."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "name": types.Schema(type=types.Type.STRING, description="Macro name (e.g. 'morning setup')."),
                    "steps_json": types.Schema(type=types.Type.STRING, description="JSON array of tool steps."),
                    "description": types.Schema(type=types.Type.STRING, description="Optional short description."),
                },
                required=["name", "steps_json"],
            ),
        ),
        types.FunctionDeclaration(
            name="run_macro",
            description="Run a saved multi-step voice macro by name sequentially.",
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "name": types.Schema(type=types.Type.STRING, description="Macro name to run."),
                },
                required=["name"],
            ),
        ),
        types.FunctionDeclaration(
            name="list_macros",
            description="List all saved local voice macros.",
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="set_optical_mode",
            description=(
                "Trigger or dismiss the Gojo Six Eyes / Optical Core visual mode on demand. "
                "Call with mode='awakened' when the user asks to awaken/activate Six Eyes or Gojo eyes, "
                "and mode='standard' to return to calm standard eyes."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "mode": types.Schema(
                        type=types.Type.STRING,
                        description="'awakened' or 'standard'.",
                    ),
                    "reason": types.Schema(
                        type=types.Type.STRING,
                        description="Short honest reason (e.g. 'user_command' or 'deep_reasoning').",
                    ),
                },
                required=["mode"],
            ),
        ),
        types.FunctionDeclaration(
            name="set_presence_mode",
            description=(
                "Switch KursorAI presence mode to respect focus, meetings, recordings, or privacy. "
                "Allowed modes: 'active', 'quiet', 'dnd', 'recording', 'meeting', 'gaming', 'privacy'."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "mode": types.Schema(
                        type=types.Type.STRING,
                        description="One of: active, quiet, dnd, recording, meeting, gaming, privacy.",
                    ),
                },
                required=["mode"],
            ),
        ),
    ]
    return [types.Tool(function_declarations=declarations)]


_APP_ALIASES = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "cmd": "cmd.exe",
    "command prompt": "cmd.exe",
    "powershell": "powershell.exe",
    "terminal": "wt.exe",
    "windows terminal": "wt.exe",
    "chrome": "chrome",
    "google chrome": "chrome",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "settings": "ms-settings:",
    "task manager": "taskmgr.exe",
    "vscode": "code",
    "vs code": "code",
    "sap": "SAP Logon",
    "sap gui": "SAP Logon",
    "sap logon": "SAP Logon",
}


_CLOSE_PROCESS_ALIASES = {
    "task manager": "Taskmgr",
    "taskmgr": "Taskmgr",
    "task manager.exe": "Taskmgr",
    "notepad": "notepad",
    "calculator": "CalculatorApp",
    "calc": "CalculatorApp",
    "chrome": "chrome",
    "google chrome": "chrome",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "paint": "mspaint",
    "mspaint": "mspaint",
    "sap": "saplogon",
    "sap gui": "saplogon",
    "sap logon": "saplogon",
    "vscode": "Code",
    "vs code": "Code",
}

_SELF_PROTECTED_TERMS = {"kursorai", "gemini 4 live", "run.bat", "main.py"}


_SINGLE_INSTANCE_FOCUS_TERMS: dict[str, tuple[str, ...]] = {
    "chrome": ("google chrome", "chrome"),
    "google chrome": ("google chrome", "chrome"),
    "edge": ("microsoft edge", "msedge"),
    "microsoft edge": ("microsoft edge", "msedge"),
    "firefox": ("mozilla firefox", "firefox"),
    "vscode": ("visual studio code", "code"),
    "vs code": ("visual studio code", "code"),
    "sap": ("sap logon", "sap gui", "saplogon", "saplgpad"),
    "sap gui": ("sap logon", "sap gui", "saplogon", "saplgpad"),
    "sap logon": ("sap logon", "sap gui", "saplogon", "saplgpad"),
    "spotify": ("spotify",),
    "discord": ("discord",),
    "whatsapp": ("whatsapp",),
    "teams": ("microsoft teams", "teams"),
}


_SAP_TARGETS = frozenset({"sap", "sap gui", "sap logon"})
_SAP_PROCESS_NAMES = frozenset({
    "saplogon.exe",
    "saplgpad.exe",
    "sapgui.exe",
    "sapshcut.exe",
    "nwbc.exe",
})
_NON_SAP_TITLE_SUFFIXES = (
    " - google chrome",
    " - microsoft edge",
    " - mozilla firefox",
    " - brave",
    " - opera",
    " - vivaldi",
    " - visual studio code",
    " - cursor",
    " - notepad",
    " - file explorer",
    " - powershell",
    " - windows powershell",
)


def _matches_window_target(
    cleaned: str,
    title: str,
    proc_name: str,
    keywords: tuple[str, ...],
) -> bool:
    """Return True if a window matches `target`, preventing unrelated apps from hijacking SAP."""
    proc_low = proc_name.lower()
    title_low = title.lower()
    if cleaned in _SAP_TARGETS:
        if proc_low:
            if proc_low not in _SAP_PROCESS_NAMES and not proc_low.startswith("sap"):
                return False
        elif any(title_low.endswith(sfx) for sfx in _NON_SAP_TITLE_SUFFIXES):
            return False
    return any(k in title_low or k in proc_low for k in keywords)


def _focus_existing_window(target: str) -> tuple[bool, str]:
    """Find a visible non-assistant window matching `target` and bring it cleanly to focus."""
    cleaned = target.strip().lower()
    keywords = _SINGLE_INSTANCE_FOCUS_TERMS.get(cleaned)
    if not keywords:
        return (False, "")
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        matches: list[tuple[int, str]] = []

        @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def _enum_cb(hwnd: int, _lparam: int) -> bool:
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
            if not title:
                return True
            pid = wt.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if win32_input.is_protected_window(int(hwnd), int(pid.value), title):
                return True

            proc_name = ""
            hproc = kernel32.OpenProcess(0x1000, False, int(pid.value))  # PROCESS_QUERY_LIMITED_INFORMATION
            if hproc:
                try:
                    pbuf = ctypes.create_unicode_buffer(512)
                    plen = wt.DWORD(512)
                    if kernel32.QueryFullProcessImageNameW(hproc, 0, pbuf, ctypes.byref(plen)):
                        proc_name = os.path.basename(pbuf.value).lower()
                finally:
                    kernel32.CloseHandle(hproc)

            if _matches_window_target(cleaned, title, proc_name, keywords):
                matches.append((int(hwnd), title))
            return True

        user32.EnumWindows(_enum_cb, 0)
        if not matches:
            return (False, "")

        # For SAP GUI, prefer an active logged-in session window over the "SAP Logon" launcher list
        if cleaned in {"sap", "sap gui", "sap logon"} and len(matches) > 1:
            non_launcher = [m for m in matches if not m[1].lower().startswith("sap logon")]
            if non_launcher:
                matches = non_launcher

        hwnd, title = matches[0]
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        # Briefly tap Alt (0x12 keyup) so Windows allows SetForegroundWindow reliably
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.08)
        return (True, title)
    except Exception:
        return (False, "")


def _set_clipboard_unicode_text(text: str) -> bool:
    """Place UTF-16 text on the Windows clipboard safely for instant Ctrl+V pasting."""
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        data = text.encode("utf-16-le") + b"\x00\x00"
        hmem = kernel32.GlobalAlloc(0x0042, len(data))  # GHND
        if not hmem:
            return False
        ptr = kernel32.GlobalLock(hmem)
        if not ptr:
            kernel32.GlobalFree(hmem)
            return False
        try:
            ctypes.memmove(ptr, data, len(data))
        finally:
            kernel32.GlobalUnlock(hmem)
        if not user32.OpenClipboard(0):
            kernel32.GlobalFree(hmem)
            return False
        try:
            user32.EmptyClipboard()
            if not user32.SetClipboardData(13, hmem):  # CF_UNICODETEXT = 13
                kernel32.GlobalFree(hmem)
                return False
        finally:
            user32.CloseClipboard()
        return True
    except Exception:
        return False


def find_windows_shortcut(query: str) -> str | None:
    """Search Windows Start Menu and Desktop shortcuts (.lnk/.url) for an app name."""
    target_norm = query.strip().lower()
    if not target_norm:
        return None
    search_dirs = [
        os.path.join(os.environ.get("ProgramData", ""), "Microsoft", "Windows", "Start Menu", "Programs"),
        os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs"),
        os.path.join(os.environ.get("USERPROFILE", ""), "Desktop"),
    ]
    candidates: list[tuple[str, str]] = []
    for base in search_dirs:
        if not base or not os.path.isdir(base):
            continue
        for ext in ("*.lnk", "*.url"):
            for path in glob.glob(os.path.join(base, "**", ext), recursive=True):
                stem = os.path.splitext(os.path.basename(path))[0].lower()
                candidates.append((stem, path))

    for stem, path in candidates:
        if stem == target_norm:
            return path
    for stem, path in candidates:
        if target_norm in stem:
            return path
    tokens = [t for t in target_norm.split() if len(t) >= 2]
    if tokens:
        for stem, path in candidates:
            if all(tok in stem for tok in tokens):
                return path
    return None


def _get_foreground_title() -> str | None:
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return None
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value
    except Exception:
        return None


class DesktopToolkit:
    """Executes local Windows actions via pure Win32 SendInput + precision UI grounding."""

    def __init__(
        self,
        *,
        safety: SafetyController,
        client: genai.Client | None = None,
        vision_model: str = "gemini-4-hydrogen",
        fast_brain_model: str = "gemini-3.8-flash",
        grounding_model: str = "gemini-3.5-flash-lite",
        get_monitor_bounds: Callable[[], tuple[int, int, int, int]] | None = None,
        get_monitors: Callable[[], list[MonitorInfo]] | None = None,
        get_screen_tiles: Callable[[], Sequence[MonitorTile]] | None = None,
        input_backend: Any | None = None,
        memory_store: Any | None = None,
        on_target_flash: Callable[[int, int], None] | None = None,
        on_optical_mode: Callable[[str, str], None] | None = None,
        on_presence_mode: Callable[[str], None] | None = None,
    ) -> None:
        self.safety = safety
        self.client = client
        self.vision_model = vision_model
        self.fast_brain_model = fast_brain_model
        self.grounding_model = grounding_model
        self.get_monitor_bounds = get_monitor_bounds
        self.get_monitors = get_monitors
        self.get_screen_tiles = get_screen_tiles
        self.input = input_backend if input_backend is not None else win32_input
        self.memory_store = memory_store
        self.on_target_flash = on_target_flash
        self.on_optical_mode = on_optical_mode
        self.on_presence_mode = on_presence_mode
        self._dedup_lock = threading.Lock()
        self._input_lock = threading.Lock()
        self._recent_actions: dict[str, float] = {}
        self._grounding_cache: dict[tuple[int, str], tuple[float, float, float, int]] = {}

    def _dedup_window(self, name: str) -> float:
        if name in {"open_app", "close_app"}:
            return 4.0
        if name == "browser_task":
            return 2.0
        if name in {"click_element", "type_in_element"}:
            return 0.8
        return 0.0

    def _dedup_key(self, name: str, args: dict[str, Any]) -> str:
        if name == "browser_task":
            return (
                f"browser_task:{str(args.get('action', '')).strip().lower()}:"
                f"{str(args.get('query_or_url', '')).strip().lower()}"
            )
        target = str(args.get("target", "")).strip().lower()
        extra = str(args.get("text", "")).strip() if name == "type_in_element" else ""
        return f"{name}:{target}:{extra}"

    def _active_bounds(self, monitor: int = 0) -> tuple[int, int, int, int]:
        if monitor and int(monitor) >= 1:
            idx = int(monitor)
            mons = self.get_monitors() if self.get_monitors is not None else get_all_monitors()
            for mon in mons:
                if mon.index == idx:
                    return mon.left, mon.top, mon.width, mon.height
            if mons:
                m = mons[min(idx - 1, len(mons) - 1)]
                return m.left, m.top, m.width, m.height
        if self.get_monitor_bounds is not None:
            return self.get_monitor_bounds()
        mons = self.get_monitors() if self.get_monitors is not None else get_all_monitors()
        if mons:
            m = mons[0]
            return m.left, m.top, m.width, m.height
        return 0, 0, 1920, 1080

    async def dispatch(self, name: str, args: dict[str, Any] | None) -> dict[str, Any]:
        """Dispatch an async tool call by name and return a JSON-serializable dict."""
        if self.safety.abort_event.is_set():
            return {"ok": False, "error": "Aborted by emergency safety stop."}
        args = args or {}
        handlers = {
            "open_app": self._open_app,
            "sap_action": self._sap_action,
            "fill_form": self._fill_form,
            "browser_task": self._browser_task,
            "delegate_heavy_task": self._delegate_heavy_task,
            "close_app": self._close_app,
            "click_at_cursor": self._click_at_cursor,
            "click_element": self._click_element,
            "type_in_element": self._type_in_element,
            "run_powershell": self._run_powershell,
            "press_hotkey": self._press_hotkey,
            "press_key": self._press_key,
            "type_text": self._type_text,
            "click_screen": self._click_screen,
            "move_mouse": self._move_mouse,
            "drag_mouse": self._drag_mouse,
            "scroll_screen": self._scroll_screen,
            "get_active_window": self._get_active_window,
            "visual_computer_task": self._visual_computer_task,
            "remember_fact": self._remember_fact,
            "recall_memory": self._recall_memory,
            "save_macro": self._save_macro,
            "run_macro": self._run_macro,
            "list_macros": self._list_macros,
            "set_optical_mode": self._set_optical_mode,
            "set_presence_mode": self._set_presence_mode,
        }
        handler = handlers.get(name)
        if handler is None:
            return {"ok": False, "error": f"Unknown tool: {name}"}
        window = self._dedup_window(name)
        if window > 0.0:
            key = self._dedup_key(name, args)
            now = time.monotonic()
            with self._dedup_lock:
                last = self._recent_actions.get(key)
                if last is not None and (now - last) < window:
                    return {
                        "ok": True,
                        "deduplicated": True,
                        "note": f"Already ran {name} moments ago; do not repeat.",
                    }
                self._recent_actions[key] = now
        def _run_serialized() -> dict[str, Any]:
            with self._input_lock:
                return handler(**args)

        try:
            res = await asyncio.to_thread(_run_serialized)
            if window > 0.0 and not res.get("ok"):
                with self._dedup_lock:
                    self._recent_actions.pop(self._dedup_key(name, args), None)
            return res
        except Exception as exc:
            if window > 0.0:
                with self._dedup_lock:
                    self._recent_actions.pop(self._dedup_key(name, args), None)
            return {"ok": False, "error": str(exc)}

    def _guard_point(self, px: int, py: int) -> str | None:
        """Prevent clicking or dragging onto the assistant's own HUD or host console."""
        hwnd, pid, title = self.input.get_window_at(px, py)
        if self.input.is_protected_window(hwnd, pid, title):
            label = title or "Gemini 4 Live / host console"
            return (
                f"Blocked targeting own window ({label}) at ({px}, {py}). "
                "Verify target window and coordinates before retrying."
            )
        return None

    def _guard_foreground_key(self, keys: list[str] | str) -> str | None:
        """Prevent closing or typing into the assistant's own HUD or host console."""
        hwnd, pid, title = self.input.get_foreground_window_info()
        if not self.input.is_protected_window(hwnd, pid, title):
            return None
        chord = {keys.lower()} if isinstance(keys, str) else {k.lower() for k in keys}
        if isinstance(keys, list) and (
            {"alt", "f4"} <= chord or {"ctrl", "w"} <= chord or {"ctrl", "f4"} <= chord
        ):
            return (
                "Blocked closing the assistant's own window. "
                "Use close_app(target=...) to close a specific app instead."
            )
        return (
            f"Blocked keyboard input while own window ({title or 'console'}) is focused. "
            "Focus the target app window first."
        )

    def _close_app(self, target: str) -> dict[str, Any]:
        cleaned = target.strip()
        lowered = cleaned.lower()
        if not lowered or any(term in lowered for term in _SELF_PROTECTED_TERMS):
            return {"ok": False, "error": f"Refusing to close protected target '{cleaned}'."}
        if lowered in {"explorer", "file explorer"}:
            ps_explorer = (
                "$shell = New-Object -ComObject Shell.Application; "
                "$closed = 0; "
                "foreach ($w in @($shell.Windows())) { "
                "  if ($w.FullName -like '*explorer.exe') { $w.Quit(); $closed++ } "
                "}; "
                "Write-Output $closed"
            )
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_explorer],
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=_CREATE_NO_WINDOW,
            )
            count = int((proc.stdout or "0").strip() or "0")
            return (
                {"ok": True, "closed": "File Explorer windows", "count": count}
                if count > 0
                else {"ok": False, "error": "No File Explorer windows found."}
            )

        proc_name = _CLOSE_PROCESS_ALIASES.get(lowered, lowered.removesuffix(".exe"))
        self_pid = os.getpid()
        ps_script = (
            f"$selfPid = {self_pid}; "
            f"$target = {proc_name!r}; "
            f"$titleHint = {lowered!r}; "
            "$procs = Get-Process | Where-Object { "
            "  $_.Id -ne $selfPid -and "
            "  $_.MainWindowTitle -ne 'Gemini 4 Live' -and "
            "  ($_.ProcessName -ieq $target -or ($_.MainWindowTitle -and $_.MainWindowTitle.ToLower().Contains($titleHint))) "
            "}; "
            "if (-not $procs) { Write-Output 'NONE'; exit 0 }; "
            "$closed = @(); $errors = @(); "
            "foreach ($p in $procs) { "
            "  try { "
            "    if ($p.MainWindowHandle -ne 0) { $null = $p.CloseMainWindow() }; "
            "    Start-Sleep -Milliseconds 300; "
            "    if (-not $p.HasExited) { Stop-Process -Id $p.Id -ErrorAction Stop }; "
            "    $closed += \"$($p.ProcessName):$($p.Id)\" "
            "  } catch { $errors += \"$($p.ProcessName): $($_.Exception.Message)\" } "
            "}; "
            "if ($closed.Count -gt 0) { Write-Output ('CLOSED:' + ($closed -join ',')) } "
            "elseif ($errors.Count -gt 0) { Write-Error ($errors -join '; '); exit 1 }"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=_CREATE_NO_WINDOW,
        )
        out = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()
        if out == "NONE":
            return {"ok": False, "error": f"No running window or process matched '{cleaned}'."}
        if proc.returncode == 0 and out.startswith("CLOSED:"):
            return {"ok": True, "target": cleaned, "closed": out.removeprefix("CLOSED:")}
        if "access is denied" in err.lower():
            return {
                "ok": False,
                "error": f"Access denied closing '{cleaned}' (likely running as Administrator; run run.bat as Administrator).",
            }
        return {"ok": False, "error": err or out or f"Could not close '{cleaned}'."}

    def _locate_on_single_monitor(self, target: str, mon_idx: int) -> tuple[float, float, int]:
        """Run crisp single-monitor visual grounding with per-model timeout and failover."""
        assert self.client is not None
        frame = capture_raw_monitor_jpeg(monitor_index=mon_idx, max_dim=960, quality=70)
        prompt = (
            f"Locate UI element: {target}. "
            "Ignore any window titled 'Gemini 4 Live'. "
            "Return JSON box_2d [ymin, xmin, ymax, xmax] 0..1000."
        )
        candidates: list[str] = []
        for m in (self.grounding_model, self.fast_brain_model, self.vision_model):
            if m and m not in candidates:
                candidates.append(m)

        last_err = ""
        center: tuple[float, float] | None = None
        for model_name in candidates:
            cfg = (
                types.GenerateContentConfig(
                    response_mime_type="application/json",
                    thinking_config=types.ThinkingConfig(
                        thinking_level=types.ThinkingLevel.MINIMAL
                    ),
                )
                if "flash-lite" in model_name
                else types.GenerateContentConfig(response_mime_type="application/json")
            )
            try:
                def _call(m=model_name, c=cfg):
                    return self.client.models.generate_content(
                        model=m,
                        contents=[
                            types.Part.from_bytes(data=frame.jpeg_bytes, mime_type="image/jpeg"),
                            prompt,
                        ],
                        config=c,
                    )

                with ThreadPoolExecutor(max_workers=1) as ex:
                    resp = ex.submit(_call).result(timeout=7.0)
                center = parse_box_2d_center(resp.text or "")
                if center is not None:
                    break
            except FutureTimeoutError:
                last_err = f"{model_name} timed out"
            except Exception as exc:
                last_err = str(exc)

        if center is None:
            raise ValueError(
                last_err or f"Could not find UI element '{target}' on monitor {mon_idx}."
            )
        used_mon = frame.monitors[0].index if frame.monitors else mon_idx
        return center[0], center[1], used_mon

    def _locate_ui_element(self, target: str, monitor: int = 1) -> tuple[float, float, int]:
        """Locate a UI element on a clean monitor screenshot, auto-falling back across monitors."""
        if self.client is None:
            raise RuntimeError("Gemini client unavailable for visual grounding.")
        mon_idx = max(1, int(monitor or 1))
        cache_key = (mon_idx, target.strip().lower())
        now = time.monotonic()
        cached = self._grounding_cache.get(cache_key)
        if cached is not None and (now - cached[0]) <= 2.0:
            return cached[1], cached[2], cached[3]

        try:
            cx, cy, used_mon = self._locate_on_single_monitor(target, mon_idx)
        except Exception as first_exc:
            other_mons: list[int] = []
            try:
                mons = self.get_monitors() if self.get_monitors is not None else get_all_monitors()
                other_mons = [m.index for m in mons if m.index != mon_idx]
            except Exception:
                pass
            found = None
            for alt in other_mons:
                try:
                    found = self._locate_on_single_monitor(target, alt)
                    break
                except Exception:
                    continue
            if found is None:
                raise first_exc
            cx, cy, used_mon = found

        self._grounding_cache[cache_key] = (time.monotonic(), cx, cy, used_mon)
        return cx, cy, used_mon

    def _click_pixel(
        self,
        px: int,
        py: int,
        monitor: int,
        button: str = "left",
        clicks: int = 1,
    ) -> dict[str, Any]:
        guard = self._guard_point(px, py)
        if guard:
            return {"ok": False, "error": guard}
        btn = (button or "left").strip().lower()
        cnt = max(1, int(clicks or 1))
        if self.on_target_flash is not None:
            try:
                self.on_target_flash(int(px), int(py))
            except Exception:
                pass
        err = self.input.mouse_click(px, py, button=btn, clicks=cnt)
        if err:
            return {"ok": False, "error": err}
        return {"ok": True, "monitor": monitor, "x": px, "y": py, "button": btn, "clicks": cnt}

    def _click_at_cursor(self, button: str = "left", clicks: int = 1) -> dict[str, Any]:
        """Click exactly at the user's current physical mouse cursor position."""
        px, py = self.input.get_cursor_pos()
        res = self._click_pixel(px, py, monitor=0, button=button, clicks=clicks)
        res["at_cursor"] = True
        return res

    def _click_element(
        self,
        target: str,
        monitor: int = 1,
        button: str = "left",
        clicks: int = 1,
        x_norm: float | None = None,
        y_norm: float | None = None,
    ) -> dict[str, Any]:
        if x_norm is not None and y_norm is not None:
            tiles = self.get_screen_tiles() if self.get_screen_tiles is not None else ()
            if tiles:
                mapped = composite_norm_to_pixel(
                    float(x_norm),
                    float(y_norm),
                    tiles,
                    fallback_monitor=max(1, int(monitor or 1)),
                )
                if mapped is not None:
                    px, py, used_mon = mapped
                    res = self._click_pixel(px, py, used_mon, button=button, clicks=clicks)
                    res["target"] = target
                    res["coord_mode"] = "composite"
                    return res
            res = self._click_screen(
                float(x_norm),
                float(y_norm),
                monitor=max(1, int(monitor or 1)),
                button=button or "left",
                clicks=clicks or 1,
            )
            res["target"] = target
            res["coord_mode"] = "monitor"
            return res

        cx_norm, cy_norm, used_mon = self._locate_ui_element(target, monitor=monitor)
        res = self._click_screen(
            cx_norm,
            cy_norm,
            monitor=used_mon,
            button=button or "left",
            clicks=clicks or 1,
        )
        res["target"] = target
        res["coord_mode"] = "grounded"
        return res

    def _type_in_element(
        self,
        target: str,
        text: str,
        monitor: int = 1,
        press_enter: bool = False,
        x_norm: float | None = None,
        y_norm: float | None = None,
        clear_first: bool = False,
    ) -> dict[str, Any]:
        click_res = self._click_element(
            target,
            monitor=monitor,
            button="left",
            clicks=1,
            x_norm=x_norm,
            y_norm=y_norm,
        )
        if not click_res.get("ok"):
            return click_res
        time.sleep(0.02)
        if clear_first:
            self.input.press_hotkey(["ctrl", "a"])
            time.sleep(0.02)
            self.input.press_key("backspace", presses=1)
            time.sleep(0.02)
        type_res = self._type_text(text, press_enter=press_enter)
        type_res["target"] = target
        type_res["clicked_at"] = [click_res.get("x"), click_res.get("y")]
        return type_res

    def _open_app(self, target: str) -> dict[str, Any]:
        cleaned = target.strip()
        if cleaned.startswith(("http://", "https://", "ms-settings:")):
            if cleaned.startswith("ms-settings:"):
                os.startfile(cleaned)  # type: ignore[attr-defined]
            else:
                webbrowser.open(cleaned)
            return {"ok": True, "opened": cleaned}

        resolved = _APP_ALIASES.get(cleaned.lower(), cleaned)
        if resolved.startswith("ms-settings:"):
            os.startfile(resolved)  # type: ignore[attr-defined]
            return {"ok": True, "opened": resolved}

        focused, win_title = _focus_existing_window(cleaned)
        if focused:
            return {"ok": True, "focused_existing": True, "window": win_title}

        exe_path = shutil.which(resolved) or find_windows_shortcut(resolved) or resolved
        try:
            os.startfile(exe_path)  # type: ignore[attr-defined]
            time.sleep(0.25)
            return {"ok": True, "opened": exe_path}
        except OSError:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", f"Start-Process {resolved!r}"],
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=_CREATE_NO_WINDOW,
            )
            if proc.returncode == 0:
                time.sleep(0.25)
                return {"ok": True, "launched": resolved}
            return {
                "ok": False,
                "error": proc.stderr.strip() or f"Could not launch '{cleaned}'.",
            }

    def _sap_action(self, action: str, value: str = "") -> dict[str, Any]:
        """Execute dedicated SAP GUI actions cleanly on the active SAP session window."""
        act = str(action or "").strip().lower()
        focused, win_title = _focus_existing_window("sap")
        if not focused:
            return {"ok": False, "error": "No running SAP GUI window found. Open/log into SAP first."}

        key_map = {
            "execute": ("press_key", "f8"),
            "run": ("press_key", "f8"),
            "matchcode": ("press_key", "f4"),
            "f4": ("press_key", "f4"),
            "search_help": ("press_key", "f4"),
            "back": ("press_key", "f3"),
            "cancel": ("press_key", "f12"),
            "save": ("hotkey", ["ctrl", "s"]),
        }
        if act == "run_tcode":
            tcode = str(value or "").strip().upper()
            if not tcode:
                return {"ok": False, "error": "Transaction code (T-code) is required."}
            cmd = tcode if tcode.startswith("/") else f"/n{tcode}"
            guard = self._guard_foreground_key(["ctrl", "/"])
            if guard:
                return {"ok": False, "error": guard}
            self.input.press_hotkey(["ctrl", "/"])
            time.sleep(0.08)
            self.input.press_hotkey(["ctrl", "a"])
            time.sleep(0.03)
            self.input.type_unicode_text(cmd, press_enter=True)
            time.sleep(0.25)
            return {"ok": True, "action": "run_tcode", "tcode": cmd, "window": win_title}

        mapped = key_map.get(act)
        if mapped is None:
            return {"ok": False, "error": f"Unknown SAP action: {action}"}
        kind, payload = mapped
        if kind == "hotkey":
            guard = self._guard_foreground_key(payload)
            if guard:
                return {"ok": False, "error": guard}
            self.input.press_hotkey(payload)
        else:
            guard = self._guard_foreground_key([payload])
            if guard:
                return {"ok": False, "error": guard}
            self.input.press_key(str(payload), presses=1)
        return {"ok": True, "action": act, "window": win_title}

    def _fill_form(
        self,
        fields: list[dict[str, Any]],
        monitor: int = 1,
        submit_key: str = "",
    ) -> dict[str, Any]:
        """Fill multiple form fields strictly sequentially so mouse/keyboard never collide."""
        if not fields:
            return {"ok": False, "error": "No fields provided."}
        results: list[dict[str, Any]] = []
        default_mon = max(1, int(monitor or 1))
        for item in fields:
            if self.safety.abort_event.is_set():
                return {"ok": False, "error": "Aborted by emergency safety stop.", "filled": results}
            target = str(item.get("target", "")).strip()
            value = str(item.get("value", ""))
            if not target:
                return {"ok": False, "error": "Each field must include a 'target' label.", "filled": results}
            f_mon = max(1, int(item.get("monitor") or default_mon))
            x_norm = item.get("x_norm")
            y_norm = item.get("y_norm")
            clear_first = bool(item.get("clear_first", True))
            res = self._type_in_element(
                target=target,
                text=value,
                monitor=f_mon,
                press_enter=False,
                x_norm=float(x_norm) if x_norm is not None else None,
                y_norm=float(y_norm) if y_norm is not None else None,
                clear_first=clear_first,
            )
            results.append({"target": target, "value": value, "ok": bool(res.get("ok")), "error": res.get("error")})
            if not res.get("ok"):
                return {
                    "ok": False,
                    "error": f"Stopped at '{target}': {res.get('error')}",
                    "filled": results,
                }
            time.sleep(0.06)

        submitted = False
        sub = str(submit_key or "").strip().lower()
        if sub:
            guard = self._guard_foreground_key([sub])
            if guard:
                return {"ok": False, "error": guard, "filled": results}
            self.input.press_key(sub, presses=1)
            submitted = True
        return {"ok": True, "filled": results, "submitted_key": sub if submitted else ""}

    def _browser_task(
        self,
        action: str = "new_tab_search",
        query_or_url: str = "",
        browser: str = "chrome",
    ) -> dict[str, Any]:
        """Focus existing browser cleanly and run new-tab / search / close-tab without duplicating windows."""
        act = str(action or "new_tab_search").strip().lower()
        browser_name = str(browser or "chrome").strip().lower()
        if browser_name not in {"chrome", "google chrome", "edge", "microsoft edge", "firefox"}:
            browser_name = "chrome"

        focused, win_title = _focus_existing_window(browser_name)
        launched = False
        if not focused:
            open_res = self._open_app(browser_name)
            if not open_res.get("ok"):
                return open_res
            launched = True
            for _ in range(18):
                time.sleep(0.15)
                focused, win_title = _focus_existing_window(browser_name)
                if focused:
                    break

        if act == "focus":
            return {"ok": True, "action": "focus", "window": win_title or browser_name}

        if act == "close_tab":
            guard = self._guard_foreground_key(["ctrl", "w"])
            if guard:
                return {"ok": False, "error": guard}
            self.input.press_hotkey(["ctrl", "w"])
            return {"ok": True, "action": "close_tab", "window": win_title}

        # Open a brand-new tab via Ctrl+T so the previous tab is NEVER overwritten!
        guard = self._guard_foreground_key(["ctrl", "t"])
        if guard:
            return {"ok": False, "error": guard}
        self.input.press_hotkey(["ctrl", "t"])
        time.sleep(0.14)

        cleaned_query = str(query_or_url or "").strip()
        if act in {"new_tab_search", "search", "open_url"} and cleaned_query:
            self.input.type_unicode_text(cleaned_query, press_enter=True)
            return {
                "ok": True,
                "action": act,
                "query_or_url": cleaned_query,
                "window": win_title or browser_name,
                "opened_new_window": launched,
            }
        return {
            "ok": True,
            "action": "new_tab",
            "window": win_title or browser_name,
            "opened_new_window": launched,
        }

    def _delegate_heavy_task(
        self,
        task: str,
        preferred_model: str = "auto",
        paste_into_active_window: bool = False,
        save_path: str = "",
    ) -> dict[str, Any]:
        """Delegate heavy reasoning/coding/scripting to Gemini 4 Hydrogen or Gemini 3.8 Flash."""
        if self.client is None:
            return {"ok": False, "error": "Gemini client unavailable for model delegation."}
        prompt = str(task or "").strip()
        if not prompt:
            return {"ok": False, "error": "Empty task provided."}

        pref = str(preferred_model or "auto").strip().lower()
        if pref == "gemini-3.8-flash":
            candidates = [self.fast_brain_model, self.vision_model]
        else:
            candidates = [self.vision_model, self.fast_brain_model]

        last_err = ""
        text = ""
        used_model = ""
        for model_name in candidates:
            if not model_name:
                continue
            try:
                resp = self.client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                )
                candidate_text = (getattr(resp, "text", None) or "").strip()
                if candidate_text:
                    text = candidate_text
                    used_model = model_name
                    break
            except Exception as exc:
                last_err = str(exc)

        if not text:
            return {
                "ok": False,
                "error": last_err or "Delegated brain model returned empty output.",
            }

        saved_to = ""
        if save_path and str(save_path).strip():
            target_file = Path(str(save_path).strip()).expanduser()
            target_file.parent.mkdir(parents=True, exist_ok=True)
            target_file.write_text(text, encoding="utf-8")
            saved_to = str(target_file)

        pasted = False
        if paste_into_active_window:
            guard = self._guard_foreground_key(["ctrl", "v"])
            if guard:
                return {"ok": False, "error": guard, "model_used": used_model}
            if self.input is win32_input and _set_clipboard_unicode_text(text):
                self.input.press_hotkey(["ctrl", "v"])
                pasted = True
            else:
                self.input.type_unicode_text(text, press_enter=False)
                pasted = True

        return {
            "ok": True,
            "model_used": used_model,
            "chars": len(text),
            "pasted": pasted,
            "saved_to": saved_to,
            "result": text[:6000],
        }

    def _run_powershell(self, command: str) -> dict[str, Any]:
        if is_destructive_command(command):
            allowed = self.safety.confirm_action(f"PowerShell: {command}")
            if not allowed:
                return {"ok": False, "error": "Action declined or cancelled by safety policy."}
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=_CREATE_NO_WINDOW,
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": proc.stdout.strip()[:2000],
            "stderr": proc.stderr.strip()[:1000],
        }

    def _press_hotkey(self, keys: list[str]) -> dict[str, Any]:
        cleaned = [str(k).strip().lower() for k in (keys or []) if str(k).strip()]
        if not cleaned:
            return {"ok": False, "error": "No keys provided."}
        guard = self._guard_foreground_key(cleaned)
        if guard:
            return {"ok": False, "error": guard}
        self.input.press_hotkey(cleaned)
        return {"ok": True, "keys": cleaned}

    def _press_key(self, key: str, presses: int = 1) -> dict[str, Any]:
        cleaned = str(key).strip().lower()
        guard = self._guard_foreground_key(cleaned)
        if guard:
            return {"ok": False, "error": guard}
        count = max(1, int(presses or 1))
        self.input.press_key(cleaned, presses=count)
        return {"ok": True, "key": cleaned, "presses": count}

    def _type_text(self, text: str, press_enter: bool = False) -> dict[str, Any]:
        guard = self._guard_foreground_key("type_text")
        if guard:
            return {"ok": False, "error": guard}
        self.input.type_unicode_text(text, press_enter=bool(press_enter))
        return {"ok": True, "typed_chars": len(text), "pressed_enter": bool(press_enter)}

    def _click_screen(
        self,
        x_norm: float,
        y_norm: float,
        monitor: int = 1,
        button: str = "left",
        clicks: int = 1,
    ) -> dict[str, Any]:
        mon = int(monitor or 1)
        left, top, width, height = self._active_bounds(mon)
        px, py = norm_to_pixel(x_norm, y_norm, width, height, left=left, top=top)
        return self._click_pixel(px, py, mon, button=button, clicks=clicks)

    def _move_mouse(self, x_norm: float, y_norm: float, monitor: int = 1) -> dict[str, Any]:
        mon = int(monitor or 1)
        left, top, width, height = self._active_bounds(mon)
        px, py = norm_to_pixel(x_norm, y_norm, width, height, left=left, top=top)
        guard = self._guard_point(px, py)
        if guard:
            return {"ok": False, "error": guard}
        err = self.input.move_cursor(px, py)
        if err:
            return {"ok": False, "error": err}
        return {"ok": True, "monitor": mon, "x": px, "y": py}

    def _drag_mouse(
        self,
        start_x_norm: float,
        start_y_norm: float,
        end_x_norm: float,
        end_y_norm: float,
        monitor: int = 1,
        button: str = "left",
    ) -> dict[str, Any]:
        mon = int(monitor or 1)
        left, top, width, height = self._active_bounds(mon)
        sx, sy = norm_to_pixel(start_x_norm, start_y_norm, width, height, left=left, top=top)
        ex, ey = norm_to_pixel(end_x_norm, end_y_norm, width, height, left=left, top=top)
        guard = self._guard_point(sx, sy) or self._guard_point(ex, ey)
        if guard:
            return {"ok": False, "error": guard}
        btn = (button or "left").strip().lower()
        err = self.input.mouse_drag(sx, sy, ex, ey, button=btn)
        if err:
            return {"ok": False, "error": err}
        return {"ok": True, "monitor": mon, "start": [sx, sy], "end": [ex, ey], "button": btn}

    def _scroll_screen(self, direction: str, amount: int = 5) -> dict[str, Any]:
        raw_amt = abs(int(amount or 5))
        ticks = max(1, raw_amt // 80 if raw_amt >= 80 else raw_amt)
        self.input.mouse_scroll(direction, ticks=ticks)
        return {"ok": True, "direction": direction.strip().lower(), "ticks": ticks}

    def _get_active_window(self) -> dict[str, Any]:
        mons = self.get_monitors() if self.get_monitors is not None else get_all_monitors()
        left, top, width, height = self._active_bounds()
        return {
            "ok": True,
            "title": _get_foreground_title(),
            "monitor_left": left,
            "monitor_top": top,
            "screen_width": width,
            "screen_height": height,
            "monitors": [
                {
                    "monitor": m.index,
                    "left": m.left,
                    "top": m.top,
                    "width": m.width,
                    "height": m.height,
                    "primary": m.is_primary,
                }
                for m in mons
            ],
        }

    def _execute_computer_use_action(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        """Map Gemini Computer Use predefined actions to local Win32 SendInput calls."""
        if name in {"click_at", "double_click_at", "right_click_at"}:
            return self._click_screen(
                args.get("x", 0),
                args.get("y", 0),
                button="right" if name == "right_click_at" else "left",
                clicks=2 if name == "double_click_at" else 1,
            )
        if name == "type_text_at":
            click_res = self._click_screen(args.get("x", 0), args.get("y", 0))
            if not click_res.get("ok"):
                return click_res
            return self._type_text(
                args.get("text", ""),
                press_enter=bool(args.get("press_enter", False)),
            )
        if name == "key_combination":
            keys = args.get("keys", [])
            if isinstance(keys, str):
                keys = [k.strip() for k in keys.split("+")]
            return self._press_hotkey(keys)
        if name == "scroll_document":
            return self._scroll_screen(
                args.get("direction", "down"),
                int(args.get("magnitude", 5)),
            )
        if name == "open_web_browser":
            return self._open_app(args.get("url", "https://www.google.com"))
        return {"ok": False, "error": f"Unhandled computer_use action: {name}"}

    def _visual_computer_task(self, goal: str, max_steps: int = 6) -> dict[str, Any]:
        """Run a multi-turn screenshot->action loop via Gemini Computer Use fallback."""
        if self.client is None:
            return {"ok": False, "error": "Gemini client unavailable for visual fallback."}
        frame = capture_screen_jpeg(max_dim=1280, quality=80)
        b64_img = base64.b64encode(frame.jpeg_bytes).decode("ascii")
        interaction = self.client.interactions.create(
            model=self.vision_model,
            input=[
                {"type": "text", "text": f"Complete this desktop UI goal: {goal}"},
                {"type": "image", "data": b64_img, "mime_type": "image/jpeg"},
            ],
            tools=[{"type": "computer_use", "environment": "desktop"}],
        )

        actions_taken: list[str] = []
        for _ in range(max_steps):
            if self.safety.abort_event.is_set():
                return {"ok": False, "error": "Aborted during visual task.", "actions": actions_taken}
            calls = [
                step for step in (getattr(interaction, "steps", None) or [])
                if getattr(step, "type", None) == "function_call"
            ]
            if not calls:
                break

            results_payload: list[dict[str, Any]] = []
            for call in calls:
                res = self._execute_computer_use_action(
                    call.name,
                    dict(call.arguments or {}),
                )
                actions_taken.append(f"{call.name}({call.arguments}) -> {res.get('ok')}")
                next_frame = capture_screen_jpeg(max_dim=1280, quality=80)
                next_b64 = base64.b64encode(next_frame.jpeg_bytes).decode("ascii")
                results_payload.append(
                    {
                        "type": "function_result",
                        "call_id": call.id,
                        "name": call.name,
                        "result": [
                            {"type": "text", "text": str(res)},
                            {"type": "image", "data": next_b64, "mime_type": "image/jpeg"},
                        ],
                    }
                )

            interaction = self.client.interactions.create(
                model=self.vision_model,
                previous_interaction_id=interaction.id,
                input=results_payload,
                tools=[{"type": "computer_use", "environment": "desktop"}],
            )

        return {
            "ok": True,
            "summary": getattr(interaction, "output_text", "") or "Visual steps completed.",
            "actions_taken": actions_taken,
        }

    def _get_memory_store(self) -> Any:
        if self.memory_store is None:
            from memory_macros import MemoryMacroStore

            self.memory_store = MemoryMacroStore()
        return self.memory_store

    def _remember_fact(self, key: str, value: str) -> dict[str, Any]:
        return self._get_memory_store().remember(key, value)

    def _recall_memory(self, query: str = "") -> dict[str, Any]:
        items = self._get_memory_store().recall(query)
        return {"ok": True, "count": len(items), "items": items}

    def _save_macro(self, name: str, steps_json: str, description: str = "") -> dict[str, Any]:
        try:
            steps = json.loads(steps_json)
        except json.JSONDecodeError as exc:
            return {"ok": False, "error": f"Invalid steps_json: {exc}"}
        return self._get_memory_store().save_macro(name, steps, description=description)

    def _list_macros(self) -> dict[str, Any]:
        macros = self._get_memory_store().list_macros()
        return {"ok": True, "count": len(macros), "macros": macros}

    def _run_macro(self, name: str) -> dict[str, Any]:
        store = self._get_memory_store()
        macro = store.get_macro(name)
        if macro is None:
            return {"ok": False, "error": f"Macro '{name}' not found."}
        allowed_handlers = {
            "open_app": self._open_app,
            "sap_action": self._sap_action,
            "fill_form": self._fill_form,
            "browser_task": self._browser_task,
            "close_app": self._close_app,
            "click_element": self._click_element,
            "type_in_element": self._type_in_element,
            "press_hotkey": self._press_hotkey,
            "press_key": self._press_key,
            "type_text": self._type_text,
            "scroll_screen": self._scroll_screen,
            "run_powershell": self._run_powershell,
        }
        step_results: list[dict[str, Any]] = []
        for idx, step in enumerate(macro["steps"], start=1):
            if self.safety.abort_event.is_set():
                return {"ok": False, "error": "Aborted by safety stop.", "steps": step_results}
            tool_name = str(step.get("tool", "")).strip()
            tool_args = dict(step.get("args") or {})
            if tool_name == "wait":
                secs = max(0.0, min(10.0, float(tool_args.get("seconds", 0.5))))
                time.sleep(secs)
                step_results.append({"step": idx, "tool": "wait", "ok": True, "seconds": secs})
                continue
            fn = allowed_handlers.get(tool_name)
            if fn is None:
                return {
                    "ok": False,
                    "error": f"Step {idx}: unsupported macro tool '{tool_name}'.",
                    "steps": step_results,
                }
            res = fn(**tool_args)
            step_results.append({"step": idx, "tool": tool_name, "ok": bool(res.get("ok")), "result": res})
            if not res.get("ok"):
                return {
                    "ok": False,
                    "error": f"Macro '{macro['name']}' stopped at step {idx} ({tool_name}): {res.get('error')}",
                    "steps": step_results,
                }
            time.sleep(0.15)
        return {"ok": True, "macro": macro["name"], "steps_executed": len(step_results), "steps": step_results}

    def _set_optical_mode(self, mode: str, reason: str = "user_command") -> dict[str, Any]:
        cleaned = str(mode or "standard").strip().lower()
        if cleaned not in {"standard", "awakened"}:
            return {"ok": False, "error": f"Invalid optical mode '{mode}'. Use 'standard' or 'awakened'."}
        if self.on_optical_mode is not None:
            self.on_optical_mode(cleaned, str(reason or "user_command").strip())
        return {"ok": True, "mode": cleaned, "reason": str(reason or "user_command").strip()}

    def _set_presence_mode(self, mode: str) -> dict[str, Any]:
        from config import PRESENCE_MODES

        cleaned = str(mode or "active").strip().lower()
        if cleaned not in PRESENCE_MODES:
            return {"ok": False, "error": f"Invalid presence mode '{mode}'. Allowed: {', '.join(PRESENCE_MODES)}."}
        if self.on_presence_mode is not None:
            self.on_presence_mode(cleaned)
        return {"ok": True, "presence_mode": cleaned}
