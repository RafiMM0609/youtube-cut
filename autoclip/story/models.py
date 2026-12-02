"""Pydantic schemas for Next-Gen AI Football Storytelling timelines, templates, and token usage."""

from enum import Enum
from typing import Annotated, Any, Dict, List, Optional
from pydantic import BaseModel, Field, StringConstraints, model_validator


class StoryFormat(str, Enum):
    """Supported AI Football Storytelling content formats."""

    FOOTBALL_BREAKDOWN = "football_breakdown"
    UNTOLD_STORY = "untold_story"
    FOOTBALL_COMPARISON = "football_comparison"
    CONTEXT_BEHIND_CLIP = "context_behind_clip"
    PAUSE_HOOK = "pause_hook"
    FOCUS_TRACK = "focus_track"
    TUNNEL_VISION = "tunnel_vision"
    PODCAST_EXPLAINER = "podcast_explainer"
    FOOTBALL_WHAT_IF = "football_what_if"

    @classmethod
    def _missing_(cls, value: object) -> "StoryFormat | None":
        if value == "jj_mix":
            return cls.FOCUS_TRACK
        return None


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


class FramingKeyframe(BaseModel):
    """Camera center in normalized source coordinates at a clip-relative time."""

    time: float = Field(ge=0, allow_inf_nan=False)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    zoom: float = Field(ge=1, le=3.15)


class PlayerFocusSpec(BaseModel):
    """Verified player label and ring position before the action."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=48)]
    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(gt=0, allow_inf_nan=False)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    end_x: Optional[float] = Field(default=None, ge=0, le=1)
    end_y: Optional[float] = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def validate_path(self) -> "PlayerFocusSpec":
        if self.end - self.start < 1 / 30:
            raise ValueError("Player focus needs at least one frame between start and end.")
        if (self.end_x is None) != (self.end_y is None):
            raise ValueError("Provide both end_x and end_y for a moving player focus.")
        if any(char in self.name for char in "\r\n\t"):
            raise ValueError("Player focus name must fit on a single line.")
        return self


class TunnelVisionPoint(BaseModel):
    """Spotlight center in normalized source coordinates at a clip-relative time."""

    time: float = Field(ge=0.0, allow_inf_nan=False)
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)


class TunnelVisionSpec(BaseModel):
    """Broadcast Kinetic Strip + moving dark spotlight keyhole spec for tunnel_vision."""

    track_kicker: str = "TUNNEL VISION • SUDUT PANDANG PEMAIN"
    freeze_kicker: str = "PANDANGAN TERBATAS"
    freeze_line1: str = "CUMA LIHAT BOLA,"
    freeze_highlight: str = "TEMBAK ATAU UMPAN?"
    freeze_subline: str = "Pilih sebelum layar dibuka!"
    reveal_kicker: str = "FULL REVEAL"
    reveal_line1: str = "TANPA RAGU,"
    reveal_highlight: str = "LANGSUNG TEMBAK!"
    reveal_subline: str = "Kamu berani ambil risiko ini?"
    reveal_vo_delay: float = Field(default=4.5, ge=0.0, le=20.0)
    inner_radius: int = Field(default=122, ge=60, le=260)
    outer_radius: int = Field(default=210, ge=100, le=380)
    accent_color: str = "#FACC15"
    points: List[TunnelVisionPoint] = Field(default_factory=list, max_length=24)


class PodcastSubtitleCue(BaseModel):
    """Clip-relative subtitle cue for podcast_explainer."""

    start: float = Field(ge=0.0, allow_inf_nan=False)
    end: float = Field(gt=0.0, allow_inf_nan=False)
    text: str


class PodcastStepItem(BaseModel):
    """Single step card in a `process_flow` explainer scene."""

    appear_at: float = Field(default=0.1, ge=0.0)
    title: str
    description: str = ""
    highlight: bool = False


class PodcastChartBar(BaseModel):
    """Animated comparison bar in an `animated_chart` explainer scene."""

    label: str
    caption: str
    appear_at: float = Field(default=1.5, ge=0.0)
    color: str = Field(default="teal", description="'teal' or 'vermilion'")


class PodcastBulletItem(BaseModel):
    """Single vector-badged bullet in a `takeaway_card` explainer scene."""

    appear_at: float = Field(default=0.6, ge=0.0)
    kind: str = Field(default="check", description="'check' or 'x'")
    title: str
    description: str = ""


class PodcastExplainerScene(BaseModel):
    """Full-screen visual explanation window synced to speaker audio."""

    start: float = Field(ge=0.0, allow_inf_nan=False)
    end: float = Field(gt=0.0, allow_inf_nan=False)
    kind: str = Field(
        default="process_flow",
        description="'process_flow', 'animated_chart', 'takeaway_card', 'myth_vs_fact', or 'custom_svg'",
    )
    kicker: str = "EXPLAINER"
    title_lines: List[str] = Field(default_factory=list)
    steps: List[PodcastStepItem] = Field(default_factory=list)
    curve_label: Optional[str] = None
    curve_tag: Optional[str] = None
    bars_label: Optional[str] = None
    bars: List[PodcastChartBar] = Field(default_factory=list)
    hero_kicker: Optional[str] = None
    hero_lines: List[str] = Field(default_factory=list)
    bullets: List[PodcastBulletItem] = Field(default_factory=list)
    svg_markup: Optional[str] = Field(
        default=None,
        description="Optional custom animated SVG illustration markup rendered via HTML5/SVG engine.",
    )
    footer_pills: List[PodcastStepItem] = Field(
        default_factory=list,
        description="Optional concise kinetic footer pills (max 2) below a custom_svg illustration.",
    )
    html_path: Optional[str] = Field(
        default=None,
        description="Optional path to a custom self-contained HTML animation file exposing window.__setTime(t).",
    )


class PodcastExplainerSpec(BaseModel):
    """Full-screen cutaway podcast explainer spec (Full Speaker <-> Full Animated Canvas)."""

    theme: str = Field(
        default="swiss_minimal",
        description="Color theme: 'swiss_minimal', 'editorial_paper', 'dark_neon', or 'midnight_emerald'.",
    )
    hook_kicker: str = "PODCAST EXPLAINER"
    hook_lines: List[str] = Field(default_factory=list)
    hook_end: float = Field(default=6.0, ge=0.0)
    transition_duration: float = Field(default=0.45, ge=0.15, le=1.5)
    speaker_crop_w: float = Field(default=0.52, gt=0.1, le=1.0)
    speaker_crop_h: float = Field(default=0.60, gt=0.1, le=1.0)
    speaker_crop_x: float = Field(default=0.24, ge=0.0, le=0.9)
    speaker_crop_y: float = Field(default=0.0, ge=0.0, le=0.9)
    scenes: List[PodcastExplainerScene] = Field(default_factory=list, max_length=12)
    subtitles: List[PodcastSubtitleCue] = Field(default_factory=list)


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
    framing: List[FramingKeyframe] = Field(default_factory=list, max_length=12)
    player_focus: Optional[PlayerFocusSpec] = Field(default=None)
    tunnel_vision: Optional[TunnelVisionSpec] = Field(default=None)
    podcast_explainer: Optional[PodcastExplainerSpec] = Field(default=None)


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
    target_duration: float = Field(default=6.0, gt=0.5, le=180.0)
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

    @model_validator(mode="before")
    @classmethod
    def restore_legacy_match_audio(cls, data: Any) -> Any:
        if not isinstance(data, dict) or data.get("format") != "jj_mix":
            return data
        beats = data.get("beats")
        if not isinstance(beats, list):
            return data
        converted = []
        for beat in beats:
            clip = beat.get("video_clip") if isinstance(beat, dict) else None
            if isinstance(clip, dict) and clip.get("original_audio_volume") == 0.12:
                beat = {**beat, "video_clip": {**clip, "original_audio_volume": 1.0}}
            converted.append(beat)
        return {**data, "beats": converted}

    def validate_source_footage(self, has_local_source_video: bool = False) -> None:
        """Check that the script includes a playable evidence clip before rendering."""
        clips = [beat for beat in self.beats if beat.visual_kind == VisualKind.VIDEO_CLIP]
        if not clips:
            raise ValueError("Every story preset requires at least one video_clip beat with original footage.")
        if not has_local_source_video and not (self.source_url or "").strip():
            raise ValueError("Original footage is required. Set source_url or pass --source-video.")
        if self.format == StoryFormat.FOCUS_TRACK:
            if len(clips) != len(self.beats):
                raise ValueError("focus_track requires video_clip beats throughout.")
            if any(b.narration.strip() or (b.video_clip and b.video_clip.pause_at is not None) for b in clips):
                raise ValueError("focus_track uses continuous match footage. Leave narration and pause_at empty.")
        if self.format == StoryFormat.PAUSE_HOOK:
            opening = self.beats[0]
            if (
                opening.role != BeatRole.HOOK
                or opening.visual_kind != VisualKind.VIDEO_CLIP
                or opening.video_clip is None
                or opening.video_clip.pause_at is None
            ):
                raise ValueError("pause_hook requires a video_clip opening with pause_at.")
        if self.format == StoryFormat.TUNNEL_VISION:
            opening = self.beats[0]
            if (
                opening.role != BeatRole.HOOK
                or opening.visual_kind != VisualKind.VIDEO_CLIP
                or opening.video_clip is None
                or opening.video_clip.pause_at is None
                or opening.video_clip.tunnel_vision is None
            ):
                raise ValueError("tunnel_vision requires a video_clip opening with pause_at and tunnel_vision spec.")
            tv_points = opening.video_clip.tunnel_vision.points
            if tv_points:
                tv_times = [pt.time for pt in tv_points]
                if (
                    tv_times[0] != 0
                    or tv_times[-1] > opening.video_clip.pause_at + 0.05
                    or any(a >= b for a, b in zip(tv_times, tv_times[1:]))
                ):
                    raise ValueError(
                        "tunnel_vision points must start at time=0 and increase strictly up to pause_at."
                    )
        if self.format == StoryFormat.PODCAST_EXPLAINER:
            opening = self.beats[0]
            if (
                opening.role != BeatRole.HOOK
                or opening.visual_kind != VisualKind.VIDEO_CLIP
                or opening.video_clip is None
                or opening.video_clip.podcast_explainer is None
            ):
                raise ValueError("podcast_explainer requires a video_clip opening with podcast_explainer spec.")
            pe = opening.video_clip.podcast_explainer
            if not pe.scenes:
                raise ValueError("podcast_explainer requires at least one visual explainer scene.")
            clip_len = opening.video_clip.end_time - opening.video_clip.start_time
            prev_end = -1.0
            for scene in pe.scenes:
                if scene.end <= scene.start or scene.start < prev_end - 1e-6 or scene.start >= clip_len:
                    raise ValueError(
                        "podcast_explainer scenes must be non-overlapping, ordered, and start within the clip duration."
                    )
                prev_end = scene.end
        for beat in clips:
            clip = beat.video_clip
            if clip is None or clip.end_time <= clip.start_time:
                raise ValueError(f"Beat '{beat.beat_id}' needs video_clip start_time and end_time in source seconds (end > start).")
            times = [point.time for point in clip.framing]
            if times and (
                self.format != StoryFormat.FOCUS_TRACK
                or times[0] != 0
                or times[-1] > clip.end_time - clip.start_time + 1e-8
                or any(a >= b for a, b in zip(times, times[1:]))
            ):
                raise ValueError(f"Beat '{beat.beat_id}' needs focus_track framing times increasing from 0 within the clip.")
            if clip.player_focus and (
                self.format != StoryFormat.FOCUS_TRACK
                or clip.player_focus.end > clip.end_time - clip.start_time + 1e-8
            ):
                raise ValueError(f"Beat '{beat.beat_id}' needs focus_track player focus times within the clip.")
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
