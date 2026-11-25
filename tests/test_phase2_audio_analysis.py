"""Tests for Phase 2 local audio excitement analysis and pro-rata weight redistribution."""

import pytest
import subprocess
from pathlib import Path

from autoclip.core.models import (
    AudioAnalysisResult,
    HeatmapPoint,
    SubtitleSegment,
    VideoMetadata,
)
from autoclip.engine.audio_analyzer import AudioExcitementAnalyzer
from autoclip.engine.scoring import ScoringEngine


# Sample FFmpeg stdout/stderr fixture
FFMPEG_OUTPUT_FIXTURE = """
[Parsed_ametadata_4 @ 0000028d4dbba7c0] frame:0    pts:0       pts_time:0
[Parsed_ametadata_4 @ 0000028d4dbba7c0] lavfi.astats.Overall.RMS_level=-50.0
[Parsed_ametadata_4 @ 0000028d4dbba7c0] frame:1    pts:8000    pts_time:0.5
[Parsed_ametadata_4 @ 0000028d4dbba7c0] lavfi.astats.Overall.RMS_level=-48.0
[Parsed_silencedetect_5 @ 0000028d4dbba7c0] silence_start: 0.8
[Parsed_ametadata_4 @ 0000028d4dbba7c0] frame:2    pts:16000   pts_time:1.0
[Parsed_ametadata_4 @ 0000028d4dbba7c0] lavfi.astats.Overall.RMS_level=-80.0
[Parsed_silencedetect_5 @ 0000028d4dbba7c0] silence_end: 1.8 | silence_duration: 1.0
[Parsed_ametadata_4 @ 0000028d4dbba7c0] frame:3    pts:24000   pts_time:1.5
[Parsed_ametadata_4 @ 0000028d4dbba7c0] lavfi.astats.Overall.RMS_level=-75.0
[Parsed_ametadata_4 @ 0000028d4dbba7c0] frame:4    pts:32000   pts_time:2.0
[Parsed_ametadata_4 @ 0000028d4dbba7c0] lavfi.astats.Overall.RMS_level=-10.0
[Parsed_ametadata_4 @ 0000028d4dbba7c0] frame:5    pts:40000   pts_time:2.5
[Parsed_ametadata_4 @ 0000028d4dbba7c0] lavfi.astats.Overall.RMS_level=-12.0
"""


def test_ffmpeg_output_parsing():
    """Parses pts_time, RMS_level, and silence intervals from FFmpeg output."""
    analyzer = AudioExcitementAnalyzer()
    res = analyzer.parse_ffmpeg_output(FFMPEG_OUTPUT_FIXTURE)

    assert res.is_available
    assert len(res.samples) == 6
    assert len(res.silence_intervals) == 1

    # Check timestamps
    assert res.samples[0].timestamp == 0.0
    assert res.samples[4].timestamp == 2.0
    assert res.samples[4].rms_db == -10.0

    # Check silence interval
    silence = res.silence_intervals[0]
    assert silence.start_time == 0.8
    assert silence.end_time == 1.8
    assert silence.duration == 1.0


def test_rms_delta_fires_on_synthetic_step_edge():
    """Loudness onset (transition from quiet to explosion) triggers high rms_delta."""
    analyzer = AudioExcitementAnalyzer()
    res = analyzer.parse_ffmpeg_output(FFMPEG_OUTPUT_FIXTURE)

    # Frame 3 is quiet (-75 dB), Frame 4 is explosion (-10 dB)
    sample_quiet = res.samples[3]
    sample_explosion = res.samples[4]

    assert sample_quiet.rms_norm < 0.2
    assert sample_explosion.rms_norm > 0.8
    # Positive first difference (onset) must be very strong at frame 4
    assert sample_explosion.rms_delta > 0.7


def test_audio_window_scoring():
    """Window containing high energy and delta scores higher than quiet window."""
    analyzer = AudioExcitementAnalyzer()
    res = analyzer.parse_ffmpeg_output(FFMPEG_OUTPUT_FIXTURE)

    # Window covering explosion @ 2.0s
    score_loud = analyzer.score_window(1.8, 3.0, res)
    # Window covering quiet beginning
    score_quiet = analyzer.score_window(0.0, 1.5, res)

    assert score_loud > score_quiet
    assert score_loud >= 0.70
    assert score_quiet <= 0.35


def test_find_audio_peaks():
    """Identifies excitation peak timestamps in audio analysis."""
    analyzer = AudioExcitementAnalyzer()
    res = analyzer.parse_ffmpeg_output(FFMPEG_OUTPUT_FIXTURE)

    peaks = analyzer.find_audio_peaks(res, min_distance_seconds=1.0, min_prominence=0.20, threshold=0.30)
    assert len(peaks) >= 1
    # The peak should sit at or around 2.0s
    assert abs(peaks[0] - 2.0) <= 0.5


def test_weight_redistribution_when_audio_present_vs_absent():
    """Redistributes audio's 0.35 weight pro-rata when audio is unavailable."""
    engine = ScoringEngine()

    # 1. When audio is available
    w_present = engine._get_effective_weights(has_audio=True)
    assert w_present["audio"] == pytest.approx(0.35, abs=0.01)
    assert sum(w_present.values()) == pytest.approx(1.0, abs=0.001)

    # 2. When audio is unavailable
    w_absent = engine._get_effective_weights(has_audio=False)
    assert w_absent["audio"] == 0.0
    # Heatmap weight scaled up from 0.25 to ~0.385
    assert w_absent["heat"] > 0.25
    assert sum(w_absent.values()) == pytest.approx(1.0, abs=0.001)


def test_flat_heatmap_routes_to_audio_peaks():
    """When heatmap is flat, audio excitation peaks drive highlight selection."""
    analyzer = AudioExcitementAnalyzer()
    audio_res = analyzer.parse_ffmpeg_output(FFMPEG_OUTPUT_FIXTURE)

    engine = ScoringEngine()
    meta = VideoMetadata(
        id="test_audio_lead",
        url="https://youtube.com/watch?v=mock",
        title="Gaming Video with Flat Heatmap",
        channel="Gamer",
        duration=100.0,
        heatmap=[
            HeatmapPoint(start_time=float(i * 10), end_time=float((i + 1) * 10), value=0.50)
            for i in range(10)
        ],
        subtitles=[
            SubtitleSegment(start_time=1.0, end_time=4.0, text="Kena bantai langsung bro!")
        ],
        audio_analysis=audio_res,
        has_heatmap=True,
        has_subtitles=True,
        has_audio_analysis=True,
    )

    candidates = engine.detect_highlights(meta, target_count=1, min_duration=15.0, max_duration=25.0)

    assert engine.last_heatmap_verdict is not None
    assert engine.last_heatmap_verdict.is_flat
    assert len(candidates) >= 1

    top = candidates[0]
    # Highlight should be located around the audio explosion (t = 2.0s)
    assert top.start_time <= 2.5
    assert top.end_time >= 2.0
    assert top.breakdown.audio_score > 0.60


def test_end_to_end_ffmpeg_synthetic_audio(tmp_path: Path):
    """Executes FFmpeg on synthetic audio and verifies analyzer end-to-end."""
    test_audio = tmp_path / "synthetic_test.wav"
    # Generate 3 seconds audio: 1s silence, 1s 1000Hz tone, 1s silence
    cmd = [
        "ffmpeg", "-y", "-f", "lavfi",
        "-i", "aevalsrc=sin(2*PI*1000*t)*(gte(t\\,1)*lte(t\\,2)):d=3",
        str(test_audio),
    ]
    sub_res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if sub_res.returncode != 0:
        pytest.skip("FFmpeg not available in testing environment")

    analyzer = AudioExcitementAnalyzer()
    result = analyzer.analyze_file(test_audio)

    assert result.is_available
    assert len(result.samples) >= 5
    # The middle tone (t ~ 1.5s) must be significantly louder than the boundary silence
    samples_by_time = {round(s.timestamp, 1): s for s in result.samples}
    if 1.5 in samples_by_time and 0.5 in samples_by_time:
        assert samples_by_time[1.5].rms_norm > samples_by_time[0.5].rms_norm
