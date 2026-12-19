"""CLI entry point for the Gemini 4 Live desktop assistant."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _ensure_venv_python() -> None:
    """Re-launch under the local .venv Python/PythonW if invoked from a global Python."""
    project_root = Path(__file__).resolve().parent
    venv_dir = project_root / ".venv" / "Scripts"
    venv_python = venv_dir / "python.exe"
    venv_pythonw = venv_dir / "pythonw.exe"
    is_pyw = Path(sys.executable).name.lower() == "pythonw.exe"
    target = venv_pythonw if (is_pyw and venv_pythonw.exists()) else venv_python
    if not target.exists():
        return
    try:
        current = Path(sys.executable).resolve()
        valid_venvs = {p.resolve() for p in (venv_python, venv_pythonw) if p.exists()}
        if current not in valid_venvs and os.environ.get("KURSORAI_VENV_REEXEC") != "1":
            env = os.environ.copy()
            env["KURSORAI_VENV_REEXEC"] = "1"
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if is_pyw else 0
            raise SystemExit(
                subprocess.call([str(target), *sys.argv], env=env, creationflags=flags)
            )
    except OSError:
        pass


def _configure_utf8_console() -> None:
    """Ensure stdout/stderr use UTF-8 on Windows so Hindi/Unicode text renders cleanly."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


_ensure_venv_python()
_configure_utf8_console()

import argparse
import asyncio

from agent import KursorAIAgent
from config import AppConfig


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Real-time Windows desktop assistant powered by Gemini 4 Live."
    )
    parser.add_argument(
        "--text-only",
        action="store_true",
        help="Disable microphone/speaker streaming and type prompts in the terminal.",
    )
    parser.add_argument(
        "--no-screen",
        action="store_true",
        help="Disable live desktop screen frame streaming.",
    )
    parser.add_argument(
        "--fps",
        type=float,
        default=None,
        help="Screen capture frames per second (default: 10.0).",
    )
    parser.add_argument(
        "--thinking",
        choices=["MINIMAL", "LOW", "MEDIUM", "HIGH"],
        default=None,
        help="Gemini 4 Live background reasoning level (default: MINIMAL).",
    )
    parser.add_argument(
        "--proactive-video",
        action="store_true",
        help="Allow unprompted reactions when screen content changes.",
    )
    parser.add_argument(
        "--stt",
        action="store_true",
        help="Use gemini-3.5-transcribe-live as a separate front-end STT (adds ~1s latency).",
    )
    parser.add_argument(
        "--direct-audio",
        action="store_true",
        help="Stream mic audio directly to gemini-4-live (now the default).",
    )
    parser.add_argument(
        "--no-cursor-skin",
        action="store_true",
        help="Keep the default Windows mouse cursor instead of the rounded KursorAI cursor skin.",
    )
    parser.add_argument(
        "--no-gui",
        action="store_true",
        help="Disable the KursorAI floating UI and run in console-only mode.",
    )
    return parser.parse_args(argv)


def _save_api_key(key: str) -> None:
    env_path = Path(__file__).resolve().parent / ".env"
    example_path = Path(__file__).resolve().parent / ".env.example"
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()
        updated = False
        new_lines = []
        for line in lines:
            if line.startswith("GEMINI_API_KEY="):
                new_lines.append(f"GEMINI_API_KEY={key}")
                updated = True
            else:
                new_lines.append(line)
        if not updated:
            new_lines.insert(0, f"GEMINI_API_KEY={key}")
        env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    elif example_path.exists():
        content = example_path.read_text(encoding="utf-8").replace(
            "GEMINI_API_KEY=your_gemini_api_key_here",
            f"GEMINI_API_KEY={key}",
        )
        env_path.write_text(content, encoding="utf-8")
    else:
        env_path.write_text(f"GEMINI_API_KEY={key}\n", encoding="utf-8")
    os.environ["GEMINI_API_KEY"] = key
    print(f"[Setup] Saved GEMINI_API_KEY to {env_path}")


def _prompt_and_save_api_key(*, use_gui: bool = False) -> str:
    """Ask for GEMINI_API_KEY via KursorAI setup dialog or console and save it to .env."""
    if use_gui:
        from ui_hud import prompt_api_key_dialog

        key = prompt_api_key_dialog()
        if key:
            _save_api_key(key)
        return key
    if not sys.stdin or not sys.stdin.isatty():
        return ""
    print("\n[Setup] GEMINI_API_KEY not found in .env or environment variables.")
    try:
        key = input("Paste your Google AI Studio GEMINI_API_KEY (or press Enter to cancel): ").strip()
    except EOFError:
        return ""
    if not key:
        return ""
    _save_api_key(key)
    return key


def _pause_on_error() -> None:
    if sys.stdin and sys.stdin.isatty():
        try:
            input("\nPress Enter to close...")
        except EOFError:
            pass


def _restart_current_process() -> None:
    """Spawn a fresh KursorAI instance using the saved .env configuration."""
    is_pyw = Path(sys.executable).name.lower() == "pythonw.exe"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if is_pyw else 0
    env = os.environ.copy()
    env["KURSORAI_VENV_REEXEC"] = "1"
    subprocess.Popen([sys.executable, *sys.argv], env=env, creationflags=flags)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    overrides = dict(
        text_only=True if args.text_only else None,
        enable_screen=False if args.no_screen else None,
        enable_hud=False if args.no_gui else None,
        enable_cursor_skin=False if args.no_cursor_skin else None,
        screen_fps=args.fps,
        thinking_level=args.thinking,
        proactive_video=True if args.proactive_video else None,
        use_transcribe_live=(
            False if args.direct_audio else (True if args.stt else None)
        ),
    )
    config = AppConfig.from_env(**overrides)
    if not config.api_key:
        entered_key = _prompt_and_save_api_key(use_gui=config.enable_hud)
        if entered_key:
            config = AppConfig.from_env(**overrides)
    try:
        agent = KursorAIAgent(config)
        if config.enable_hud and agent.hud is not None:
            from ui_hud import run_kursor_desktop_app

            return run_kursor_desktop_app(
                hud=agent.hud,
                run_agent_coro=lambda: asyncio.run(agent.run()),
                enable_cursor_skin=config.enable_cursor_skin,
                config=config,
                on_restart=_restart_current_process,
            )
        asyncio.run(agent.run())
    except KeyboardInterrupt:
        print("\nStopped by user.")
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        _pause_on_error()
        return 1
    except Exception as exc:
        print(f"Unexpected error: {exc}", file=sys.stderr)
        _pause_on_error()
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
