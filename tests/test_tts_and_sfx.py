"""Unit tests for Next-Gen Voice-Over TTS, Procedural SFX, and Story ASS Subtitles."""

import logging
from pathlib import Path
from unittest.mock import patch

import pytest

from autoclip.composer import StorySubtitleGenerator
from autoclip.story.models import (
    BeatRole,
    SceneBeat,
    SfxCue,
    StoryFormat,
    StoryTimeline,
    VideoClipSpec,
    VisualKind,
)
from autoclip.tts import ProceduralSfxGenerator, VoiceOverSynthesizer


def _sample_timeline() -> StoryTimeline:
    """Builds a 4-beat StoryTimeline covering VO, silent clip, video clip+VO, and engagement."""
    return StoryTimeline(
        story_id="story_test_01",
        title="Kesalahan Garis Pertahanan Tinggi",
        format=StoryFormat.FOOTBALL_BREAKDOWN,
        club_focus="Timnas Indonesia",
        language="id",
        hook_line="KENAPA GARIS PERTAHANAN INI BISA JEBOL?!",
        engagement_question="Menurut kalian siapa yang paling bertanggung jawab?",
        social_caption="Bedah taktik gol menit akhir!",
        hashtags=["#sepakbola", "#taktik"],
        beats=[
            SceneBeat(
                beat_id="beat_1",
                role=BeatRole.HOOK,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration="Lihat posisi bek tengah saat umpan terobosan dilepaskan ke ruang kosong.",
                on_screen_text="GARIS PERTAHANAN BOCOR",
                target_duration=4.0,
                sfx=SfxCue.IMPACT,
            ),
            SceneBeat(
                beat_id="beat_2",
                role=BeatRole.CONTEXT,
                visual_kind=VisualKind.VIDEO_CLIP,
                narration="",
                on_screen_text="DETIK-DETIK GOL",
                target_duration=5.0,
                sfx=SfxCue.WHOOSH,
                video_clip=VideoClipSpec(start_time=10.0, end_time=13.5, keep_original_audio=True),
            ),
            SceneBeat(
                beat_id="beat_3",
                role=BeatRole.ANALYSIS,
                visual_kind=VisualKind.TACTICAL_2D,
                narration=(
                    "Dua bek sayap terlambat turun menutup half space kiri sehingga penyerang lawan "
                    "bebas menerima bola tanpa kawalan ketat di kotak penalti."
                ),
                on_screen_text="HALF SPACE TERBUKA",
                target_duration=6.0,
                sfx=SfxCue.POP,
            ),
            SceneBeat(
                beat_id="beat_4",
                role=BeatRole.ENGAGEMENT,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration="Apakah pelatih harus mengubah skema tiga bek di laga berikutnya?",
                on_screen_text="TULIS PENDAPATMU!",
                target_duration=4.0,
                sfx=SfxCue.WHISTLE,
            ),
        ],
    )


def test_synthetic_tts_synthesize_and_probe(tmp_path: Path) -> None:
    synth = VoiceOverSynthesizer(provider="synthetic")
    short_wav = tmp_path / "short.wav"
    out_path, dur_short = synth.synthesize_text("Gol cepat!", short_wav)

    assert out_path == short_wav
    assert short_wav.is_file()
    assert short_wav.stat().st_size > 1000
    assert dur_short >= 1.8
    assert VoiceOverSynthesizer.probe_audio_duration(short_wav) == pytest.approx(dur_short, abs=0.05)

    # Longer Indonesian sentence (~15 words -> ~6.12s at 2.45 wps)
    long_text = " ".join(["kata"] * 15)
    long_wav = tmp_path / "long.wav"
    _, dur_long = synth.synthesize_text(long_text, long_wav)
    expected = round(15 / 2.45, 2)
    assert dur_long == pytest.approx(expected, abs=0.1)


def test_populate_timeline_audio_computes_exact_timings(tmp_path: Path) -> None:
    synth = VoiceOverSynthesizer(provider="synthetic")
    timeline = _sample_timeline()

    updated = synth.populate_timeline_audio(timeline, work_dir=tmp_path, breath_padding=0.25)

    assert updated.beats[0].audio_path is not None
    assert Path(updated.beats[0].audio_path).is_file()
    assert updated.beats[1].audio_path is None
    assert updated.beats[1].actual_duration == pytest.approx(3.5, abs=0.01)

    cursor = 0.0
    for beat in updated.beats:
        assert beat.actual_duration is not None and beat.actual_duration > 0
        assert beat.start_time == pytest.approx(cursor, abs=0.01)
        cursor = round(cursor + beat.actual_duration, 2)
        assert beat.end_time == pytest.approx(cursor, abs=0.01)

    assert updated.total_duration == pytest.approx(cursor, abs=0.01)
    assert updated.total_duration > 10.0


def test_auto_mode_falls_back_to_synthetic_on_edge_failure(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    synth = VoiceOverSynthesizer(provider="auto", allow_fallback=True)
    out_wav = tmp_path / "fallback.wav"

    with patch.object(
        VoiceOverSynthesizer,
        "_synthesize_edge",
        side_effect=RuntimeError("Network unreachable"),
    ):
        with caplog.at_level(logging.WARNING):
            path, duration = synth.synthesize_text("Serangan balik cepat dari sisi kanan.", out_wav)

    assert path.is_file()
    assert duration >= 1.8
    assert "falling back to offline 'synthetic'" in caplog.text.lower()

    strict_synth = VoiceOverSynthesizer(provider="auto", allow_fallback=False)
    with patch.object(
        VoiceOverSynthesizer,
        "_synthesize_edge",
        side_effect=RuntimeError("Network unreachable"),
    ):
        with pytest.raises(RuntimeError, match="Network unreachable"):
            strict_synth.synthesize_text("Tes gagal", tmp_path / "fail.wav")


@pytest.mark.parametrize(
    "cue",
    [SfxCue.WHOOSH, SfxCue.WHISTLE, SfxCue.IMPACT, SfxCue.POP],
)
def test_procedural_sfx_generator_creates_playable_wav(tmp_path: Path, cue: SfxCue) -> None:
    out_wav = tmp_path / f"{cue.value}.wav"
    result = ProceduralSfxGenerator.generate_sfx(cue, out_wav)

    assert result == out_wav
    assert out_wav.is_file()
    assert out_wav.stat().st_size > 1000
    duration = VoiceOverSynthesizer.probe_audio_duration(out_wav)
    assert 0.15 <= duration <= 0.75


def test_procedural_sfx_generator_none_returns_none(tmp_path: Path) -> None:
    assert ProceduralSfxGenerator.generate_sfx(SfxCue.NONE, tmp_path / "none.wav") is None


def test_story_subtitle_generator_chunks_and_escapes(tmp_path: Path) -> None:
    synth = VoiceOverSynthesizer(provider="synthetic")
    timeline = _sample_timeline()
    timeline.beats[0].narration = "Umpan {berbahaya} menuju\\kotak penalti lawan sekarang juga!"
    synth.populate_timeline_audio(timeline, work_dir=tmp_path / "vo")

    ass_path = tmp_path / "story.ass"
    out = StorySubtitleGenerator.generate_story_ass(timeline, ass_path, include_hook_badge=True)

    assert out == ass_path
    content = ass_path.read_text(encoding="utf-8")

    assert "PlayResX: 1080" in content
    assert "PlayResY: 1920" in content
    assert "Style: StoryVO," in content
    assert "Style: HookBadge," in content

    dialogue_lines = [line for line in content.splitlines() if line.startswith("Dialogue:")]
    story_vo_lines = [line for line in dialogue_lines if ",StoryVO," in line]
    hook_lines = [line for line in dialogue_lines if ",HookBadge," in line]

    assert len(hook_lines) == 1
    assert hook_lines[0].startswith("Dialogue: 2,")
    assert len(story_vo_lines) >= 4

    for line in story_vo_lines:
        assert line.startswith("Dialogue: 1,")
        text_part = line.split(",,", 1)[1]
        assert "{" not in text_part
        assert "}" not in text_part
        assert "\\" not in text_part
        word_count = len(text_part.split())
        assert 3 <= word_count <= 5

    # Ensure escaped characters preserved readable text
    joined_vo = " ".join(line.split(",,", 1)[1] for line in story_vo_lines)
    assert "(berbahaya)" in joined_vo
    assert "menuju/kotak" in joined_vo
