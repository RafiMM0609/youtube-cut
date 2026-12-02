"""Unit tests for local faster-whisper transcription helper."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from autoclip.extractors.whisper_transcriber import transcribe_media


def test_transcribe_media_slice_and_outputs(tmp_path: Path) -> None:
    fake_media = tmp_path / "podcast.mp4"
    fake_media.write_bytes(b"fake")

    fake_segments = [
        SimpleNamespace(
            start=0.4,
            end=3.2,
            text=" Bercak putih di baju itu sebenarnya garam. ",
            words=[
                SimpleNamespace(word=" Bercak", start=0.4, end=0.9),
                SimpleNamespace(word=" garam.", start=2.6, end=3.2),
            ],
        ),
        SimpleNamespace(
            start=3.5,
            end=6.1,
            text=" Karena keringat mengandung natrium.",
            words=[],
        ),
    ]
    fake_info = SimpleNamespace(language="id", language_probability=0.982)

    class DummyModel:
        def transcribe(self, wav_path: str, **kwargs):
            assert kwargs["vad_filter"] is True
            assert kwargs["word_timestamps"] is True
            return fake_segments, fake_info

    out_json = tmp_path / "transcript.json"
    out_srt = tmp_path / "transcript.srt"

    with (
        patch("autoclip.extractors.whisper_transcriber._extract_audio_slice") as mock_slice,
        patch("autoclip.extractors.whisper_transcriber._load_pcm16_wav_float32", return_value=b"fake"),
        patch("autoclip.extractors.whisper_transcriber._load_whisper_model", return_value=DummyModel()),
    ):
        mock_slice.side_effect = lambda src, wav, start=None, end=None: wav
        res = transcribe_media(
            fake_media,
            start=926.5,
            end=974.5,
            model_size="small",
            language="id",
            out_json=out_json,
            out_srt=out_srt,
        )

    assert res["language"] == "id"
    assert res["segment_count"] == 2
    assert res["segments"][0]["start"] == 0.4
    assert res["segments"][0]["abs_start"] == 926.9
    assert res["segments"][0]["words"][0]["word"] == "Bercak"
    assert len(res["podcast_subtitles"]) == 2
    assert out_json.is_file()
    assert out_srt.is_file()
    assert "00:00:00,400 --> 00:00:03,200" in out_srt.read_text(encoding="utf-8")
