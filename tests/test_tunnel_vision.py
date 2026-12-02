"""Unit tests for the `tunnel_vision` story preset."""

from pathlib import Path
import pytest

from autoclip.composer.tunnel_vision import (
    build_piecewise_expr,
    make_broadcast_strip,
    make_spotlight_mask,
    make_subtitle_bar,
)
from autoclip.director.agent_workflow import AgentStoryHelper
from autoclip.story.models import StoryFormat, TunnelVisionPoint


def test_tunnel_vision_skeleton_and_validate():
    skeleton = AgentStoryHelper.build_skeleton(
        story_format="tunnel_vision",
        topic="PSG 4-2 Barcelona",
        club_focus="PSG",
        source_url="https://youtu.be/nzuvnoyIcH8",
    )
    assert skeleton.format == StoryFormat.TUNNEL_VISION
    assert skeleton.beats[0].video_clip is not None
    assert skeleton.beats[0].video_clip.tunnel_vision is not None

    timeline, warnings = AgentStoryHelper.validate_and_normalize(
        skeleton.model_dump(mode="json"),
        has_local_source_video=True,
    )
    assert timeline.format == StoryFormat.TUNNEL_VISION
    assert warnings == []


def test_tunnel_vision_rejects_unordered_points():
    skeleton = AgentStoryHelper.build_skeleton(
        story_format="tunnel_vision",
        topic="Test",
        source_url="https://youtu.be/nzuvnoyIcH8",
    )
    assert skeleton.beats[0].video_clip is not None
    assert skeleton.beats[0].video_clip.tunnel_vision is not None
    skeleton.beats[0].video_clip.tunnel_vision.points = [
        TunnelVisionPoint(time=0.0, x=0.5, y=0.5),
        TunnelVisionPoint(time=2.0, x=0.6, y=0.5),
        TunnelVisionPoint(time=1.0, x=0.7, y=0.5),
    ]
    with pytest.raises(ValueError, match="strictly up to pause_at"):
        skeleton.validate_source_footage(has_local_source_video=True)


def test_piecewise_expr_and_overlays(tmp_path: Path):
    expr = build_piecewise_expr([(0.0, 100.0), (2.0, 300.0)])
    assert "if(lt(t,2.000)" in expr

    mask = make_spotlight_mask(tmp_path / "mask.png")
    strip = make_broadcast_strip(
        tmp_path / "strip.png",
        kicker="FULL REVEAL",
        line1="TANPA RAGU,",
        highlight="ROKET VITINHA!",
        subline="Berani tembak?",
    )
    sub = make_subtitle_bar(tmp_path / "sub.png", "Pandanganmu cuma segini. Berani tembak?")
    assert mask.is_file() and mask.stat().st_size > 0
    assert strip.is_file() and strip.stat().st_size > 0
    assert sub.is_file() and sub.stat().st_size > 0
