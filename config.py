"""Configuration settings for the Gemini 4 Live desktop assistant."""

from __future__ import annotations

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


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

    @classmethod
    def from_env(
        cls,
        *,
        text_only: bool = False,
        enable_screen: bool = True,
        enable_hud: bool = True,
        screen_fps: float | None = None,
        thinking_level: str | None = None,
        proactive_video: bool | None = None,
        use_transcribe_live: bool | None = None,
    ) -> "AppConfig":
        """Build configuration from environment variables with optional overrides."""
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
                else os.getenv("PROACTIVE_VIDEO", "false").lower() in {"1", "true", "yes"}
            ),
            use_transcribe_live=(
                use_transcribe_live
                if use_transcribe_live is not None
                else os.getenv("USE_TRANSCRIBE_LIVE", "false").lower() in {"1", "true", "yes"}
            ),
            screen_fps=(
                screen_fps
                if screen_fps is not None
                else float(os.getenv("SCREEN_FPS", "10.0"))
            ),
            screen_max_dim=int(os.getenv("SCREEN_MAX_DIM", "1024")),
            jpeg_quality=int(os.getenv("JPEG_QUALITY", "72")),
            confirm_destructive=os.getenv("CONFIRM_DESTRUCTIVE", "true").lower()
            in {"1", "true", "yes"},
            text_only=text_only,
            enable_screen=enable_screen,
            enable_hud=enable_hud,
        )
