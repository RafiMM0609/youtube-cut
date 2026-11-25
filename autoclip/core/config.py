"""Centralized application configuration and environment settings."""

import os
from functools import lru_cache
from pathlib import Path
from typing import List, Optional
from pydantic import BaseModel, Field

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


class Settings(BaseModel):
    """Centralized enterprise configuration system.

    Reads configuration from environment variables (prefixed with AUTOCLIP_)
    or falls back to production defaults.
    """

    # General Application Info
    app_name: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_APP_NAME", "AutoClip Studio Enterprise")
    )
    app_env: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_ENV", "production")
    )
    log_level: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_LOG_LEVEL", "INFO")
    )

    # Processing Limits
    max_video_duration_seconds: int = Field(
        default_factory=lambda: int(os.getenv("AUTOCLIP_MAX_DURATION", "14400"))
    )

    # File System Paths
    base_dir: Path = Field(
        default_factory=lambda: Path(os.getenv("AUTOCLIP_BASE_DIR", str(Path.cwd())))
    )
    output_dir: Path = Field(
        default_factory=lambda: Path(os.getenv("AUTOCLIP_OUTPUT_DIR", "./output"))
    )
    temp_dir: Path = Field(
        default_factory=lambda: Path(os.getenv("AUTOCLIP_TEMP_DIR", "./temp"))
    )

    # YouTube Extractor & Network Defaults
    youtube_player_clients: List[str] = Field(
        default=["android", "ios", "web"]
    )
    request_timeout: int = Field(default=10)
    user_agent: str = Field(
        default="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
    default_sub_lang: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_DEFAULT_SUB_LANG", "id")
    )
    fallback_sub_lang: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_FALLBACK_SUB_LANG", "en")
    )

    # Video Rendering & FFmpeg Defaults
    default_aspect_ratio: str = "9:16"
    default_render_mode: str = "blur_background"
    # Gameplay highlights are short (a clutch, a reaction, a fail). A 25-60s
    # window padded short moments into filler, which read as "wrong section".
    default_min_duration: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_MIN_DURATION", "15.0"))
    )
    default_max_duration: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_MAX_DURATION", "35.0"))
    )
    default_top_clips: int = 3
    video_bitrate: str = "6000k"
    audio_bitrate: str = "192k"
    ffmpeg_preset: str = "fast"
    loudnorm_target_i: float = -16.0
    loudnorm_target_tp: float = -1.5
    loudnorm_target_lra: float = 11.0

    # Phase 1: Peak Scaling & Candidate Diversity Settings
    peak_smoothing_seconds: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_PEAK_SMOOTHING_SECONDS", "12.0"))
    )
    peak_min_distance_seconds: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_PEAK_MIN_DISTANCE_SECONDS", "10.0"))
    )
    peak_prominence_ratio: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_PEAK_PROMINENCE_RATIO", "0.15"))
    )
    peak_min_threshold: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_PEAK_MIN_THRESHOLD", "0.10"))
    )
    min_separation_seconds: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_MIN_SEPARATION_SECONDS", "90.0"))
    )

    # Phase 2: Audio Analysis & Multi-Signal Scoring Weights
    enable_audio_analysis: bool = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_ENABLE_AUDIO", "true").lower() in ("true", "1", "yes")
    )
    weight_audio: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_WEIGHT_AUDIO", "0.35"))
    )
    weight_heatmap: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_WEIGHT_HEATMAP", "0.25"))
    )
    weight_transcript: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_WEIGHT_TRANSCRIPT", "0.15"))
    )
    weight_speech: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_WEIGHT_SPEECH", "0.10"))
    )
    weight_comment: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_WEIGHT_COMMENT", "0.10"))
    )
    weight_chapter: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_WEIGHT_CHAPTER", "0.05"))
    )

    # Heatmap Informativeness (flatness) Detection
    # Edited gameplay is pre-trimmed, so its replay curve is often flat and
    # peak-picking there is arbitrary. These thresholds decide when to distrust it.
    heatmap_flat_min_dynamic_range: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_HEATMAP_FLAT_MIN_RANGE", "0.25"))
    )
    heatmap_flat_min_prominence_ratio: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_HEATMAP_FLAT_MIN_PROMINENCE", "0.20"))
    )

    # Tebar.app Social Publisher Integration
    tebar_api_key: Optional[str] = Field(
        default_factory=lambda: os.getenv("TEBAR_API_KEY", "")
    )
    tebar_api_base: str = Field(
        default_factory=lambda: os.getenv("TEBAR_API_BASE", "https://api.tebar.app/v1")
    )
    tebar_auto_publish: bool = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_TEBAR_AUTO_PUBLISH", "false").lower() in ("true", "1", "yes")
    )

    # Next-Gen AI Football Storytelling & Hybrid Director Settings
    llm_provider: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_LLM_PROVIDER", "auto")
    )
    gemini_api_key: Optional[str] = Field(
        default_factory=lambda: os.getenv("GEMINI_API_KEY", "")
    )
    gemini_filter_model: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_GEMINI_FILTER_MODEL", "gemini-2.5-flash")
    )
    gemini_writer_model: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_GEMINI_WRITER_MODEL", "gemini-2.5-flash")
    )
    openai_api_key: Optional[str] = Field(
        default_factory=lambda: os.getenv("OPENAI_API_KEY", "")
    )
    llm_base_url: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_LLM_BASE_URL", "https://api.openai.com/v1")
    )
    openai_filter_model: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_OPENAI_FILTER_MODEL", "gpt-4o-mini")
    )
    openai_writer_model: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_OPENAI_WRITER_MODEL", "gpt-4o-mini")
    )
    max_factpack_tokens: int = Field(
        default_factory=lambda: int(os.getenv("AUTOCLIP_MAX_FACTPACK_TOKENS", "2500"))
    )

    # Voice-Over (TTS) Settings
    tts_provider: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_TTS_PROVIDER", "auto")
    )
    tts_voice_id: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_TTS_VOICE", "id-ID-ArdiNeural")
    )
    tts_rate: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_TTS_RATE", "+8%")
    )
    tts_openai_model: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_TTS_OPENAI_MODEL", "gpt-4o-mini-tts")
    )
    tts_openai_voice: str = Field(
        default_factory=lambda: os.getenv("AUTOCLIP_TTS_OPENAI_VOICE", "onyx")
    )
    story_target_duration: float = Field(
        default_factory=lambda: float(os.getenv("AUTOCLIP_STORY_TARGET_DURATION", "35.0"))
    )

    def ensure_directories(self) -> None:
        """Ensures that required runtime directories exist on disk."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Returns singleton instance of application Settings."""
    s = Settings()
    s.ensure_directories()
    return s


settings = get_settings()
