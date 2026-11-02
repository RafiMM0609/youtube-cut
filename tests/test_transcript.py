"""Tests for transcript parsing and sentence snapping."""

from autoclip.core.models import SubtitleSegment
from autoclip.extractors.transcript_parser import TranscriptParser
from autoclip.engine.sentence_snapper import SentenceSnapper


def test_parse_vtt():
    vtt = """WEBVTT

00:00:01.000 --> 00:00:04.500
Halo teman-teman semua!

00:00:05.000 --> 00:00:08.200
Hari ini kita akan bahas rahasia terbesar.
"""
    segments = TranscriptParser.parse_vtt(vtt)
    assert len(segments) == 2
    assert segments[0].start_time == 1.0
    assert segments[0].end_time == 4.5
    assert segments[0].text == "Halo teman-teman semua!"
    assert segments[1].start_time == 5.0
    assert "rahasia" in segments[1].text


def test_sentence_snapper_aligns_to_sentence():
    subtitles = [
        SubtitleSegment(start_time=10.0, end_time=14.0, text="Pembahasan pertama dimulai di sini."),
        SubtitleSegment(start_time=15.0, end_time=20.0, text="Kemudian ada momen yang sangat mengejutkan!"),
        SubtitleSegment(start_time=21.0, end_time=38.0, text="Dan ini adalah bagian paling menarik dari video ini."),
        SubtitleSegment(start_time=39.0, end_time=48.0, text="Sekian untuk topik ini ya."),
    ]

    # Raw cut requested around 12.0s to 35.0s
    snapped_start, snapped_end, snippet = SentenceSnapper.snap(
        raw_start=12.0,
        raw_end=35.0,
        subtitles=subtitles,
        min_duration=20.0,
        max_duration=40.0,
        video_duration=100.0,
    )

    # Should snap start to 10.0s (first sentence start)
    assert snapped_start == 10.0
    # Should end at a sentence ending (either 38.0s or valid boundary >= min_duration)
    assert snapped_end >= 30.0
    assert (snapped_end - snapped_start) >= 20.0
    assert (snapped_end - snapped_start) <= 40.0
    assert "momen" in snippet


def test_strict_id_en_subtitle_filtering():
    from autoclip.extractors.subtitle_extractor import SubtitleExtractor

    ext = SubtitleExtractor()

    # Video with only Japanese / Spanish subtitles
    mock_foreign = {
        "subtitles": {"ja": [{"ext": "json3", "url": "http://example.com"}]},
        "automatic_captions": {"es-orig": [{"ext": "json3", "url": "http://example.com"}]},
    }
    subs, lang = ext.extract(mock_foreign, preferred_lang="id")
    # Must reject and set to no subtitle
    assert subs == []
    assert lang is None
