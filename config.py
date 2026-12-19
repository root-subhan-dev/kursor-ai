"""Configuration settings for the Gemini 4 Live desktop assistant."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"

load_dotenv(DEFAULT_ENV_PATH)

_TRUE_SET = {"1", "true", "yes", "on"}


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in _TRUE_SET


def read_env_map(env_path: Path | None = None) -> dict[str, str]:
    """Read key=value pairs from a .env file without modifying os.environ."""
    path = env_path or DEFAULT_ENV_PATH
    result: dict[str, str] = {}
    if not path.exists():
        return result
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        k, v = stripped.split("=", 1)
        result[k.strip()] = v.strip()
    return result


def save_env_settings(updates: dict[str, str], env_path: Path | None = None) -> Path:
    """Persist settings into .env (preserving comments/unrelated keys) and update os.environ."""
    path = env_path or DEFAULT_ENV_PATH
    example_path = PROJECT_ROOT / ".env.example"
    if path.exists():
        lines = path.read_text(encoding="utf-8").splitlines()
    elif example_path.exists():
        lines = example_path.read_text(encoding="utf-8").splitlines()
    else:
        lines = []

    pending = {str(k).strip(): str(v).strip() for k, v in updates.items() if str(k).strip()}
    written: set[str] = set()
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in pending:
                new_lines.append(f"{key}={pending[key]}")
                written.add(key)
                continue
        new_lines.append(line)

    for key, val in pending.items():
        if key not in written:
            new_lines.append(f"{key}={val}")

    path.write_text("\n".join(new_lines).rstrip() + "\n", encoding="utf-8")
    for key, val in pending.items():
        os.environ[key] = val
    return path


@dataclass(frozen=True)
class AppConfig:
    """Runtime configuration loaded from environment variables and CLI flags."""

    api_key: str
    live_model: str = "gemini-4-live"
    transcribe_model: str = "gemini-3.5-transcribe-live"
    vision_model: str = "gemini-4-hydrogen"
    fast_brain_model: str = "gemini-3.8-flash"
    voice_name: str = "Puck"
    thinking_level: str = "MINIMAL"
    proactive_video: bool = False
    use_transcribe_live: bool = False
    transcribe_languages: tuple[str, ...] = ("hi-IN", "en-IN")
    custom_vocabulary: tuple[str, ...] = (
        "SAP Logon",
        "SAP GUI",
        "T-code",
        "FBL5N",
        "FD10N",
        "FAGLL03",
        "FBL1N",
        "Company Code",
        "Wispr Flow",
        "Notepad",
        "Google Chrome",
        "PowerShell",
        "Monitor 1",
        "Monitor 2",
    )
    screen_fps: float = 10.0
    screen_max_dim: int = 1024
    jpeg_quality: int = 72
    input_sample_rate: int = 16000
    output_sample_rate: int = 24000
    audio_chunk_ms: int = 50
    confirm_destructive: bool = True
    text_only: bool = False
    enable_screen: bool = True
    enable_hud: bool = True
    enable_cursor_skin: bool = True

    def to_env_dict(self) -> dict[str, str]:
        """Serialize GUI-editable settings to .env key/value strings."""
        return {
            "GEMINI_API_KEY": self.api_key,
            "GEMINI_LIVE_MODEL": self.live_model,
            "GEMINI_VISION_MODEL": self.vision_model,
            "GEMINI_FAST_BRAIN_MODEL": self.fast_brain_model,
            "GEMINI_TRANSCRIBE_MODEL": self.transcribe_model,
            "GEMINI_VOICE_NAME": self.voice_name,
            "GEMINI_THINKING_LEVEL": self.thinking_level,
            "SCREEN_FPS": f"{self.screen_fps:g}",
            "SCREEN_MAX_DIM": str(self.screen_max_dim),
            "JPEG_QUALITY": str(self.jpeg_quality),
            "PROACTIVE_VIDEO": "true" if self.proactive_video else "false",
            "USE_TRANSCRIBE_LIVE": "true" if self.use_transcribe_live else "false",
            "TEXT_ONLY": "true" if self.text_only else "false",
            "ENABLE_SCREEN": "true" if self.enable_screen else "false",
            "ENABLE_HUD": "true" if self.enable_hud else "false",
            "ENABLE_CURSOR_SKIN": "true" if self.enable_cursor_skin else "false",
            "CONFIRM_DESTRUCTIVE": "true" if self.confirm_destructive else "false",
        }

    @classmethod
    def from_env(
        cls,
        *,
        text_only: bool | None = None,
        enable_screen: bool | None = None,
        enable_hud: bool | None = None,
        enable_cursor_skin: bool | None = None,
        screen_fps: float | None = None,
        thinking_level: str | None = None,
        proactive_video: bool | None = None,
        use_transcribe_live: bool | None = None,
    ) -> "AppConfig":
        """Build configuration from environment variables with optional CLI overrides."""
        api_key = (
            os.getenv("GEMINI_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
            or ""
        ).strip()
        if api_key == "your_gemini_api_key_here":
            api_key = ""
        return cls(
            api_key=api_key,
            live_model=os.getenv("GEMINI_LIVE_MODEL", "gemini-4-live").strip(),
            transcribe_model=os.getenv(
                "GEMINI_TRANSCRIBE_MODEL", "gemini-3.5-transcribe-live"
            ).strip(),
            vision_model=os.getenv("GEMINI_VISION_MODEL", "gemini-4-hydrogen").strip(),
            fast_brain_model=os.getenv("GEMINI_FAST_BRAIN_MODEL", "gemini-3.8-flash").strip(),
            voice_name=os.getenv("GEMINI_VOICE_NAME", "Puck").strip(),
            thinking_level=(
                thinking_level
                or os.getenv("GEMINI_THINKING_LEVEL", "MINIMAL")
            ).strip().upper(),
            proactive_video=(
                proactive_video
                if proactive_video is not None
                else _env_bool("PROACTIVE_VIDEO", False)
            ),
            use_transcribe_live=(
                use_transcribe_live
                if use_transcribe_live is not None
                else _env_bool("USE_TRANSCRIBE_LIVE", False)
            ),
            screen_fps=(
                screen_fps
                if screen_fps is not None
                else float(os.getenv("SCREEN_FPS", "10.0"))
            ),
            screen_max_dim=int(os.getenv("SCREEN_MAX_DIM", "1024")),
            jpeg_quality=int(os.getenv("JPEG_QUALITY", "72")),
            confirm_destructive=_env_bool("CONFIRM_DESTRUCTIVE", True),
            text_only=(
                text_only if text_only is not None else _env_bool("TEXT_ONLY", False)
            ),
            enable_screen=(
                enable_screen
                if enable_screen is not None
                else _env_bool("ENABLE_SCREEN", True)
            ),
            enable_hud=(
                enable_hud if enable_hud is not None else _env_bool("ENABLE_HUD", True)
            ),
            enable_cursor_skin=(
                enable_cursor_skin
                if enable_cursor_skin is not None
                else _env_bool("ENABLE_CURSOR_SKIN", True)
            ),
        )
