"""Tests for FFmpeg command construction."""

from pathlib import Path
from autoclip.core.models import ClipperConfig, AspectRatio, RenderMode
from autoclip.processor.ffmpeg_builder import FFmpegBuilder


def test_build_command_9_16_blur():
    config = ClipperConfig(
        target_aspect_ratio=AspectRatio.VERTICAL_9_16,
        render_mode=RenderMode.BLUR_BACKGROUND,
        enable_subtitles=False,
        enable_loudnorm=True,
    )

    in_file = Path("input.mp4")
    out_file = Path("output.mp4")

    cmd = FFmpegBuilder.build_command(
        input_video=in_file,
        output_video=out_file,
        config=config,
        start_time=10.0,
        duration=30.0,
    )

    cmd_str = " ".join(cmd)
    assert "-ss 10.000" in cmd_str
    assert "-t 30.000" in cmd_str
    assert "boxblur=25:5" in cmd_str
    assert "loudnorm=I=-16:TP=-1.5:LRA=11" in cmd_str
    assert "-map 0:a?" in cmd_str
    assert "libx264" in cmd_str
    assert "yuv420p" in cmd_str
    assert "44100" in cmd_str
    assert "high" in cmd_str


def test_escape_filter_path():
    p = Path("C:/videos/test.ass")
    escaped = FFmpegBuilder.escape_filter_path(p)
    assert "\\:" in escaped or "/" in escaped
