"""Domain models for AutoClip Studio."""

from enum import Enum
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

from autoclip.core.config import get_settings


class AspectRatio(str, Enum):
    """Output video aspect ratio targets."""
    VERTICAL_9_16 = "9:16"    # Standard TikTok, Shorts, Reels (1080x1920)
    SQUARE_1_1 = "1:1"        # Instagram Feed (1080x1080)
    HORIZONTAL_16_9 = "16:9"  # Standard YouTube/Landscape (1920x1080)


class RenderMode(str, Enum):
    """Reframing modes for landscape to vertical video."""
    BLUR_BACKGROUND = "blur_background"  # Blurred blown-up background with crisp center video
    CENTER_CROP = "center_crop"          # Pure centered vertical crop
    FIT = "fit"                          # Letterboxed with black bars


class JobStatus(str, Enum):
    """Lifecycle status for a video clipping job."""
    PENDING = "pending"
    EXTRACTING = "extracting"
    ANALYZING = "analyzing"
    RENDERING = "rendering"
    COMPLETED = "completed"
    FAILED = "failed"


class HeatmapPoint(BaseModel):
    """Single point in YouTube's most replayed heatmap curve."""
    start_time: float = Field(..., description="Segment start in seconds")
    end_time: float = Field(..., description="Segment end in seconds")
    value: float = Field(..., description="Normalized replay intensity [0.0 - 1.0]")


class Chapter(BaseModel):
    """Video chapter marker."""
    title: str
    start_time: float
    end_time: float


class SubtitleSegment(BaseModel):
    """Timed subtitle / caption sentence or chunk."""
    start_time: float
    end_time: float
    text: str


class CommentSignal(BaseModel):
    """Viewer comment containing highlight timestamps."""
    author: str
    text: str
    timestamp_seconds: float
    like_count: int = 0


class AudioSample(BaseModel):
    """Single audio energy sample derived from FFmpeg RMS analysis."""
    timestamp: float = Field(..., description="Sample timestamp in seconds")
    rms_db: float = Field(..., description="Raw RMS level in dB")
    rms_norm: float = Field(..., description="Normalized RMS level [0.0 - 1.0]")
    rms_delta: float = Field(default=0.0, description="Positive first difference of normalized RMS")


class SilenceInterval(BaseModel):
    """Interval of detected silence / dead air."""
    start_time: float
    end_time: float
    duration: float


class AudioAnalysisResult(BaseModel):
    """Summary of full-track audio excitement analysis."""
    samples: List[AudioSample] = Field(default_factory=list)
    silence_intervals: List[SilenceInterval] = Field(default_factory=list)
    mean_rms_norm: float = 0.0
    is_available: bool = False


class ScoreBreakdown(BaseModel):
    """Detailed score components for a candidate highlight."""
    heatmap_score: float = 0.0
    audio_score: float = 0.0
    comment_score: float = 0.0
    transcript_score: float = 0.0
    chapter_score: float = 0.0
    speech_score: float = 0.0


class HighlightCandidate(BaseModel):
    """Algorithmic highlight candidate detected from video signals."""
    id: str
    start_time: float
    end_time: float
    duration: float
    composite_score: float
    breakdown: ScoreBreakdown
    label: str
    transcript_snippet: Optional[str] = None
    confidence_tier: str = "HIGH"  # HIGH, MEDIUM, LOW


class VideoMetadata(BaseModel):
    """Complete extracted metadata & signals from YouTube video."""
    id: str
    url: str
    title: str
    channel: str
    duration: float
    view_count: Optional[int] = None
    like_count: Optional[int] = None
    thumbnail_url: Optional[str] = None
    description: Optional[str] = None
    chapters: List[Chapter] = []
    heatmap: List[HeatmapPoint] = []
    subtitles: List[SubtitleSegment] = []
    subtitle_language: Optional[str] = None
    comments_with_timestamps: List[CommentSignal] = []
    audio_analysis: Optional[AudioAnalysisResult] = None
    has_heatmap: bool = False
    has_subtitles: bool = False
    has_audio_analysis: bool = False



class ClipperConfig(BaseModel):
    """Runtime configuration for clipping and rendering."""
    target_aspect_ratio: AspectRatio = AspectRatio.VERTICAL_9_16
    render_mode: RenderMode = RenderMode.BLUR_BACKGROUND
    min_clip_duration: float = Field(default_factory=lambda: get_settings().default_min_duration, description="Minimum clip length in seconds")
    max_clip_duration: float = Field(default_factory=lambda: get_settings().default_max_duration, description="Maximum clip length in seconds")
    top_clips_count: int = Field(default_factory=lambda: get_settings().default_top_clips, description="Number of highlight clips to generate")
    enable_subtitles: bool = Field(default=True, description="Burn stylized subtitles into video")
    subtitle_language: str = Field(default_factory=lambda: get_settings().default_sub_lang, description="Preferred subtitle language code (default: 'id')")
    enable_loudnorm: bool = Field(default=True, description="Normalize audio to EBU R128 (-16 LUFS)")
    enable_audio_analysis: bool = Field(default_factory=lambda: get_settings().enable_audio_analysis, description="Enable local audio excitement analysis")
    output_dir: str = Field(default_factory=lambda: str(get_settings().output_dir), description="Destination directory for rendered clips")
    video_bitrate: str = Field(default_factory=lambda: get_settings().video_bitrate, description="H.264 video target bitrate")
    audio_bitrate: str = Field(default_factory=lambda: get_settings().audio_bitrate, description="AAC audio bitrate")
    ffmpeg_preset: str = Field(default_factory=lambda: get_settings().ffmpeg_preset, description="FFmpeg encoding preset")


class RenderedClip(BaseModel):
    """Manifest for a successfully rendered clip."""
    clip_id: str
    file_path: str
    file_size_bytes: int
    duration: float
    start_time: float
    end_time: float
    title: str
    transcript: Optional[str] = None
    composite_score: float


class ClipJob(BaseModel):
    """Stateful record of an end-to-end clipping request."""
    job_id: str
    video_url: str
    status: JobStatus = JobStatus.PENDING
    progress: float = 0.0
    stage_message: str = "Job created"
    metadata: Optional[VideoMetadata] = None
    candidates: List[HighlightCandidate] = []
    rendered_clips: List[RenderedClip] = []
    error: Optional[str] = None
    created_at: str
    completed_at: Optional[str] = None
