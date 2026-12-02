"""Unit tests for autoclip.director (ContextPackager, HybridLLMClient, StoryDirector)."""

import json
from unittest.mock import MagicMock, patch

import pytest

from autoclip.core.config import Settings
from autoclip.core.models import (
    Chapter,
    CommentSignal,
    HighlightCandidate,
    ScoreBreakdown,
    VideoMetadata,
)
from autoclip.director import ContextPackager, HybridLLMClient, StoryDirector
from autoclip.story.models import (
    BeatRole,
    StoryFormat,
    VisualKind,
)


def _make_metadata(num_comments: int = 15, num_chapters: int = 10) -> VideoMetadata:
    comments = [
        CommentSignal(
            author=f"user_{i}",
            text=f"Komentar ke-{i} " + ("x" * 200),
            timestamp_seconds=float(i * 10),
            like_count=i * 5,
        )
        for i in range(num_comments)
    ]
    chapters = [
        Chapter(title=f"Babak {i}", start_time=float(i * 60), end_time=float((i + 1) * 60))
        for i in range(num_chapters)
    ]
    return VideoMetadata(
        id="vid123",
        url="https://www.youtube.com/watch?v=vid123",
        title="Persija Jakarta vs PSM Makassar - Highlights",
        channel="Liga 1 Official",
        duration=600.0,
        chapters=chapters,
        comments_with_timestamps=comments,
    )


def _make_candidates(count: int = 6) -> list[HighlightCandidate]:
    return [
        HighlightCandidate(
            id=f"cand_{i}",
            start_time=float(i * 30),
            end_time=float(i * 30 + 18),
            duration=18.0,
            composite_score=0.4 + (i * 0.08),
            breakdown=ScoreBreakdown(heatmap_score=0.5, audio_score=0.6),
            label=f"Momen {i}",
            transcript_snippet=f"Umpan terobosan ke kotak penalti ke-{i}",
        )
        for i in range(count)
    ]


class TestContextPackager:
    def test_estimate_tokens_deterministic(self):
        assert ContextPackager.estimate_tokens("") == 1
        assert ContextPackager.estimate_tokens("a" * 38) == 10

    def test_build_fact_pack_ranks_and_budgets(self):
        metadata = _make_metadata(num_comments=16, num_chapters=10)
        candidates = _make_candidates(count=6)
        long_notes = "Catatan taktik penting Persija Jakarta. " * 200

        pack = ContextPackager.build_fact_pack(
            topic="Gol telat Persija ke gawang PSM",
            story_format=StoryFormat.FOOTBALL_BREAKDOWN,
            metadata=metadata,
            candidates=candidates,
            club_focus="Persija Jakarta",
            extra_notes=long_notes,
            max_tokens=700,
        )

        # Top 4 candidates sorted by composite_score desc
        assert len(pack.candidate_clips) == 4
        scores = [c["score"] for c in pack.candidate_clips]
        assert scores == sorted(scores, reverse=True)
        assert set(pack.candidate_clips[0].keys()) == {
            "start_time",
            "end_time",
            "duration",
            "score",
            "snippet",
        }

        # Top 12 comments sorted by like_count desc, each <= 160 chars
        assert len(pack.top_comments) <= 12
        assert all(len(c) <= 160 for c in pack.top_comments)
        if pack.top_comments:
            assert pack.top_comments[0].startswith("Komentar ke-15")

        # Up to 8 chapters
        assert len(pack.chapters) <= 8

        # Token budget enforced
        assert pack.estimated_input_tokens <= 700
        assert pack.estimated_input_tokens == ContextPackager.estimate_tokens(pack.model_dump_json())


class TestHybridLLMClient:
    def test_provider_auto_resolution(self):
        s_gemini = Settings(gemini_api_key="gem-key", openai_api_key="oa-key")
        assert HybridLLMClient(provider="auto", settings=s_gemini).provider == "gemini"

        s_openai = Settings(gemini_api_key="", openai_api_key="oa-key")
        assert HybridLLMClient(provider="auto", settings=s_openai).provider == "openai"

        s_rule = Settings(gemini_api_key="", openai_api_key="")
        assert HybridLLMClient(provider="auto", settings=s_rule).provider == "rule_based"

    def test_estimate_cost_usd(self):
        assert HybridLLMClient.estimate_cost_usd("rule_based", "rule_based", 1000, 500) == 0.0
        cost_flash = HybridLLMClient.estimate_cost_usd("gemini", "gemini-2.5-flash", 1_000_000, 1_000_000)
        assert cost_flash == pytest.approx(0.75, rel=1e-4)
        cost_pro = HybridLLMClient.estimate_cost_usd("gemini", "gemini-2.5-pro", 1_000_000, 1_000_000)
        assert cost_pro == pytest.approx(11.25, rel=1e-4)
        cost_gpt4o = HybridLLMClient.estimate_cost_usd("openai", "gpt-4o", 1_000_000, 1_000_000)
        assert cost_gpt4o == pytest.approx(12.50, rel=1e-4)

    @patch("autoclip.director.llm_client.requests.post")
    def test_gemini_rest_call_uses_header_key_and_parses_usage(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "candidates": [
                {"content": {"parts": [{"text": '{"ok": true, "angle": "half-space"}'}]}}
            ],
            "usageMetadata": {
                "promptTokenCount": 400,
                "candidatesTokenCount": 120,
                "cachedContentTokenCount": 100,
                "totalTokenCount": 520,
            },
        }
        mock_post.return_value = mock_resp

        settings = Settings(gemini_api_key="secret-gem-key")
        client = HybridLLMClient(provider="gemini", settings=settings)
        parsed, call = client.complete_json("sys", "usr", stage="writer")

        assert parsed == {"ok": True, "angle": "half-space"}
        assert call.provider == "gemini"
        assert call.prompt_tokens == 400
        assert call.completion_tokens == 120
        assert call.cached_tokens == 100
        assert call.total_tokens == 520
        assert call.estimated_cost_usd > 0.0

        called_url = mock_post.call_args.args[0]
        called_headers = mock_post.call_args.kwargs["headers"]
        assert "secret-gem-key" not in called_url
        assert called_headers["x-goog-api-key"] == "secret-gem-key"

    @patch("autoclip.director.llm_client.requests.post")
    def test_openai_rest_call_parses_usage(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "choices": [{"message": {"content": '{"ok": true}'}}],
            "usage": {
                "prompt_tokens": 300,
                "completion_tokens": 150,
                "total_tokens": 450,
                "prompt_tokens_details": {"cached_tokens": 50},
            },
        }
        mock_post.return_value = mock_resp

        settings = Settings(openai_api_key="secret-oa-key", llm_base_url="https://api.openai.com/v1")
        client = HybridLLMClient(provider="openai", settings=settings)
        parsed, call = client.complete_json("sys", "usr", stage="filter")

        assert parsed == {"ok": True}
        assert call.provider == "openai"
        assert call.prompt_tokens == 300
        assert call.completion_tokens == 150
        assert call.cached_tokens == 50
        assert call.total_tokens == 450
        assert mock_post.call_args.kwargs["headers"]["Authorization"] == "Bearer secret-oa-key"


class TestStoryDirector:
    @pytest.mark.parametrize("story_format", list(StoryFormat))
    def test_rule_based_all_formats(self, story_format: StoryFormat):
        pack = ContextPackager.build_fact_pack(
            topic="Analisis performa Liga 1 pekan ke-28",
            story_format=story_format,
            club_focus="Persija Jakarta",
        )
        director = StoryDirector(provider="rule_based")
        timeline = director.generate_timeline(pack)

        assert timeline.format == story_format
        if story_format == StoryFormat.FOCUS_TRACK:
            assert len(timeline.beats) == 1
            assert all(beat.visual_kind == VisualKind.VIDEO_CLIP and not beat.narration for beat in timeline.beats)
            assert timeline.beats[0].video_clip.original_audio_volume == 1.0
            timeline.validate_source_footage(has_local_source_video=True)
            assert timeline.token_usage.total_tokens == 0
            return
        if story_format == StoryFormat.TUNNEL_VISION:
            assert len(timeline.beats) == 2
            assert timeline.beats[0].visual_kind == VisualKind.VIDEO_CLIP
            assert timeline.beats[0].video_clip is not None
            assert timeline.beats[0].video_clip.tunnel_vision is not None
            timeline.validate_source_footage(has_local_source_video=True)
            assert timeline.token_usage.total_tokens == 0
            return
        if story_format == StoryFormat.PODCAST_EXPLAINER:
            assert len(timeline.beats) == 1
            assert timeline.beats[0].visual_kind == VisualKind.VIDEO_CLIP
            assert timeline.beats[0].video_clip is not None
            assert timeline.beats[0].video_clip.podcast_explainer is not None
            timeline.validate_source_footage(has_local_source_video=True)
            assert timeline.token_usage.total_tokens == 0
            return
        assert len(timeline.beats) == 4
        assert [b.role for b in timeline.beats] == [
            BeatRole.HOOK,
            BeatRole.CONTEXT,
            BeatRole.ANALYSIS,
            BeatRole.ENGAGEMENT,
        ]
        assert timeline.total_duration > 0.0
        assert timeline.token_usage.total_tokens == 0
        assert timeline.token_usage.savings_percentage == 100.0

        if story_format == StoryFormat.PAUSE_HOOK:
            assert timeline.beats[0].visual_kind == VisualKind.VIDEO_CLIP
            assert timeline.beats[0].video_clip.pause_at == 2
            assert timeline.beats[0].narration
            timeline.validate_source_footage(has_local_source_video=True)
        else:
            assert timeline.beats[0].visual_kind == VisualKind.EDITORIAL_CARD
            assert timeline.beats[1].visual_kind == VisualKind.VIDEO_CLIP

        # Verify every beat has a non-None matching visual spec
        spec_map = {
            VisualKind.TACTICAL_2D: "tactical",
            VisualKind.FREEZE_CALLOUT: "freeze_callout",
            VisualKind.STAT_COMPARISON: "stat_comparison",
            VisualKind.LEAGUE_TABLE: "league_table",
            VisualKind.EDITORIAL_CARD: "editorial_card",
            VisualKind.VIDEO_CLIP: "video_clip",
        }
        for beat in timeline.beats:
            assert getattr(beat, spec_map[beat.visual_kind]) is not None

        if story_format == StoryFormat.FOOTBALL_BREAKDOWN:
            analysis_beat = timeline.beats[2]
            assert analysis_beat.visual_kind == VisualKind.TACTICAL_2D
            assert len(analysis_beat.tactical.players) >= 3
            assert len(analysis_beat.tactical.arrows) >= 1
            assert len(analysis_beat.tactical.zones) >= 1
        elif story_format == StoryFormat.FOOTBALL_COMPARISON:
            assert timeline.beats[2].visual_kind == VisualKind.STAT_COMPARISON
            assert len(timeline.beats[2].stat_comparison.metrics) >= 3
        elif story_format == StoryFormat.FOOTBALL_WHAT_IF:
            assert timeline.beats[2].visual_kind == VisualKind.LEAGUE_TABLE
            assert len(timeline.beats[2].league_table.rows) >= 4
        elif story_format == StoryFormat.UNTOLD_STORY:
            assert timeline.beats[2].visual_kind == VisualKind.EDITORIAL_CARD

    def test_context_behind_clip_with_and_without_source_url(self):
        director = StoryDirector(provider="rule_based")
        metadata = _make_metadata(num_comments=2, num_chapters=2)
        candidates = _make_candidates(count=2)

        # With source_url + candidate_clips -> VIDEO_CLIP on CONTEXT beat
        pack_with_src = ContextPackager.build_fact_pack(
            topic="Momen penalti dramatis",
            story_format=StoryFormat.CONTEXT_BEHIND_CLIP,
            metadata=metadata,
            candidates=candidates,
            club_focus="PSM Makassar",
        )
        tl_with_src = director.generate_timeline(pack_with_src)
        ctx_beat = tl_with_src.beats[1]
        assert ctx_beat.visual_kind == VisualKind.VIDEO_CLIP
        assert ctx_beat.video_clip is not None
        assert ctx_beat.video_clip.original_audio_volume == pytest.approx(0.25)

        # A script draft keeps the clip slot even before it has a source.
        pack_no_src = ContextPackager.build_fact_pack(
            topic="Momen penalti dramatis",
            story_format=StoryFormat.CONTEXT_BEHIND_CLIP,
            club_focus="PSM Makassar",
        )
        tl_no_src = director.generate_timeline(pack_no_src)
        assert tl_no_src.beats[1].visual_kind == VisualKind.VIDEO_CLIP
        assert tl_no_src.beats[1].video_clip is not None
        with pytest.raises(ValueError, match="Original footage is required"):
            tl_no_src.validate_source_footage()

    @patch("autoclip.director.llm_client.requests.post")
    def test_llm_two_call_flow_and_token_report(self, mock_post):
        filter_json = json.dumps(
            {"angle": "Bek tengah terlambat menutup half-space", "selected_clip_index": 0, "key_facts": ["Menit 88"]}
        )
        writer_json = json.dumps(
            {
                "title": "Kenapa Lini Belakang Persija Jebol?",
                "hook_line": "Satu langkah telat, gawang langsung bobol!",
                "engagement_question": "Salah bek atau gelandang?",
                "social_caption": "Bedah gol telat Liga 1 #Persija",
                "hashtags": ["Persija", "Liga1"],
                "beats": [
                    {
                        "beat_id": "b1",
                        "role": "hook",
                        "visual_kind": "editorial_card",
                        "narration": "Perhatikan detik ke-12 ini!",
                        "on_screen_text": "KESALAHAN FATAL",
                        "target_duration": 3.2,
                        "zoom_effect": "fast_punch",
                        "sfx": "whoosh",
                    },
                    {
                        "beat_id": "b2",
                        "role": "context",
                        "visual_kind": "video_clip",
                        "narration": "Tekanan lawan memaksa bek keluar.",
                        "on_screen_text": "SITUASI AWAL",
                        "target_duration": 8.0,
                    },
                    {
                        "beat_id": "b3",
                        "role": "analysis",
                        "visual_kind": "tactical_2d",
                        "narration": "Ruang half-space terbuka lebar.",
                        "on_screen_text": "HALF-SPACE KOSONG",
                        "target_duration": 15.0,
                        "sfx": "impact",
                    },
                    {
                        "beat_id": "b4",
                        "role": "engagement",
                        "visual_kind": "editorial_card",
                        "narration": "Menurutmu siapa yang salah?",
                        "on_screen_text": "KOMENTAR DI BAWAH",
                        "target_duration": 6.0,
                        "sfx": "pop",
                    },
                ],
            }
        )

        resp_filter = MagicMock()
        resp_filter.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": filter_json}]}}],
            "usageMetadata": {"promptTokenCount": 420, "candidatesTokenCount": 60, "cachedContentTokenCount": 0, "totalTokenCount": 480},
        }
        resp_writer = MagicMock()
        resp_writer.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": writer_json}]}}],
            "usageMetadata": {"promptTokenCount": 650, "candidatesTokenCount": 320, "cachedContentTokenCount": 150, "totalTokenCount": 970},
        }
        mock_post.side_effect = [resp_filter, resp_writer]

        pack = ContextPackager.build_fact_pack(
            topic="Bedah gol Persija",
            story_format=StoryFormat.FOOTBALL_BREAKDOWN,
            metadata=_make_metadata(num_comments=5),
            candidates=_make_candidates(count=3),
            club_focus="Persija Jakarta",
        )
        # Remove source_url to verify generation preserves the draft clip slot.
        pack.source_url = None

        settings = Settings(gemini_api_key="test-gem-key")
        client = HybridLLMClient(provider="gemini", settings=settings)
        director = StoryDirector(provider="gemini", llm_client=client)
        timeline = director.generate_timeline(pack)

        assert mock_post.call_count == 2
        assert timeline.token_usage.prompt_tokens == 1070
        assert timeline.token_usage.completion_tokens == 380
        assert timeline.token_usage.cached_tokens == 150
        assert timeline.token_usage.total_tokens == 1450
        assert timeline.token_usage.estimated_cost_usd > 0.0
        assert timeline.token_usage.savings_percentage == pytest.approx(97.58, rel=1e-2)

        assert timeline.beats[1].visual_kind == VisualKind.VIDEO_CLIP
        assert timeline.beats[1].video_clip is not None
        # Beat 3 had no tactical spec in raw JSON -> normalizer populated fallback TacticalSceneSpec
        assert timeline.beats[2].tactical is not None

    @patch("autoclip.director.llm_client.requests.post")
    def test_malformed_json_falls_back_to_rule_based(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "choices": [{"message": {"content": "{not valid json!!!"}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        }
        mock_post.return_value = mock_resp

        pack = ContextPackager.build_fact_pack(
            topic="Evaluasi lini tengah PSM",
            story_format=StoryFormat.FOOTBALL_BREAKDOWN,
            club_focus="PSM Makassar",
        )
        settings = Settings(openai_api_key="test-oa-key")
        client = HybridLLMClient(provider="openai", settings=settings)
        director = StoryDirector(provider="openai", llm_client=client)

        timeline = director.generate_timeline(pack, fallback_on_error=True)
        assert len(timeline.beats) == 4
        assert timeline.beats[2].tactical is not None

        with pytest.raises(json.JSONDecodeError):
            director.generate_timeline(pack, fallback_on_error=False)
