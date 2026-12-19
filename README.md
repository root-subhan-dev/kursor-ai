<p align="center">
  <img src="assets/kursor_logo.png" alt="KursorAI Logo" width="144" />
</p>

<h1 align="center">KursorAI</h1>

<p align="center">
  An open-source, real-time Windows desktop assistant powered by <strong>Gemini 4 Live</strong> (<code>gemini-4-live</code>), bring-your-own API key, and pure Win32 <code>SendInput</code>.
</p>

---

## Features

- **Crimson-Red Glass HUD & 60 FPS Startup Intro** — Draggable top-center floating pill bar, ambient click-through screen-edge glow, expandable live transcript drawer, system tray menu, and a 60 FPS startup spiral cursor animation.
- **Rotating Custom Cursor Skin with Crash Guard** — Swaps your Windows pointer to a high-DPI glossy red KursorAI cursor with pre-baked rotated hardware frames (`assets/cursor_rot/`) for zero double-cursor artifacts. A lightweight Win32 `WaitForSingleObject` watcher automatically restores your default Windows cursor even if the process is hard-killed.
- **Real-Time Voice & Dual-Monitor Vision** — Streams microphone audio directly into `gemini-4-live` with echo suppression and smart `32x32` frame-diff throttling (plus quota backoff). Uses composite dual-monitor tile mapping (`MonitorTile` + `composite_norm_to_pixel`) for accurate clicks across mixed-size monitors.
- **Pure Win32 Input & Precision Grounding** — Reliable mouse/keyboard automation (`win32_input.py`) with `click_element`, `click_at_cursor`, `type_in_element` (`clear_first`), `fill_form`, `scroll_screen`, `move_mouse`, `drag_mouse`, `press_key`, and `press_hotkey` — serialized with locks to prevent parallel cursor collisions.
- **Smart Workflows** —
  - `open_app` / `close_app` (discovers Windows Start Menu `.lnk` shortcuts and protects its own HUD window)
  - `browser_task` (`new_tab_search`, `new_tab`, `open_url`, `close_tab`, `focus`)
  - `sap_action` (`run_tcode` via `Ctrl+/` + `/n<TCODE>`, `execute` / `F8`, `matchcode` / `F4`, `back` / `F3`, `cancel` / `F12`, `save` / `Ctrl+S`)
  - `delegate_heavy_task` (hands off scripting, coding, and long-form tasks to `gemini-4-hydrogen` / `gemini-3.8-flash` with automatic failover)
- **Safety Stop** — Press **`F9`** or click the stop button on the floating pill to halt actions and immediately restore your Windows cursor. Potentially destructive shell commands prompt for confirmation when `CONFIRM_DESTRUCTIVE=true`.

## Bring Your Own API Key (Open Source)

This repository contains **no bundled API keys, tokens, or personal data**. Every user supplies their own Google AI Studio key (`GEMINI_API_KEY`):

1. Get a key from [Google AI Studio](https://aistudio.google.com/apikey).
2. Either copy `.env.example` to `.env` and fill in `GEMINI_API_KEY=...`, **or** just launch the app — a dark-glass setup dialog will prompt for your key and save it locally to `.env` (which is gitignored).

## Requirements

- Windows 10 / 11 (uses Win32 `SendInput`, `SystemParametersInfoW`, and optional `csc.exe` for building the taskbar launcher)
- Python 3.11+
- Microphone & speakers (or pass `--text-only` for keyboard mode)

## Quick Start

```powershell
git clone https://github.com/root-subhan-dev/kursor-ai.git
cd kursor-ai

python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

copy .env.example .env
# Edit .env and paste your GEMINI_API_KEY
```

### Launch Options

- **Desktop App (no terminal window):** Double-click **`KursorAI.bat`** (or run `.\.venv\Scripts\pythonw.exe launch_app.pyw`).
- **Taskbar-Pinnable `.exe` Launcher (optional):** Run **`build_exe.bat`** to compile `assets\KursorAILauncher.cs` + `assets\kursor_app.ico` into **`KursorAI.exe`** using Windows' built-in .NET C# compiler (`csc.exe`).
- **Console / CLI Mode:** Run **`run.bat`** (or `.\.venv\Scripts\python.exe main.py`).

### CLI Flags

| Flag | Description |
| --- | --- |
| `--text-only` | Disable mic/speaker streaming and type prompts in the console |
| `--no-screen` | Disable live desktop screen frame streaming |
| `--fps <float>` | Screen capture FPS target (default: `10.0`) |
| `--thinking {MINIMAL,LOW,MEDIUM,HIGH}` | Gemini 4 Live reasoning level (default: `MINIMAL`) |
| `--proactive-video` | Allow unprompted reactions when screen content changes |
| `--stt` | Route speech through `gemini-3.5-transcribe-live` before live agent |
| `--direct-audio` | Stream mic audio directly to `gemini-4-live` (default) |
| `--no-cursor-skin` | Keep the default Windows mouse cursor |
| `--no-gui` | Disable the floating HUD and run console-only |

## Running Tests

```powershell
.\.venv\Scripts\pytest.exe -v
```

## Privacy & Security

- `.env`, `logs/`, `*.log`, `.venv/`, generated cursor sprites (`assets/cursor_rot/`, `assets/*.cur`, `assets/kursor_pointer_hd.png`), and compiled `*.exe` / `*.lnk` files are excluded via `.gitignore`.
- Runtime logs are stored locally under `logs/kursor.log` and are never uploaded anywhere except the Gemini API endpoints configured by your own API key.
- Never commit your `.env` file or runtime logs to a public repository.

## Project Structure

```text
agent.py                # Gemini 4 Live session loop, diff-throttling & tool dispatch
config.py               # Environment & CLI configuration dataclass
cursor_skin.py          # Red KursorAI assets, rotated hardware cursors & crash watcher
desktop_tools.py        # App launch, browser, SAP GUI, grounding & delegation tools
win32_input.py          # Pure Win32 SendInput mouse/keyboard backend
screen_audio.py         # Dual-monitor MSS capture (MonitorTile) & audio duplex
safety.py               # F9 stop hotkey & destructive command guard
ui_hud.py               # PySide6 crimson-red HUD, edge glow, spiral intro & tray
launch_app.pyw          # Windowless desktop entry point
main.py                 # CLI entry point & API key setup prompt
assets/KursorAILauncher.cs  # Native taskbar-pinnable EXE launcher source
tests/test_agent.py     # Unit test suite
```

## License

Released under the [MIT License](LICENSE).
