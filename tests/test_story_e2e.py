"""End-to-end tests for Next-Gen AI Football Storytelling Composer, Orchestrator, and CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from autoclip.cli import main
from autoclip.composer.timeline_composer import TimelineComposer
from autoclip.director.agent_workflow import AgentStoryHelper
from autoclip.pipeline.story_orchestrator import StoryOrchestrator
from autoclip.story.models import (
    BeatRole,
    EditorialCardSpec,
    PlayerFocusSpec,
    SceneBeat,
    SfxCue,
    StoryFormat,
    StoryRenderResult,
    StoryTimeline,
    VideoClipSpec,
    VisualKind,
)
from autoclip.tts.synthesizer import VoiceOverSynthesizer


def _ffprobe_streams(video_path: Path) -> dict:
    """Inspect video and audio streams of an MP4 via ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


def _assert_valid_vertical_mp4(video_path: Path, min_duration: float = 1.0) -> dict:
    """Assert that video_path is a valid 1080x1920 H.264 + AAC MP4."""
    assert video_path.is_file(), f"Missing output video: {video_path}"
    assert video_path.stat().st_size > 0, "Output video is empty"

    info = _ffprobe_streams(video_path)
    streams = info.get("streams", [])
    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]

    assert len(v_streams) == 1, f"Expected 1 video stream, got {len(v_streams)}"
    assert len(a_streams) == 1, f"Expected 1 audio stream, got {len(a_streams)}"

    v = v_streams[0]
    a = a_streams[0]
    assert v.get("codec_name") == "h264"
    assert int(v.get("width", 0)) == 1080
    assert int(v.get("height", 0)) == 1920
    assert a.get("codec_name") == "aac"

    duration = float(info.get("format", {}).get("duration", 0.0))
    assert duration > min_duration, f"Expected duration > {min_duration}s, got {duration}s"
    return info


@pytest.fixture
def local_footage(tmp_path: Path) -> Path:
    source = tmp_path / "source.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
         "testsrc2=size=320x180:rate=30:duration=16", "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=44100:duration=16", "-c:v", "libx264",
         "-preset", "ultrafast", "-c:a", "aac", str(source)],
        check=True,
    )
    return source


def test_e2e_football_breakdown_persija(tmp_path: Path, local_footage: Path) -> None:
    """Full render of MVP 1 (football_breakdown for Persija Jakarta) offline."""
    out_dir = tmp_path / "breakdown_out"
    composer = TimelineComposer(temp_dir=tmp_path / "temp")
    orchestrator = StoryOrchestrator(composer=composer)

    result = orchestrator.run_story(
        topic="Kenapa Lini Belakang Persija Sering Kebobolan di Menit Akhir?",
        story_format=StoryFormat.FOOTBALL_BREAKDOWN,
        output_dir=out_dir,
        source_video_path=local_footage,
        club_focus="Persija Jakarta",
        llm_provider="rule_based",
        tts_provider="synthetic",
        target_duration=16.0,
        preset="ultrafast",
    )

    video_path = Path(result.video_path)
    _assert_valid_vertical_mp4(video_path, min_duration=8.0)

    assert result.format == StoryFormat.FOOTBALL_BREAKDOWN
    assert result.ass_path and Path(result.ass_path).is_file()
    assert Path(result.manifest_path).is_file()
    assert Path(result.script_path).is_file()
    assert result.duration > 8.0


def test_e2e_context_behind_clip_with_local_source(tmp_path: Path) -> None:
    """Full render of MVP 2 (context_behind_clip) with a synthetic 640x360 source video and VIDEO_CLIP beat."""
    source_mp4 = tmp_path / "source_clip.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=640x360:rate=30:duration=6",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100:duration=6",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(source_mp4),
        ],
        check=True,
    )

    timeline = StoryTimeline(
        story_id="story_ctx_test",
        title="Konteks Kartu Merah Kontroversial",
        format=StoryFormat.CONTEXT_BEHIND_CLIP,
        club_focus="PSM Makassar",
        hook_line="Jangan cuma lihat cuplikannya!",
        engagement_question="Layak kartu merah atau cukup kuning?",
        social_caption="Konteks di balik momen PSM Makassar #Liga1",
        hashtags=["Liga1", "PSMMakassar"],
        beats=[
            SceneBeat(
                beat_id="beat_1_hook",
                role=BeatRole.HOOK,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration="Ini cerita di balik momen panas PSM Makassar.",
                on_screen_text="CERITA DI BALIK KLIP",
                target_duration=2.5,
                zoom_effect="fast_punch",
                sfx=SfxCue.WHOOSH,
                editorial_card=EditorialCardSpec(
                    kicker="BEHIND THE CLIP",
                    headline="Momen Kontroversial PSM",
                    body="Tensi memuncak di babak kedua.",
                ),
            ),
            SceneBeat(
                beat_id="beat_2_context",
                role=BeatRole.CONTEXT,
                visual_kind=VisualKind.VIDEO_CLIP,
                narration="Perhatikan kontak yang terjadi di sisi lapangan.",
                on_screen_text="CUPLIKAN MOMEN KUNCI",
                target_duration=4.0,
                zoom_effect="none",
                sfx=SfxCue.NONE,
                video_clip=VideoClipSpec(
                    start_time=0.5,
                    end_time=4.0,
                    keep_original_audio=True,
                    original_audio_volume=0.22,
                    top_banner_text="MOMEN KRUSIAL LIGA 1",
                ),
            ),
            SceneBeat(
                beat_id="beat_3_engagement",
                role=BeatRole.ENGAGEMENT,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration="Menurut kamu layak kartu merah?",
                on_screen_text="LAYAK KARTU MERAH?",
                target_duration=2.5,
                zoom_effect="subtle_out",
                sfx=SfxCue.POP,
                editorial_card=EditorialCardSpec(
                    kicker="OPINI KAMU",
                    headline="Kartu Merah atau Kuning?",
                    body="Tulis pendapatmu di komentar!",
                ),
            ),
        ],
    )

    out_dir = tmp_path / "context_out"
    composer = TimelineComposer(temp_dir=tmp_path / "temp")
    synth = VoiceOverSynthesizer(provider="synthetic")
    result = composer.compose(
        timeline=timeline,
        output_dir=out_dir,
        source_video_path=source_mp4,
        tts_synthesizer=synth,
        preset="ultrafast",
    )

    _assert_valid_vertical_mp4(Path(result.video_path), min_duration=6.0)
    assert Path(result.manifest_path).is_file()
    assert Path(result.script_path).is_file()
    assert result.ass_path and Path(result.ass_path).is_file()


def test_unavailable_footage_fails_instead_of_rendering_a_card(tmp_path, monkeypatch):
    timeline = AgentStoryHelper.build_skeleton(
        story_format="untold", source_url="https://www.youtube.com/watch?v=example"
    )
    composer = TimelineComposer(temp_dir=tmp_path)
    beat = timeline.beats[1]
    raw = tmp_path / "missing.mp4"

    def unavailable(*args):
        raise OSError("Source unavailable")

    monkeypatch.setattr(composer.stream_downloader, "download_section", unavailable)
    with pytest.raises(ValueError, match="Could not download original footage"):
        composer._render_video_clip_visual(
            beat, timeline, raw, beat.target_duration, None, tmp_path, 2, "ultrafast"
        )
    assert not raw.exists()


def test_pause_hook_holds_and_resumes_the_same_clip(tmp_path: Path, local_footage: Path) -> None:
    timeline = AgentStoryHelper.build_skeleton(story_format="pause_hook")
    hook = timeline.beats[0]
    timeline.beats = [hook]
    hook.video_clip.start_time = 1
    hook.video_clip.end_time = 3
    hook.video_clip.pause_at = 1
    hook.narration = "Apa yang terjadi?"
    result = TimelineComposer(temp_dir=tmp_path / "temp").compose(
        timeline, tmp_path / "render", source_video_path=local_footage,
        tts_synthesizer=VoiceOverSynthesizer(provider="synthetic"), preset="ultrafast",
    )
    path = Path(result.video_path)
    _assert_valid_vertical_mp4(path, min_duration=2)
    resume = hook.actual_duration - 1

    def frame_at(seconds):
        return subprocess.check_output([
            "ffmpeg", "-v", "error", "-ss", str(seconds), "-i", str(path),
            "-frames:v", "1", "-vf", "crop=540:300:270:800,scale=54:30",
            "-f", "rawvideo", "-pix_fmt", "gray", "-",
        ])

    first, held, resumed = (frame_at(t) for t in (1.13, resume - 0.15, resume + 0.45))
    assert all(len(frame) == 54 * 30 for frame in (first, held, resumed))
    assert sum(abs(a - b) for a, b in zip(first, held)) / len(first) < 2
    assert sum(abs(a - b) for a, b in zip(held, resumed)) / len(held) > 3
    assert ",0:00:01.00," in Path(result.ass_path).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "story_format,topic",
    [
        (StoryFormat.FOOTBALL_COMPARISON, "Duel Statistik Striker Persija vs PSM"),
        (StoryFormat.FOOTBALL_WHAT_IF, "Simulasi Klasemen Akhir Liga 1 Indonesia"),
        (StoryFormat.UNTOLD_STORY, "Kisah di balik pertandingan"),
    ],
)
def test_e2e_presets_with_local_footage(
    tmp_path: Path, story_format: StoryFormat, topic: str, local_footage: Path
) -> None:
    """Verify each preset renders its own analysis visual alongside source footage."""
    out_dir = tmp_path / f"out_{story_format.value}"
    composer = TimelineComposer(temp_dir=tmp_path / "temp")
    orchestrator = StoryOrchestrator(composer=composer)

    result = orchestrator.run_story(
        topic=topic,
        story_format=story_format,
        output_dir=out_dir,
        source_video_path=local_footage,
        club_focus="Persija Jakarta",
        llm_provider="rule_based",
        tts_provider="synthetic",
        target_duration=12.0,
        preset="ultrafast",
    )

    _assert_valid_vertical_mp4(Path(result.video_path), min_duration=6.0)
    assert result.format == story_format


def test_cli_focus_track_generate_and_render_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    local_footage: Path,
) -> None:
    """Verify `autoclip story generate --json` and `autoclip story render --json` via CLI main()."""
    gen_json_path = tmp_path / "cli_script.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "autoclip",
            "story",
            "generate",
            "--topic",
            "Analisis Pressing Persija Jakarta",
            "--format",
            "focus_track",
            "--club",
            "Persija Jakarta",
            "--llm-provider",
            "rule_based",
            "--out",
            str(gen_json_path),
            "--json",
        ],
    )
    main()
    captured_gen = capsys.readouterr().out
    timeline = StoryTimeline.model_validate_json(captured_gen)
    assert timeline.format == StoryFormat.FOCUS_TRACK
    assert len(timeline.beats) == 1
    assert gen_json_path.is_file()

    timeline.beats[0].video_clip.end_time = 1.2
    timeline.beats[0].video_clip.player_focus = PlayerFocusSpec(
        name="Pemain Uji", start=0.2, end=0.7, x=0.30, y=0.50, end_x=0.70, end_y=0.50,
    )
    gen_json_path.write_text(timeline.model_dump_json(), encoding="utf-8")

    run_out_dir = tmp_path / "cli_run_out"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "autoclip",
            "story",
            "render",
            str(gen_json_path),
            "--tts",
            "synthetic",
            "--source-video",
            str(local_footage),
            "--preset",
            "ultrafast",
            "--out",
            str(run_out_dir),
            "--json",
        ],
    )
    main()
    captured_run = capsys.readouterr().out
    render_result = StoryRenderResult.model_validate_json(captured_run)
    _assert_valid_vertical_mp4(Path(render_result.video_path), min_duration=1.15)
    assert render_result.format == StoryFormat.FOCUS_TRACK
    rendered = StoryTimeline.model_validate_json(Path(render_result.script_path).read_text(encoding="utf-8"))
    assert [beat.end_time for beat in rendered.beats] == [1.2]
    assert render_result.ass_path is None
    assert rendered.beats[0].video_clip.player_focus.name == "Pemain Uji"

    def ring_pixels(time: float, center_x: int) -> int:
        result = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", str(time), "-i", render_result.video_path,
             "-frames:v", "1", "-threads", "1", "-c:v", "png", "-f", "image2pipe", "pipe:1"],
            capture_output=True, check=True,
        )
        with Image.open(BytesIO(result.stdout)) as frame:
            pixels = frame.convert("RGB").crop((center_x - 38, 922, center_x + 38, 998)).tobytes()
            return sum(
                r > 198 and 170 < g < 244 and 36 < b < 164
                for r, g, b in zip(pixels[::3], pixels[1::3], pixels[2::3])
            )

    assert ring_pixels(0.3, 410) > 100
    assert ring_pixels(0.6, 670) > 100
    assert ring_pixels(0.8, 756) < 30
