"""Unit tests for the `podcast_explainer` dynamic-split preset."""

from pathlib import Path
import pytest

from autoclip.composer.podcast_explainer import (
    PODCAST_THEMES,
    build_podcast_explainer_html,
    build_slide_y_expr,
    make_hook_overlay,
    make_paper_base,
    render_explainer_scene_frame,
    render_podcast_preview_sheet,
)
from autoclip.director.agent_workflow import AgentStoryHelper
from autoclip.story.models import PodcastExplainerScene, StoryFormat


def test_podcast_explainer_skeleton_and_validate():
    skeleton = AgentStoryHelper.build_skeleton(
        story_format="podcast_explainer",
        topic="Kenapa Baju Muncul Bercak Garam?",
        source_url="https://youtu.be/hryZn0_nouI",
    )
    assert skeleton.format == StoryFormat.PODCAST_EXPLAINER
    assert skeleton.beats[0].video_clip is not None
    assert skeleton.beats[0].video_clip.podcast_explainer is not None
    assert len(skeleton.beats[0].video_clip.podcast_explainer.scenes) == 3

    timeline, warnings = AgentStoryHelper.validate_and_normalize(
        skeleton.model_dump(mode="json"),
        has_local_source_video=True,
    )
    assert timeline.format == StoryFormat.PODCAST_EXPLAINER
    assert warnings == []


def test_podcast_explainer_rejects_overlapping_scenes():
    skeleton = AgentStoryHelper.build_skeleton(
        story_format="podcast_explainer",
        topic="Test Overlap",
        source_url="https://youtu.be/hryZn0_nouI",
    )
    assert skeleton.beats[0].video_clip is not None
    assert skeleton.beats[0].video_clip.podcast_explainer is not None
    skeleton.beats[0].video_clip.podcast_explainer.scenes = [
        PodcastExplainerScene(start=5.0, end=15.0, kind="process_flow"),
        PodcastExplainerScene(start=12.0, end=20.0, kind="animated_chart"),
    ]
    with pytest.raises(ValueError, match="non-overlapping"):
        skeleton.validate_source_footage(has_local_source_video=True)


def test_podcast_explainer_slide_expr_and_all_scene_frames(tmp_path: Path):
    expr = build_slide_y_expr([(6.8, 17.6), (21.5, 38.0)], 48.0, 0.45, -1114.0, 0.0)
    assert "if(lt(t," in expr

    hook = make_hook_overlay(tmp_path / "hook.png", "MITOS & FAKTA", ["Baris 1", "Baris 2"])
    assert hook.is_file() and hook.stat().st_size > 0

    skeleton = AgentStoryHelper.build_skeleton(
        story_format="podcast_explainer",
        topic="Test Render",
        source_url="https://youtu.be/hryZn0_nouI",
    )
    assert skeleton.beats[0].video_clip is not None
    assert skeleton.beats[0].video_clip.podcast_explainer is not None
    base = make_paper_base()
    for sc in skeleton.beats[0].video_clip.podcast_explainer.scenes:
        im = render_explainer_scene_frame(base, sc, sc.start + 3.0, 40.0)
        assert im.size == (1080, 1920)

    # Verify default swiss_minimal theme, 4 built-in themes, and HTML5/SVG generator
    spec = skeleton.beats[0].video_clip.podcast_explainer
    assert spec.theme == "swiss_minimal"
    assert {"swiss_minimal", "editorial_paper", "dark_neon", "midnight_emerald"} <= set(PODCAST_THEMES)
    spec.scenes[0].svg_markup = '<svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="30"/></svg>'
    html_out = build_podcast_explainer_html(spec, 40.0, tmp_path / "scenes.html")
    content = html_out.read_text(encoding="utf-8")
    assert "#FAFAFA" in content
    assert "window.__setTime" in content
    assert "<circle" in content

    # Verify fast scene preview sheet builder (Pillow fallback mode for deterministic unit test speed)
    preview_info = render_podcast_preview_sheet(
        skeleton,
        tmp_path / "preview_svg.jpg",
        work_dir=tmp_path / "tmp_prev",
        prefer_html=False,
    )
    assert preview_info["scene_count"] == 3
    assert preview_info["theme"] == "swiss_minimal"
    assert Path(preview_info["output_path"]).is_file()
