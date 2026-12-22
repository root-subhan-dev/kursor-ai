"""Configuration settings for the Gemini 4 Live desktop assistant."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import dotenv_values, load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"

load_dotenv(DEFAULT_ENV_PATH, encoding="utf-8-sig")

_TRUE_SET = {"1", "true", "yes", "on"}

LANGUAGE_PRESETS: dict[str, tuple[str, ...]] = {
    "hinglish": ("hi-IN", "en-IN"),
    "hindi": ("hi-IN",),
    "english": ("en-US", "en-IN"),
}

LANGUAGE_INSTRUCTIONS: dict[str, str] = {
    "hinglish": "Reply naturally in concise Hinglish (mix of Hindi and English) matching the user.",
    "hindi": "Reply concisely in clear Hindi (Devanagari script) matching the user.",
    "english": "Reply concisely in clear, natural English.",
}

LISTEN_MODES = ("always", "push_to_talk", "wake_word")
OPTICAL_THEMES = ("crimson_cloud", "six_eyes", "azure_core")
PRESENCE_MODES = ("active", "quiet", "dnd", "recording", "meeting", "gaming", "privacy")
MUTED_PRESENCE_MODES = frozenset({"quiet", "dnd", "recording", "meeting"})
DEFAULT_EXCLUDED_APPS = ("1password", "bitwarden", "keepass", "lastpass")


def _parse_csv_tuple(raw: str | None, default: tuple[str, ...]) -> tuple[str, ...]:
    if raw is None:
        return default
    parts = tuple(p.strip().lower() for p in raw.split(",") if p.strip())
    return parts


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in _TRUE_SET


def read_env_map(env_path: Path | None = None) -> dict[str, str]:
    """Read key=value pairs from a .env file without modifying os.environ."""
    path = env_path or DEFAULT_ENV_PATH
    if not path.exists():
        return {}
    return {
        k: v
        for k, v in dotenv_values(path, encoding="utf-8-sig").items()
        if k and v is not None
    }


def save_env_settings(updates: dict[str, str], env_path: Path | None = None) -> Path:
    """Persist settings into .env (preserving comments/unrelated keys) and update os.environ."""
    path = env_path or DEFAULT_ENV_PATH
    example_path = PROJECT_ROOT / ".env.example"
    if path.exists():
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    elif example_path.exists():
        lines = example_path.read_text(encoding="utf-8-sig").splitlines()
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
    listen_mode: str = "always"
    ptt_hotkey: str = "f8"
    wake_word: str = "hey kursor"
    language_preset: str = "hinglish"
    caption_mode: bool = False
    optical_theme: str = "crimson_cloud"
    motion_intensity: int = 2
    reduced_motion: bool = False
    presence_mode: str = "active"
    excluded_apps: tuple[str, ...] = DEFAULT_EXCLUDED_APPS
    sfx_enabled: bool = True
    sfx_volume: float = 0.45
    master_volume: float = 1.0
    quiet_startup: bool = False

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
            "LISTEN_MODE": self.listen_mode,
            "PTT_HOTKEY": self.ptt_hotkey,
            "WAKE_WORD": self.wake_word,
            "LANGUAGE_PRESET": self.language_preset,
            "CAPTION_MODE": "true" if self.caption_mode else "false",
            "OPTICAL_THEME": self.optical_theme,
            "MOTION_INTENSITY": str(self.motion_intensity),
            "REDUCED_MOTION": "true" if self.reduced_motion else "false",
            "PRESENCE_MODE": self.presence_mode,
            "EXCLUDED_APPS": ",".join(self.excluded_apps),
            "SFX_ENABLED": "true" if self.sfx_enabled else "false",
            "SFX_VOLUME": f"{self.sfx_volume:.2f}",
            "MASTER_VOLUME": f"{self.master_volume:.2f}",
            "QUIET_STARTUP": "true" if self.quiet_startup else "false",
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
        listen_mode: str | None = None,
        language_preset: str | None = None,
        caption_mode: bool | None = None,
    ) -> "AppConfig":
        """Build configuration from environment variables with optional CLI overrides."""
        api_key = (
            os.getenv("GEMINI_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
            or ""
        ).strip()
        if api_key == "your_gemini_api_key_here":
            api_key = ""
        resolved_lang = (
            language_preset or os.getenv("LANGUAGE_PRESET", "hinglish")
        ).strip().lower()
        if resolved_lang not in LANGUAGE_PRESETS:
            resolved_lang = "hinglish"
        resolved_mode = (
            listen_mode or os.getenv("LISTEN_MODE", "always")
        ).strip().lower()
        if resolved_mode not in LISTEN_MODES:
            resolved_mode = "always"
        resolved_theme = os.getenv("OPTICAL_THEME", "crimson_cloud").strip().lower()
        if resolved_theme not in OPTICAL_THEMES:
            resolved_theme = "crimson_cloud"
        resolved_presence = os.getenv("PRESENCE_MODE", "active").strip().lower()
        if resolved_presence not in PRESENCE_MODES:
            resolved_presence = "active"
        try:
            motion_lvl = max(1, min(4, int(os.getenv("MOTION_INTENSITY", "2"))))
        except ValueError:
            motion_lvl = 2
        try:
            sfx_vol = max(0.0, min(1.0, float(os.getenv("SFX_VOLUME", "0.45"))))
        except ValueError:
            sfx_vol = 0.45
        try:
            master_vol = max(0.0, min(1.0, float(os.getenv("MASTER_VOLUME", "1.0"))))
        except ValueError:
            master_vol = 1.0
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
            transcribe_languages=LANGUAGE_PRESETS[resolved_lang],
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
            listen_mode=resolved_mode,
            ptt_hotkey=os.getenv("PTT_HOTKEY", "f8").strip().lower() or "f8",
            wake_word=os.getenv("WAKE_WORD", "hey kursor").strip().lower() or "hey kursor",
            language_preset=resolved_lang,
            caption_mode=(
                caption_mode
                if caption_mode is not None
                else _env_bool("CAPTION_MODE", False)
            ),
            optical_theme=resolved_theme,
            motion_intensity=motion_lvl,
            reduced_motion=_env_bool("REDUCED_MOTION", False),
            presence_mode=resolved_presence,
            excluded_apps=_parse_csv_tuple(os.getenv("EXCLUDED_APPS"), DEFAULT_EXCLUDED_APPS),
            sfx_enabled=_env_bool("SFX_ENABLED", True),
            sfx_volume=sfx_vol,
            master_volume=master_vol,
            quiet_startup=_env_bool("QUIET_STARTUP", False),
        )

    @classmethod
    def from_env_file(
        cls,
        env_path: Path | None = None,
        *,
        fallback: "AppConfig | None" = None,
    ) -> "AppConfig":
        """Read the latest values directly from .env without stale process env shadowing."""
        env = read_env_map(env_path)
        base = fallback if fallback is not None else cls(api_key="")

        def _get(key: str, default: str) -> str:
            val = env.get(key)
            if val is None or val.strip() == "":
                return default
            return val.strip()

        def _get_bool(key: str, default: bool) -> bool:
            val = env.get(key)
            if val is None or val.strip() == "":
                return default
            return val.strip().lower() in _TRUE_SET

        api_key = _get("GEMINI_API_KEY", _get("GOOGLE_API_KEY", base.api_key))
        if api_key == "your_gemini_api_key_here":
            api_key = ""
        try:
            fps = float(_get("SCREEN_FPS", f"{base.screen_fps:g}"))
        except ValueError:
            fps = base.screen_fps
        try:
            max_dim = int(_get("SCREEN_MAX_DIM", str(base.screen_max_dim)))
        except ValueError:
            max_dim = base.screen_max_dim
        try:
            jpeg_q = int(_get("JPEG_QUALITY", str(base.jpeg_quality)))
        except ValueError:
            jpeg_q = base.jpeg_quality

        resolved_lang = _get("LANGUAGE_PRESET", base.language_preset).lower()
        if resolved_lang not in LANGUAGE_PRESETS:
            resolved_lang = "hinglish"
        resolved_mode = _get("LISTEN_MODE", base.listen_mode).lower()
        if resolved_mode not in LISTEN_MODES:
            resolved_mode = "always"
        resolved_theme = _get("OPTICAL_THEME", base.optical_theme).lower()
        if resolved_theme not in OPTICAL_THEMES:
            resolved_theme = "crimson_cloud"
        resolved_presence = _get("PRESENCE_MODE", base.presence_mode).lower()
        if resolved_presence not in PRESENCE_MODES:
            resolved_presence = "active"
        try:
            motion_lvl = max(1, min(4, int(_get("MOTION_INTENSITY", str(base.motion_intensity)))))
        except ValueError:
            motion_lvl = base.motion_intensity
        try:
            sfx_vol = max(0.0, min(1.0, float(_get("SFX_VOLUME", f"{base.sfx_volume:.2f}"))))
        except ValueError:
            sfx_vol = base.sfx_volume
        try:
            master_vol = max(0.0, min(1.0, float(_get("MASTER_VOLUME", f"{base.master_volume:.2f}"))))
        except ValueError:
            master_vol = base.master_volume
        return cls(
            api_key=api_key,
            live_model=_get("GEMINI_LIVE_MODEL", base.live_model),
            transcribe_model=_get("GEMINI_TRANSCRIBE_MODEL", base.transcribe_model),
            vision_model=_get("GEMINI_VISION_MODEL", base.vision_model),
            fast_brain_model=_get("GEMINI_FAST_BRAIN_MODEL", base.fast_brain_model),
            voice_name=_get("GEMINI_VOICE_NAME", base.voice_name),
            thinking_level=_get("GEMINI_THINKING_LEVEL", base.thinking_level).upper(),
            proactive_video=_get_bool("PROACTIVE_VIDEO", base.proactive_video),
            use_transcribe_live=_get_bool("USE_TRANSCRIBE_LIVE", base.use_transcribe_live),
            transcribe_languages=LANGUAGE_PRESETS[resolved_lang],
            screen_fps=fps,
            screen_max_dim=max_dim,
            jpeg_quality=jpeg_q,
            confirm_destructive=_get_bool("CONFIRM_DESTRUCTIVE", base.confirm_destructive),
            text_only=_get_bool("TEXT_ONLY", base.text_only),
            enable_screen=_get_bool("ENABLE_SCREEN", base.enable_screen),
            enable_hud=_get_bool("ENABLE_HUD", base.enable_hud),
            enable_cursor_skin=_get_bool("ENABLE_CURSOR_SKIN", base.enable_cursor_skin),
            listen_mode=resolved_mode,
            ptt_hotkey=_get("PTT_HOTKEY", base.ptt_hotkey).lower(),
            wake_word=_get("WAKE_WORD", base.wake_word).lower(),
            language_preset=resolved_lang,
            caption_mode=_get_bool("CAPTION_MODE", base.caption_mode),
            optical_theme=resolved_theme,
            motion_intensity=motion_lvl,
            reduced_motion=_get_bool("REDUCED_MOTION", base.reduced_motion),
            presence_mode=resolved_presence,
            excluded_apps=_parse_csv_tuple(env.get("EXCLUDED_APPS"), base.excluded_apps),
            sfx_enabled=_get_bool("SFX_ENABLED", base.sfx_enabled),
            sfx_volume=sfx_vol,
            master_volume=master_vol,
            quiet_startup=_get_bool("QUIET_STARTUP", base.quiet_startup),
        )
