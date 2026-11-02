"""Tests for modular extractors, centralized config, and engine components."""

from pathlib import Path
from autoclip.core.config import Settings, get_settings
from autoclip.extractors.heatmap_extractor import HeatmapExtractor
from autoclip.extractors.comment_extractor import CommentExtractor
from autoclip.extractors.subtitle_extractor import SubtitleExtractor
from autoclip.engine.hook_detector import HookDetector
from autoclip.engine.speech_dynamics import SpeechDynamicsAnalyzer
from autoclip.engine.deduplicator import suppress_overlapping_candidates
from autoclip.extractors.description_extractor import DescriptionTimestampExtractor
from autoclip.core.models import HighlightCandidate, ScoreBreakdown, SubtitleSegment


def test_centralized_settings():
    settings = get_settings()
    assert settings.app_name == "AutoClip Studio Enterprise"
    assert settings.default_sub_lang == "id"
    assert settings.fallback_sub_lang == "en"
    assert "android" in settings.youtube_player_clients
    assert settings.output_dir.exists()
    assert settings.temp_dir.exists()


def test_heatmap_extractor():
    raw_info = {
        "heatmap": [
            {"start_time": 0.0, "end_time": 10.0, "value": 0.1},
            {"start_time": 10.0, "end_time": 20.0, "value": "invalid"}, # Should be skipped
            {"start_time": 20.0, "end_time": 30.0, "value": 0.85},
        ]
    }
    points = HeatmapExtractor.extract(raw_info)
    assert len(points) == 2
    assert points[0].start_time == 0.0
    assert points[0].value == 0.1
    assert points[1].value == 0.85


def test_comment_extractor():
    raw_info = {
        "comments": [
            {"author": "Budi", "text": "Menit 01:25 bikin ngakak wkwk", "like_count": 42},
            {"author": "Andi", "text": "Keren banget videonya!", "like_count": 10}, # No timestamp
            {"author": "Citra", "text": "Cek 1:15:30 bagian terbaik", "like_count": 5},
        ]
    }
    signals = CommentExtractor.extract(raw_info)
    assert len(signals) == 2
    assert signals[0].author == "Budi"
    assert signals[0].timestamp_seconds == 85.0
    assert signals[0].like_count == 42
    assert signals[1].timestamp_seconds == (3600 + 15 * 60 + 30)


def test_subtitle_extractor_strict_policy():
    extractor = SubtitleExtractor()

    # Video with Spanish and Russian only (no Indonesian, no English)
    foreign_info = {
        "subtitles": {"es": [{"ext": "json3", "url": "https://example.com/es.json"}]},
        "automatic_captions": {"ru-orig": [{"ext": "vtt", "url": "https://example.com/ru.vtt"}]},
    }
    subs, lang = extractor.extract(foreign_info, preferred_lang="id")
    assert subs == []
    assert lang is None


def test_hook_detector():
    detector = HookDetector()
    # High engagement text with hook words, question, and exclamation
    high_score = detector.score_transcript("Rahasia viral ini ternyata gila banget! Kenapa bisa?")
    # Neutral text without buzzwords
    low_score = detector.score_transcript("Berikut ini adalah angka tiga dan empat.")

    assert high_score > low_score
    assert high_score > 0.50
    assert low_score <= 0.25


def test_deduplicator():
    c1 = HighlightCandidate(
        id="c1", start_time=10.0, end_time=40.0, duration=30.0, composite_score=0.9,
        breakdown=ScoreBreakdown(), label="Top 1"
    )
    c2_overlapping = HighlightCandidate(
        id="c2", start_time=15.0, end_time=45.0, duration=30.0, composite_score=0.8,
        breakdown=ScoreBreakdown(), label="Overlap with c1"
    )
    c3_distinct = HighlightCandidate(
        id="c3", start_time=80.0, end_time=110.0, duration=30.0, composite_score=0.7,
        breakdown=ScoreBreakdown(), label="Distinct"
    )

    filtered = suppress_overlapping_candidates([c1, c2_overlapping, c3_distinct], target_count=3, max_overlap_seconds=5.0)
    assert len(filtered) == 2
    assert filtered[0].id == "c1"
    assert filtered[1].id == "c3"


def test_description_timestamp_extractor():
    desc = """
    Halo semua, tonton video ini sampai habis!
    00:00 - Pembukaan
    01:30 Rahasia Masa Depan AI
    [05:45] Tutorial Praktis
    (1:12:00) - Penutup dan Q&A
    """
    chapters = DescriptionTimestampExtractor.extract(desc, video_duration=4500.0)
    assert len(chapters) == 4
    assert chapters[0].start_time == 0.0
    assert chapters[0].title == "Pembukaan"
    assert chapters[1].start_time == 90.0
    assert chapters[1].title == "Rahasia Masa Depan AI"
    assert chapters[2].start_time == 345.0
    assert chapters[3].start_time == 4320.0
    assert chapters[3].end_time == 4500.0


def test_speech_dynamics_analyzer():
    # 30 seconds segment with 80 words -> WPM = 80 / 0.5 = 160 WPM (high energy)
    words_80 = "ini adalah pengujian kecepatan kata per menit dalam video shorts ".split() * 8
    subs_energetic = [
        SubtitleSegment(start_time=10.0, end_time=40.0, text=" ".join(words_80[:80]))
    ]
    wpm_energetic = SpeechDynamicsAnalyzer.calculate_wpm(10.0, 40.0, subs_energetic)
    score_energetic = SpeechDynamicsAnalyzer.score_speech_dynamics(10.0, 40.0, subs_energetic)

    assert 150.0 <= wpm_energetic <= 170.0
    assert score_energetic >= 0.85

    # 30 seconds segment with only 20 words -> WPM = 40 (sluggish)
    subs_sluggish = [
        SubtitleSegment(start_time=10.0, end_time=40.0, text="hanya sedikit kata di sini santai sekali.")
    ]
    score_sluggish = SpeechDynamicsAnalyzer.score_speech_dynamics(10.0, 40.0, subs_sluggish)
    assert score_sluggish < score_energetic
    assert score_sluggish <= 0.40

