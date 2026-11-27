"""Pydantic schemas for Next-Gen AI Football Storytelling timelines, templates, and token usage."""

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class StoryFormat(str, Enum):
    """Supported AI Football Storytelling content formats."""

    FOOTBALL_BREAKDOWN = "football_breakdown"
    UNTOLD_STORY = "untold_story"
    FOOTBALL_COMPARISON = "football_comparison"
    CONTEXT_BEHIND_CLIP = "context_behind_clip"
    PAUSE_HOOK = "pause_hook"
    FOOTBALL_WHAT_IF = "football_what_if"


class BeatRole(str, Enum):
    """Narrative arc beats for a 30-45s vertical football story."""

    HOOK = "hook"            # 00:00 - 00:03: Fast zoom, big headline, SFX
    CONTEXT = "context"      # 00:03 - 00:12: Setup situation, clip, or headline
    ANALYSIS = "analysis"    # 00:12 - 00:28: Tactical diagram, stats, freeze-frame, or simulation
    ENGAGEMENT = "engagement"  # 00:28 - 00:35: Debate question to drive comments


class VisualKind(str, Enum):
    """Programmatic visual template or media layer used to render a beat."""

    TACTICAL_2D = "tactical_2d"
    VIDEO_CLIP = "video_clip"
    FREEZE_CALLOUT = "freeze_callout"
    EDITORIAL_CARD = "editorial_card"
    STAT_COMPARISON = "stat_comparison"
    LEAGUE_TABLE = "league_table"


class SfxCue(str, Enum):
    """Procedural sound effect cues triggered at beat transitions."""

    NONE = "none"
    WHOOSH = "whoosh"
    WHISTLE = "whistle"
    IMPACT = "impact"
    POP = "pop"


class PlayerMarker(BaseModel):
    """2D pitch player marker and optional movement vector (0-100 pitch coordinates)."""

    id: str
    label: str = Field(..., description="Short jersey number or role, e.g. 'CB', 'LB', '9'")
    team: str = Field(default="home", description="'home' or 'away'")
    start_x: float = Field(..., ge=0.0, le=100.0, description="Horizontal pitch % (0=left, 100=right)")
    start_y: float = Field(..., ge=0.0, le=100.0, description="Vertical pitch % (0=top goal, 100=bottom goal)")
    end_x: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    end_y: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    highlight: bool = Field(default=False, description="Draw spotlight ring around this player")


class TacticalArrow(BaseModel):
    """Tactical pass, run, or pressing vector on the 2D pitch."""

    from_x: float = Field(..., ge=0.0, le=100.0)
    from_y: float = Field(..., ge=0.0, le=100.0)
    to_x: float = Field(..., ge=0.0, le=100.0)
    to_y: float = Field(..., ge=0.0, le=100.0)
    style: str = Field(default="run", description="'run' (solid), 'pass' (dashed), or 'danger' (red)")
    label: Optional[str] = None


class PitchZone(BaseModel):
    """Highlighted tactical space/zone on the 2D pitch (e.g. open half-space)."""

    x1: float = Field(..., ge=0.0, le=100.0)
    y1: float = Field(..., ge=0.0, le=100.0)
    x2: float = Field(..., ge=0.0, le=100.0)
    y2: float = Field(..., ge=0.0, le=100.0)
    label: Optional[str] = None
    color: str = Field(default="red", description="'red', 'amber', or 'cyan'")


class TacticalSceneSpec(BaseModel):
    """Specification for rendering an animated 1080x1920 2D football tactical board."""

    headline: str
    subheadline: Optional[str] = None
    home_name: str = "HOME"
    away_name: str = "AWAY"
    home_color: str = "#E11D48"
    away_color: str = "#2563EB"
    ball_start: Optional[List[float]] = Field(default=None, description="[x, y] ball start %")
    ball_end: Optional[List[float]] = Field(default=None, description="[x, y] ball end %")
    players: List[PlayerMarker] = Field(default_factory=list)
    arrows: List[TacticalArrow] = Field(default_factory=list)
    zones: List[PitchZone] = Field(default_factory=list)


class FreezeCalloutSpec(BaseModel):
    """Specification for annotating a freeze-frame with spotlight ring and callout."""

    source_timestamp: float = Field(default=0.0, ge=0.0)
    focus_x: float = Field(default=50.0, ge=0.0, le=100.0)
    focus_y: float = Field(default=50.0, ge=0.0, le=100.0)
    radius_pct: float = Field(default=12.0, ge=3.0, le=40.0)
    callout_text: str
    arrow_from: Optional[List[float]] = Field(default=None, description="[x_pct, y_pct] arrow origin")


class StatMetricItem(BaseModel):
    """Single comparative metric row between two players or clubs."""

    label: str
    left_value: float
    right_value: float
    left_display: Optional[str] = None
    right_display: Optional[str] = None
    higher_is_better: bool = True


class StatComparisonSpec(BaseModel):
    """Specification for a head-to-head Football Comparison visual card."""

    title: str
    subtitle: Optional[str] = None
    left_name: str
    right_name: str
    left_team: Optional[str] = None
    right_team: Optional[str] = None
    metrics: List[StatMetricItem] = Field(default_factory=list)


class LeagueTableRow(BaseModel):
    """Single club standings row for Football What-If simulations."""

    position: int
    club: str
    played: int = 34
    points: int
    goal_diff: int = 0
    zone: str = Field(
        default="safe",
        description="'champion', 'continental', 'safe', 'playoff', or 'relegation'",
    )
    highlight: bool = False


class LeagueTableSpec(BaseModel):
    """Specification for a simulated league standings / promotion-relegation card."""

    title: str
    subtitle: Optional[str] = None
    rows: List[LeagueTableRow] = Field(default_factory=list)


class EditorialCardSpec(BaseModel):
    """Specification for journalism quote, headline, context, or debate cards."""

    kicker: str = "SEPAK BOLA"
    headline: str
    body: Optional[str] = None
    quote_author: Optional[str] = None
    accent_color: str = "#F59E0B"
    background_image_path: Optional[str] = None


class VideoClipSpec(BaseModel):
    """Specification for slicing a licensed/allowed clip segment with audio ducking."""

    start_time: float = Field(..., ge=0.0)
    end_time: float = Field(..., gt=0.0)
    keep_original_audio: bool = True
    original_audio_volume: float = Field(
        default=0.22,
        ge=0.0,
        le=1.5,
        description="Source audio gain (e.g. 0.22 when ducked under VO, 1.0 when speaking directly)",
    )
    top_banner_text: Optional[str] = None
    pause_at: Optional[float] = Field(default=None, ge=1 / 30, description="Seconds into the clip before holding for narration.")


class SceneBeat(BaseModel):
    """Single narrative beat in a multi-scene storytelling video."""

    beat_id: str
    role: BeatRole
    visual_kind: VisualKind
    narration: str = Field(
        default="",
        description="Voice-over script spoken during this beat (empty string if source clip speaks alone)",
    )
    on_screen_text: str = Field(..., description="Short high-impact text displayed on screen")
    target_duration: float = Field(default=6.0, gt=0.5, le=40.0)
    actual_duration: Optional[float] = None
    start_time: float = 0.0
    end_time: float = 0.0
    zoom_effect: str = Field(
        default="subtle_in",
        description="'fast_punch', 'subtle_in', 'subtle_out', 'pan_up', or 'none'",
    )
    sfx: SfxCue = SfxCue.NONE
    audio_path: Optional[str] = None

    tactical: Optional[TacticalSceneSpec] = None
    freeze_callout: Optional[FreezeCalloutSpec] = None
    stat_comparison: Optional[StatComparisonSpec] = None
    league_table: Optional[LeagueTableSpec] = None
    editorial_card: Optional[EditorialCardSpec] = None
    video_clip: Optional[VideoClipSpec] = None


class TokenUsageCall(BaseModel):
    """Token accounting record for a single LLM invocation."""

    stage: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0


class TokenUsageReport(BaseModel):
    """Aggregated token usage and hybrid efficiency report for a story job."""

    calls: List[TokenUsageCall] = Field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    naive_multimodal_baseline_tokens: int = 60000
    savings_percentage: float = 100.0


class FactPack(BaseModel):
    """Token-frugal pre-filtered context bundle prepared locally before calling the LLM."""

    topic: str
    format: StoryFormat
    club_focus: Optional[str] = None
    language: str = "id"
    source_url: Optional[str] = None
    video_title: Optional[str] = None
    channel: Optional[str] = None
    video_duration: float = 0.0
    candidate_clips: List[Dict[str, Any]] = Field(default_factory=list)
    top_comments: List[str] = Field(default_factory=list)
    chapters: List[str] = Field(default_factory=list)
    extra_notes: Optional[str] = None
    stats_payload: Optional[Dict[str, Any]] = None
    estimated_input_tokens: int = 0


class StoryTimeline(BaseModel):
    """Complete AI Director output defining a renderable multi-beat vertical story."""

    story_id: str
    title: str
    format: StoryFormat
    club_focus: Optional[str] = None
    language: str = "id"
    hook_line: str
    engagement_question: str
    social_caption: str
    hashtags: List[str] = Field(default_factory=list)
    source_url: Optional[str] = None
    beats: List[SceneBeat]
    total_duration: float = 0.0
    token_usage: TokenUsageReport = Field(default_factory=TokenUsageReport)

    def validate_source_footage(self, has_local_source_video: bool = False) -> None:
        """Check that the script includes a playable evidence clip before rendering."""
        clips = [beat for beat in self.beats if beat.visual_kind == VisualKind.VIDEO_CLIP]
        if not clips:
            raise ValueError("Every story preset requires at least one video_clip beat with original footage.")
        if not has_local_source_video and not (self.source_url or "").strip():
            raise ValueError("Original footage is required. Set source_url or pass --source-video.")
        if self.format == StoryFormat.PAUSE_HOOK:
            opening = self.beats[0]
            if (
                opening.role != BeatRole.HOOK
                or opening.visual_kind != VisualKind.VIDEO_CLIP
                or opening.video_clip is None
                or opening.video_clip.pause_at is None
            ):
                raise ValueError("pause_hook requires a video_clip opening with pause_at.")
        for beat in clips:
            clip = beat.video_clip
            if clip is None or clip.end_time <= clip.start_time:
                raise ValueError(f"Beat '{beat.beat_id}' needs video_clip start_time and end_time in source seconds (end > start).")
            if clip.pause_at is not None:
                if round(clip.pause_at * 30) >= round((clip.end_time - clip.start_time) * 30):
                    raise ValueError(f"Beat '{beat.beat_id}' needs footage after pause_at.")
                if not beat.narration.strip():
                    raise ValueError(f"Beat '{beat.beat_id}' needs narration for the pause.")


class StoryRenderResult(BaseModel):
    """Final output manifest after TTS synthesis, template generation, and FFmpeg composition."""

    story_id: str
    video_path: str
    manifest_path: str
    script_path: str
    ass_path: Optional[str] = None
    duration: float
    file_size_bytes: int
    format: StoryFormat
    social_caption: str
    token_usage: TokenUsageReport = Field(default_factory=TokenUsageReport)
