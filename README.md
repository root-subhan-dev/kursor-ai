<p align="center">
  <img src="assets/promo/hero-banner.jpg" alt="KursorAI — Real-Time Voice & Vision Desktop Agent for Windows" width="100%" />
</p>

<h1 align="center">KursorAI — Open-Source AI Computer-Use &amp; Voice Assistant for Windows</h1>

<p align="center">
  <strong>Stop clicking around. Just tell Windows what to do.</strong><br />
  <strong>KursorAI</strong> is a free, open-source <strong>Windows AI desktop agent</strong> for real-time <strong>voice-controlled PC automation</strong>, screen vision, dual-monitor mouse &amp; keyboard control (Win32 <code>SendInput</code>), browser workflows, and SAP GUI automation — powered by <strong>Gemini 4 Live</strong> (<code>gemini-4-live</code>) with bring-your-own API key (<strong>BYOK</strong>).
</p>

<p align="center">
  <a href="https://github.com/root-subhan-dev/kursor-ai/releases/download/v1.3.0/KursorAI-v1.3.0-windows.zip"><img src="assets/promo/btn-download.svg" alt="Download v1.3.0 for Windows" height="52" /></a>
  &nbsp;&nbsp;
  <a href="https://github.com/root-subhan-dev/kursor-ai/releases/tag/v1.3.0"><img src="assets/promo/btn-wheel.svg" alt="Install via Wheel" height="52" /></a>
  &nbsp;&nbsp;
  <a href="https://github.com/root-subhan-dev/kursor-ai"><img src="assets/promo/btn-star.svg" alt="Star on GitHub" height="52" /></a>
</p>

<p align="center">
  <a href="https://root-subhan-dev.github.io/kursor-ai/"><img src="https://img.shields.io/badge/Website-Live%20Demo-E11D48?style=for-the-badge&logo=googlechrome&logoColor=white" alt="Live Website" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-E11D48?style=for-the-badge" alt="MIT License" /></a>
  <a href="https://github.com/root-subhan-dev/kursor-ai/releases/latest"><img src="https://img.shields.io/github/v/release/root-subhan-dev/kursor-ai?style=for-the-badge&color=BE123C&label=Release" alt="Latest Release" /></a>
  <img src="https://img.shields.io/badge/Platform-Windows%2010%20%7C%2011-0F172A?style=for-the-badge&logo=windows&logoColor=FB7185" alt="Windows 10/11" />
  <img src="https://img.shields.io/badge/Python-3.11%2B-0F172A?style=for-the-badge&logo=python&logoColor=FB7185" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Gemini-4%20Live-BE123C?style=for-the-badge&logo=googlegemini&logoColor=white" alt="Gemini 4 Live" />
  <a href="https://github.com/root-subhan-dev/kursor-ai/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/root-subhan-dev/kursor-ai/ci.yml?branch=main&style=for-the-badge&label=CI" alt="CI Status" /></a>
</p>

<p align="center">
  <img src="assets/promo/stats-strip.svg" alt="60 FPS Spiral Intro & HUD · 0 Cost Open Source MIT BYOK · 47/47 Windows CI Tests Green · F9 Stop Instant Cursor Restore" width="100%" />
</p>

<p align="center">
  <a href="https://root-subhan-dev.github.io/kursor-ai/"><strong>Official Website</strong></a> &nbsp;·&nbsp;
  <a href="#live-preview">Live Preview</a> &nbsp;·&nbsp;
  <a href="#why-kursorai">Why KursorAI</a> &nbsp;·&nbsp;
  <a href="#try-saying-this">Try Saying This</a> &nbsp;·&nbsp;
  <a href="#visual-showcase">Showcase</a> &nbsp;·&nbsp;
  <a href="#features">Features</a> &nbsp;·&nbsp;
  <a href="#quick-start">60-Second Setup</a> &nbsp;·&nbsp;
  <a href="#releases--packages">Downloads</a> &nbsp;·&nbsp;
  <a href="#gui-settings--cli-flags">GUI Settings</a>
</p>

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<h2 id="live-preview" align="center">See KursorAI in Action</h2>

<p align="center">
  <img src="assets/promo/kursor-demo.gif" alt="KursorAI Animated Preview — 60 FPS Spiral Launch, Voice HUD & Dual-Monitor Precision Click" width="100%" />
</p>

<p align="center">
  <sub>Animated UI preview generated directly from KursorAI's real cursor, logo &amp; spiral trajectory engine (<code>compute_spiral_cursor_pos</code> + <code>render_kursor_cursor_image</code>).</sub>
</p>

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<h2 id="why-kursorai" align="center">Why KursorAI?</h2>

| | Doing It Manually | Typical Screenshot Bots | **KursorAI** |
| :--- | :--- | :--- | :--- |
| **Speed & Feel** | Click-by-click, app-by-app | Slow, robotic, clunky terminal | **Real-time voice + floating crimson HUD + 60 FPS intro** |
| **Dual Monitors** | Dragging across screens | Misclicks on mixed resolutions | **Composite `MonitorTile` mapping + cross-monitor fallback** |
| **Heavy Coding Tasks** | Switch apps & copy-paste | Fails on long scripts | **Auto-delegates to `gemini-4-hydrogen` / `gemini-3.8-flash`** |
| **Price & Privacy** | — | Subscriptions & cloud proxies | **Free MIT open source · BYO API key · Zero telemetry** |
| **Safety** | — | Leaves cursor/apps messy on crash | **`F9` instant stop + Win32 `WaitForSingleObject` cursor restore** |

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<h2 id="try-saying-this" align="center">Try Saying This Once You Install It</h2>

<table>
  <tr>
    <td width="50%">
      <strong>Browser &amp; Research</strong><br />
      <code>"Open a new tab in Chrome and search the latest AI news."</code><br />
      <sub>Focuses your existing Chrome window instead of opening duplicate copies.</sub>
    </td>
    <td width="50%">
      <strong>Dual-Monitor Precision</strong><br />
      <code>"Click the Log On button on my second monitor."</code><br />
      <sub>Maps asymmetric screen bounds cleanly with zero coordinate drift.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <strong>SAP GUI &amp; Forms</strong><br />
      <code>"Open FBL5N in SAP and fill the company code and date fields."</code><br />
      <sub>Uses <code>Ctrl+/</code> T-codes + sequential <code>fill_form</code> — never dumps everything in one box.</sub>
    </td>
    <td width="50%">
      <strong>Heavy Scripting Delegation</strong><br />
      <code>"Write a clean Python automation script and paste it in Notepad."</code><br />
      <sub>Hands off to Hydrogen/Flash with automatic failover and pastes straight into your editor.</sub>
    </td>
  </tr>
</table>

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

<p align="center">
  <img src="assets/promo/six-eyes-preview.jpg" alt="KursorAI Optional Optical Core — Gojo Six Eyes Standard, Blindfold-Lift Reveal, Awakened & Original Azure Core" width="100%" />
</p>
<p align="center">
  <sub>Optional <strong>Gojo Six Eyes (Rikugan)</strong> &amp; <strong>Original Azure Core</strong> themes selectable in <code>Settings ⚙</code> (<strong>Crimson Cloud</strong> remains default). Awaken on demand via voice or tray toggle!</sub>
</p>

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
| **In-App Settings & Flags (`⚙`)** | Customize every CLI flag, model, voice, FPS, JPEG quality, STT, cursor skin, and safety guard right inside the GUI — with **Save & Restart** and **Reset Defaults**. |
| **Pure Win32 Input Engine** | Direct `SendInput` backend (`win32_input.py`) with `click_element`, `click_at_cursor`, `type_in_element` (`clear_first`), `fill_form`, `scroll_screen`, `move_mouse`, `drag_mouse`, `press_key`, and `press_hotkey`. |
| **App Discovery & Shielding** | `open_app` / `close_app` discovers Windows Start Menu `.lnk` shortcuts automatically while protecting KursorAI's own HUD from accidental clicks or closes. |
| **Browser Automation** | `browser_task` supports `new_tab_search`, `new_tab`, `open_url`, `close_tab`, and `focus` on your already-open browser window without spawning duplicate instances. |
| **SAP GUI Workflows** | `sap_action` handles `run_tcode` (`Ctrl+/` + `/n<TCODE>`), `execute` (`F8`), `matchcode` (`F4`), `back` (`F3`), `cancel` (`F12`), and `save` (`Ctrl+S`), paired with sequential `fill_form`. |
| **Heavy Task Delegation** | `delegate_heavy_task` routes coding, scripting, and long-form writing to `gemini-4-hydrogen` or `gemini-3.8-flash` with automatic failover — pasting into the active window or saving to disk. |
| **Optical Core: Gojo Six Eyes &amp; Azure Core** | Optional themes inside **`Settings ⚙`** (keeping **Crimson Cloud** as default!). Features crystalline **Standard** &amp; **Awakened** Six Eyes with circular **blindfold-lift reveal** triggered on demand (`set_optical_mode` / tray toggle / real `delegate_heavy_task` routing) — pure cached `QPainter` layers for low-CPU laptops! |
| **Procedural Tactile Sound FX** | Original NumPy-synthesized chimes (`sound_fx.py`) for startup, awakening, routing, verified success, warnings &amp; errors — automatically muted in `Quiet`, `DND`, `Recording`, and `Meeting` modes. |
| **Presence Modes &amp; Privacy Exclusion** | Switch between `active`, `quiet`, `dnd`, `recording`, `meeting`, `gaming`, and `privacy`, plus editable **Excluded Apps** (e.g. `1password`, `bitwarden`, `keepass`) that pause screen capture automatically. |
| **Windowless GUI Approval Popup** | Destructive/risky commands pop up a real dark-glass **Allow Once / Deny** Qt dialog even when launched via windowless `KursorAI.exe`. |
| **Voice Macros &amp; SQLite Memory** | Save &amp; replay multi-step routines (`save_macro` / `run_macro` / `list_macros`) and remember user preferences/T-codes locally (`remember_fact` / `recall_memory` in gitignored `data/kursor_memory.db`). |
| **Wake Word &amp; Push-to-Talk** | Choose `always`, `push_to_talk` (hold **`F8`**), or `wake_word` (**`"hey kursor"`**) so background chatter never fires unwanted actions. |
| **Pre-Click Target Flash &amp; Live Captions** | Flashes a crisp crimson targeting reticle right before every Win32 click, plus optional bottom-center floating subtitle captions (`--caption` / tray toggle) for Reels &amp; demos. |
| **Language Presets &amp; Auto-Updater** | Switch between **`Hinglish`**, **`Hindi`**, and **`English`** in one click, and check GitHub Releases directly from **`Settings ⚙ → Check for Updates`**. |
| **Single-Instance Lock &amp; Safety** | Win32 named mutex prevents duplicate `KursorAI.exe` launches; **`F9`** stops actions immediately and restores your cursor. |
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

<h2 id="quick-start" align="center">Up &amp; Running in 60 Seconds</h2>

> **100% Free &amp; Open Source (BYOK)** — Grab your own API key from **[Google AI Studio](https://aistudio.google.com/apikey)**. No accounts, no subscriptions, no keys bundled.

1. **Download** **[`KursorAI-v1.3.0-windows.zip`](https://github.com/root-subhan-dev/kursor-ai/releases/download/v1.3.0/KursorAI-v1.3.0-windows.zip)** and extract it (or clone the repo below).
2. **Install dependencies** once in PowerShell:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. **Double-click `KursorAI.exe`** (or `KursorAI.bat`) → paste your `GEMINI_API_KEY` in the dark-glass setup dialog → **start talking!**

<details>
<summary><strong>Or clone from source via Git</strong></summary>

```powershell
git clone https://github.com/root-subhan-dev/kursor-ai.git
cd kursor-ai

python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

copy .env.example .env
# Add your GEMINI_API_KEY in .env (or enter it in the first-run GUI dialog)
.\KursorAI.bat
```

</details>

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<h2 id="releases--packages" align="center">Releases &amp; Packages</h2>

Download verified artifacts directly from **[GitHub Releases (`v1.3.0`)](https://github.com/root-subhan-dev/kursor-ai/releases/latest)**:

| Package / Artifact | Description |
| :--- | :--- |
| **[`KursorAI-v1.3.0-windows.zip`](https://github.com/root-subhan-dev/kursor-ai/releases/download/v1.3.0/KursorAI-v1.3.0-windows.zip)** | Clean Windows bundle with `KursorAI.exe`, launchers, source & assets (zero secrets) |
| **[`KursorAI.exe`](https://github.com/root-subhan-dev/kursor-ai/releases/download/v1.3.0/KursorAI.exe)** | Taskbar-pinnable windowless launcher (compiled from `assets/KursorAILauncher.cs`) |
| **[`kursorai-1.3.0-py3-none-any.whl`](https://github.com/root-subhan-dev/kursor-ai/releases/download/v1.3.0/kursorai-1.3.0-py3-none-any.whl)** | Installable Python wheel (`pip install` directly!) |
| **[`kursorai-1.3.0.tar.gz`](https://github.com/root-subhan-dev/kursor-ai/releases/download/v1.3.0/kursorai-1.3.0.tar.gz)** | Python source distribution (PEP 621 / `pyproject.toml`) |
| **[`SHA256SUMS.txt`](https://github.com/root-subhan-dev/kursor-ai/releases/download/v1.3.0/SHA256SUMS.txt)** | SHA-256 verification checksums for every release artifact |

```powershell
# Install directly from the GitHub Release wheel:
pip install https://github.com/root-subhan-dev/kursor-ai/releases/download/v1.3.0/kursorai-1.3.0-py3-none-any.whl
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
| Listen Mode | `LISTEN_MODE` | `--listen-mode {always,push_to_talk,wake_word}` | `always` |
| Push-to-Talk Key | `PTT_HOTKEY` | — | `f8` |
| Wake Word | `WAKE_WORD` | — | `hey kursor` |
| Language Preset | `LANGUAGE_PRESET` | `--lang {hinglish,hindi,english}` | `hinglish` |
| Live Subtitle Captions | `CAPTION_MODE` | `--caption` | `false` |
| Allow Multiple Instances | — | `--allow-multi` | *(single-instance)* |

### Running Tests

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\pytest.exe -v
```

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<h2 id="privacy--security" align="center">Privacy, Security &amp; Contributing</h2>

- **Strictly Local Credentials:** `.env`, `logs/`, `*.log`, `.venv/`, generated cursor sprites, and local builds are gitignored.
- **Direct API Only:** Audio and screen frames stream solely to the Gemini API endpoints authorized by **your own** `GEMINI_API_KEY`.
- **Instant Override:** Press **`F9`** anytime to stop actions and restore your default Windows cursor. Potentially destructive shell commands ask for confirmation when `CONFIRM_DESTRUCTIVE=true`.
- See **[SECURITY.md](SECURITY.md)** for vulnerability reporting and **[CONTRIBUTING.md](CONTRIBUTING.md)** to help improve KursorAI!

<details>
<summary><strong>Project Structure</strong> (click to expand)</summary>

```text
agent.py                    # Gemini 4 Live session loop, diff-throttling & tool dispatch
config.py                   # Environment, .env persistence & CLI configuration dataclass
cursor_skin.py              # Red KursorAI assets, rotated hardware cursors & crash watcher
desktop_tools.py            # App launch, browser, SAP GUI, grounding & delegation tools
win32_input.py              # Pure Win32 SendInput mouse/keyboard backend
screen_audio.py             # Dual-monitor MSS capture (MonitorTile) & audio duplex
safety.py                   # F9 stop hotkey & destructive command guard
ui_hud.py                   # PySide6 crimson-red HUD, Settings dialog, spiral intro & tray
launch_app.pyw              # Windowless desktop entry point
main.py                     # CLI entry point, API key prompt & clean restart handler
build_exe.bat               # Compiles KursorAI.exe using built-in Windows csc.exe
pyproject.toml              # PEP 621 package metadata for wheel/sdist builds
.github/workflows/          # Automated Windows CI pytest & tag Release workflows
.github/ISSUE_TEMPLATE/     # Bug report & feature request templates
assets/KursorAILauncher.cs  # Native taskbar-pinnable EXE launcher source
assets/kursor_logo.png      # 1444x1444 glossy crimson KursorAI emblem
assets/kursor_app.ico       # Multi-layer Windows app icon (16..256)
assets/promo/               # Hero banner, showcase art, CTA buttons, stats strip & divider
tests/test_agent.py         # 66 unit tests covering tools, optical core, SFX, privacy & GUI
```

</details>

<p align="center">
  <img src="assets/promo/divider.svg" alt="" width="100%" />
</p>

<p align="center">
  <img src="assets/kursor_logo.png" alt="KursorAI Emblem" width="84" />
</p>

<h3 align="center">Ready to control Windows at the speed of voice?</h3>

<p align="center">
  <a href="https://github.com/root-subhan-dev/kursor-ai/releases/download/v1.3.0/KursorAI-v1.3.0-windows.zip"><img src="assets/promo/btn-download.svg" alt="Download v1.3.0 for Windows" height="50" /></a>
  &nbsp;&nbsp;
  <a href="https://github.com/root-subhan-dev/kursor-ai"><img src="assets/promo/btn-star.svg" alt="Star on GitHub" height="50" /></a>
</p>

<p align="center">
  Released under the <a href="LICENSE"><strong>MIT License</strong></a> · If <strong>KursorAI</strong> saves you time, drop a ⭐ and share it with a friend!
</p>
