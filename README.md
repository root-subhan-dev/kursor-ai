<p align="center">
  <img src="assets/promo/hero-banner.jpg" alt="KursorAI — Real-Time Voice & Vision Desktop Agent for Windows" width="100%" />
</p>

<h1 align="center">KursorAI</h1>

<p align="center">
  <strong>Control Windows at the speed of voice.</strong><br />
  An open-source, real-time desktop assistant powered by <strong>Gemini 4 Live</strong> (<code>gemini-4-live</code>), bring-your-own API key, and pure Win32 <code>SendInput</code>.
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-E11D48?style=for-the-badge" alt="MIT License" /></a>
  <a href="https://github.com/root-subhan-dev/kursor-ai/releases/latest"><img src="https://img.shields.io/github/v/release/root-subhan-dev/kursor-ai?style=for-the-badge&color=BE123C&label=Release" alt="Latest Release" /></a>
  <img src="https://img.shields.io/badge/Platform-Windows%2010%20%7C%2011-0F172A?style=for-the-badge&logo=windows&logoColor=FB7185" alt="Windows 10/11" />
  <img src="https://img.shields.io/badge/Python-3.11%2B-0F172A?style=for-the-badge&logo=python&logoColor=FB7185" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Gemini-4%20Live-BE123C?style=for-the-badge&logo=googlegemini&logoColor=white" alt="Gemini 4 Live" />
  <img src="https://img.shields.io/badge/API%20Key-BYOK-1E1B24?style=for-the-badge&logo=keycdn&logoColor=FB7185" alt="Bring Your Own Key" />
  <a href="https://github.com/root-subhan-dev/kursor-ai/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/root-subhan-dev/kursor-ai/ci.yml?branch=main&style=for-the-badge&label=CI" alt="CI Status" /></a>
</p>

<p align="center">
  <a href="#how-it-works">How It Works</a> &nbsp;·&nbsp;
  <a href="#visual-showcase">Showcase</a> &nbsp;·&nbsp;
  <a href="#features">Features</a> &nbsp;·&nbsp;
  <a href="#architecture">Architecture</a> &nbsp;·&nbsp;
  <a href="#quick-start">Quick Start</a> &nbsp;·&nbsp;
  <a href="#releases--packages">Releases</a> &nbsp;·&nbsp;
  <a href="#gui-settings--cli-flags">GUI &amp; CLI Flags</a> &nbsp;·&nbsp;
  <a href="#privacy--security">Privacy</a>
</p>

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<h2 id="how-it-works" align="center">How It Works</h2>

<p align="center">
  <img src="assets/promo/workflow-showcase.jpg" alt="KursorAI 4-Stage Workflow: Voice, Vision, Precision Action, Safety Guard" width="100%" />
</p>

| 1 · Live Voice | 2 · Live Vision | 3 · Precision Action | 4 · Safety Guard |
| :--- | :--- | :--- | :--- |
| Duplex mic streaming directly to `gemini-4-live` with echo suppression & optional `gemini-3.5-transcribe-live` STT | Multi-monitor screen capture with `32×32` grayscale diff throttling & quota-safe backoff | Pure Win32 `SendInput` mouse & keyboard automation, lock-serialized to eliminate cursor collisions | Dedicated **`F9`** abort hotkey, destructive-command prompt, self-window shield & cursor crash watcher |

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<h2 id="visual-showcase" align="center">Visual Showcase</h2>

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="assets/promo/cursor-showcase.jpg" alt="KursorAI 60 FPS Spiral Launch and Rotating Cursor Skin" width="100%" />
      <h3 align="center">60 FPS Spiral Intro &amp; Rotating Cursor</h3>
      <p align="center">
        Launches from the glossy crimson cloud emblem along a spring-physics spiral curve right to your pointer. Uses 24 pre-baked rotated hardware <code>.cur</code> frames for razor-sharp motion with <strong>zero double-cursor artifacts</strong> — backed by a zero-CPU Win32 <code>WaitForSingleObject</code> watcher that restores your default cursor even on a hard kill.
      </p>
    </td>
    <td width="50%" valign="top">
      <img src="assets/promo/dual-monitor-showcase.jpg" alt="KursorAI Dual-Monitor Composite Coordinate Targeting" width="100%" />
      <h3 align="center">Mixed-Size Dual-Monitor Precision</h3>
      <p align="center">
        No more off-by-hundreds-of-pixels misclicks across asymmetric screens. <code>MonitorTile</code> + <code>composite_norm_to_pixel()</code> maps stacked monitor views directly to exact native pixel coordinates — with cross-monitor fallback grounding whenever a target lives on your other display.
      </p>
    </td>
  </tr>
</table>

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<h2 id="features" align="center">Built for Real Desktop Work</h2>

| Capability | What It Does |
| :--- | :--- |
| **Crimson Glass Floating HUD** | Draggable top-center pill bar, ambient click-through screen-edge glow, expandable live transcript drawer, system tray menu, and a dark-glass first-run API key dialog. |
| **Pure Win32 Input Engine** | Direct `SendInput` backend (`win32_input.py`) with `click_element`, `click_at_cursor`, `type_in_element` (`clear_first`), `fill_form`, `scroll_screen`, `move_mouse`, `drag_mouse`, `press_key`, and `press_hotkey`. |
| **App Discovery & Shielding** | `open_app` / `close_app` discovers Windows Start Menu `.lnk` shortcuts automatically while protecting KursorAI's own HUD from accidental clicks or closes. |
| **Browser Automation** | `browser_task` supports `new_tab_search`, `new_tab`, `open_url`, `close_tab`, and `focus` on your already-open browser window without spawning duplicate instances. |
| **SAP GUI Workflows** | `sap_action` handles `run_tcode` (`Ctrl+/` + `/n<TCODE>`), `execute` (`F8`), `matchcode` (`F4`), `back` (`F3`), `cancel` (`F12`), and `save` (`Ctrl+S`), paired with sequential `fill_form`. |
| **Heavy Task Delegation** | `delegate_heavy_task` routes coding, scripting, and long-form writing to `gemini-4-hydrogen` or `gemini-3.8-flash` with automatic failover — pasting into the active window or saving to disk. |
| **Taskbar-Pinnable EXE** | Compiles `assets/KursorAILauncher.cs` + `assets/kursor_app.ico` into a windowless `KursorAI.exe` using Windows' built-in `.NET` compiler (`build_exe.bat`) with explicit `AppUserModelID`. |

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<h2 id="architecture" align="center">Architecture</h2>

```mermaid
flowchart LR
    MIC["Mic Audio\n(16 kHz duplex)"] --> LIVE["Gemini 4 Live\n(gemini-4-live)"]
    SCR["Dual-Monitor MSS\n(MonitorTile + Diff Throttle)"] --> LIVE
    LIVE -->|"Tool Calls (Lock-Serialized)"| TOOLS["Desktop Toolkit"]
    TOOLS --> WIN32["Win32 SendInput\n(Mouse / Keyboard)"]
    TOOLS --> BROWSER["browser_task /\nsap_action / fill_form"]
    TOOLS --> DELEGATE["delegate_heavy_task\n(Hydrogen / Flash)"]
    LIVE -->|"24 kHz Voice + Events"| HUD["PySide6 Crimson HUD\n& Rotating Cursor Skin"]
    HUD -.->|"F9 Stop / Crash Watcher"| GUARD["Cursor Restore &\nSafety Guard"]
```

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<h2 id="quick-start" align="center">Quick Start (Bring Your Own API Key)</h2>

> **100% Open Source & BYOK** — No API keys, tokens, or personal data are bundled in this repo. Grab your own free/paid key from **[Google AI Studio](https://aistudio.google.com/apikey)** and paste it into `.env` (or the first-run setup dialog).

### Requirements
- **Windows 10 / 11** (Win32 `SendInput`, `SystemParametersInfoW`, optional `csc.exe` for `KursorAI.exe`)
- **Python 3.11+**
- Microphone & speakers (or pass `--text-only` for keyboard-only mode)

### Install & Setup

```powershell
git clone https://github.com/root-subhan-dev/kursor-ai.git
cd kursor-ai

python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

copy .env.example .env
# Open .env and paste your GEMINI_API_KEY
```

### Launch Options

| Mode | Command / Action | Best For |
| :--- | :--- | :--- |
| **Desktop App** *(no console)* | Double-click **`KursorAI.bat`** (or `.\.venv\Scripts\pythonw.exe launch_app.pyw`) | Daily voice & HUD use |
| **Taskbar-Pinnable EXE** | Run **`build_exe.bat`** → launch **`KursorAI.exe`** | Pinning cleanly to the Windows taskbar |
| **Console / CLI Mode** | Run **`run.bat`** (or `.\.venv\Scripts\python.exe main.py`) | Flags, debugging & `--text-only` |

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<h2 id="releases--packages" align="center">Releases &amp; Packages</h2>

Download ready-to-use artifacts directly from **[GitHub Releases (`v1.0.0`)](https://github.com/root-subhan-dev/kursor-ai/releases/latest)**:

| Package / Artifact | Description |
| :--- | :--- |
| **`KursorAI-v1.0.0-windows.zip`** | Clean Windows bundle with `KursorAI.exe`, launchers, source & assets (zero secrets) |
| **`KursorAI.exe`** | Taskbar-pinnable windowless launcher (compiled from `assets/KursorAILauncher.cs`) |
| **`kursorai-1.0.0-py3-none-any.whl`** | Installable Python wheel (`pip install` directly!) |
| **`kursorai-1.0.0.tar.gz`** | Python source distribution (PEP 621 / `pyproject.toml`) |
| **`SHA256SUMS.txt`** | SHA-256 verification checksums for every release artifact |

```powershell
# Install directly from the GitHub Release wheel (or download the Windows ZIP):
pip install https://github.com/root-subhan-dev/kursor-ai/releases/download/v1.0.0/kursorai-1.0.0-py3-none-any.whl
```

> Tag pushes matching `v*` automatically run [`.github/workflows/release.yml`](.github/workflows/release.yml) to test, compile `KursorAI.exe`, build `.whl`/`.tar.gz`/`.zip`, generate `SHA256SUMS.txt`, and publish or update the release.

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<h2 id="gui-settings--cli-flags" align="center">GUI Settings &amp; CLI Flags</h2>

Every runtime flag can be customized **directly inside the app** — click the **`⚙` gear button** on the floating pill bar (or right-click the system tray icon → **Settings &amp; Flags...**).

- **Show / Hide API key** toggle with local-only `.env` persistence
- **Reset Defaults** restores recommended values while keeping your `GEMINI_API_KEY`
- **Save** applies cursor skin changes immediately; **Save &amp; Restart** reloads models, FPS, audio &amp; flags cleanly
- Explicit CLI flags always override saved `.env` values when launching from the terminal

| GUI Setting | `.env` Key | CLI Flag | Default |
| :--- | :--- | :--- | :--- |
| API Key (masked) | `GEMINI_API_KEY` | — | *(BYOK)* |
| Live / Vision / Fast / STT Models | `GEMINI_*_MODEL` | — | `gemini-4-live` / `gemini-4-hydrogen` / `gemini-3.8-flash` |
| Voice Name | `GEMINI_VOICE_NAME` | — | `Puck` |
| Thinking Level | `GEMINI_THINKING_LEVEL` | `--thinking {MINIMAL,LOW,MEDIUM,HIGH}` | `MINIMAL` |
| Screen FPS | `SCREEN_FPS` | `--fps <float>` | `10.0` |
| Capture Max Dim / JPEG Quality | `SCREEN_MAX_DIM` / `JPEG_QUALITY` | — | `1024 px` / `72` |
| Live Screen Streaming | `ENABLE_SCREEN` | `--no-screen` *(off)* | `true` |
| Proactive Video Reactions | `PROACTIVE_VIDEO` | `--proactive-video` | `false` |
| Front-End STT | `USE_TRANSCRIBE_LIVE` | `--stt` / `--direct-audio` *(off)* | `false` |
| Text-Only Mode | `TEXT_ONLY` | `--text-only` | `false` |
| Rotating Crimson Cursor Skin | `ENABLE_CURSOR_SKIN` | `--no-cursor-skin` *(off)* | `true` |
| Floating HUD on Launch | `ENABLE_HUD` | `--no-gui` *(off)* | `true` |
| Confirm Destructive Commands | `CONFIRM_DESTRUCTIVE` | — | `true` |

### Running Tests

```powershell
.\.venv\Scripts\pytest.exe -v
```

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<h2 id="privacy--security" align="center">Privacy &amp; Security</h2>

- **Strictly Local Credentials:** `.env`, `logs/`, `*.log`, `.venv/`, auto-generated cursor sprites (`assets/cursor_rot/`, `assets/*.cur`, `assets/kursor_pointer_hd.png`), and compiled `*.exe` / `*.lnk` files are excluded via [`.gitignore`](.gitignore).
- **Direct API Only:** Audio and screen frames go only to the Gemini API endpoints authorized by **your own** `GEMINI_API_KEY`.
- **Safe Defaults:** Press **`F9`** anytime to stop actions and restore your default Windows cursor. Potentially destructive shell commands ask for confirmation when `CONFIRM_DESTRUCTIVE=true`.
- **Never commit** your `.env` file or `logs/kursor.log` to a public repository.

<details>
<summary><strong>Project Structure</strong> (click to expand)</summary>

```text
agent.py                    # Gemini 4 Live session loop, diff-throttling & tool dispatch
config.py                   # Environment & CLI configuration dataclass
cursor_skin.py              # Red KursorAI assets, rotated hardware cursors & crash watcher
desktop_tools.py            # App launch, browser, SAP GUI, grounding & delegation tools
win32_input.py              # Pure Win32 SendInput mouse/keyboard backend
screen_audio.py             # Dual-monitor MSS capture (MonitorTile) & audio duplex
safety.py                   # F9 stop hotkey & destructive command guard
ui_hud.py                   # PySide6 crimson-red HUD, edge glow, spiral intro & tray
launch_app.pyw              # Windowless desktop entry point
main.py                     # CLI entry point & API key setup prompt
build_exe.bat               # Compiles KursorAI.exe using built-in Windows csc.exe
pyproject.toml              # PEP 621 package metadata for wheel/sdist builds
.github/workflows/          # Automated Windows CI pytest & tag Release workflows
assets/KursorAILauncher.cs  # Native taskbar-pinnable EXE launcher source
assets/kursor_logo.png      # 1444x1444 glossy crimson KursorAI emblem
assets/kursor_app.ico       # Multi-layer Windows app icon (16..256)
assets/promo/               # README promotional banners, showcase art & SVG divider
tests/test_agent.py         # Unit tests covering tools, input, audio, coordinates & GUI settings
```

</details>

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<p align="center">
  <img src="assets/kursor_logo.png" alt="KursorAI Emblem" width="76" />
</p>

<p align="center">
  Released under the <a href="LICENSE"><strong>MIT License</strong></a> · Built with ❤️ for the open-source community.<br />
  If <strong>KursorAI</strong> helps you, give it a ⭐ on <a href="https://github.com/root-subhan-dev/kursor-ai">GitHub</a>!
</p>
