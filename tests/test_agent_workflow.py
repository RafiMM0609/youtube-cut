"""Unit tests for Zero-API-Key Agent-Native Story Workflow (AgentStoryHelper & CLI)."""

import json
import sys
from unittest.mock import MagicMock

import pytest

from autoclip import cli
from autoclip.core.models import (
    Chapter,
    CommentSignal,
    HighlightCandidate,
    ScoreBreakdown,
    VideoMetadata,
)
from autoclip.director import AgentStoryHelper
from autoclip.story.models import BeatRole, SfxCue, StoryFormat, StoryTimeline, VisualKind


class TestAgentStoryHelper:
    @pytest.mark.parametrize(
        "fmt_input,expected_enum",
        [
            ("breakdown", StoryFormat.FOOTBALL_BREAKDOWN),
            ("context", StoryFormat.CONTEXT_BEHIND_CLIP),
            ("comparison", StoryFormat.FOOTBALL_COMPARISON),
            ("untold", StoryFormat.UNTOLD_STORY),
            ("what_if", StoryFormat.FOOTBALL_WHAT_IF),
            (StoryFormat.FOOTBALL_BREAKDOWN, StoryFormat.FOOTBALL_BREAKDOWN),
        ],
    )
    def test_build_skeleton_all_five_formats(self, fmt_input, expected_enum):
        timeline = AgentStoryHelper.build_skeleton(
            story_format=fmt_input,
            topic="Analisis transisi Persija Jakarta",
            club_focus="Persija Jakarta",
            source_url="https://www.youtube.com/watch?v=demo123"
            if expected_enum == StoryFormat.CONTEXT_BEHIND_CLIP
            else None,
            target_duration=35.0,
        )
        assert isinstance(timeline, StoryTimeline)
        assert timeline.format == expected_enum
        assert len(timeline.beats) == 4
        assert timeline.token_usage.total_tokens == 0
        assert timeline.token_usage.savings_percentage == 100.0
        assert timeline.total_duration > 0

        if expected_enum == StoryFormat.CONTEXT_BEHIND_CLIP:
            assert timeline.source_url == "https://www.youtube.com/watch?v=demo123"
            clip_beats = [b for b in timeline.beats if b.visual_kind == VisualKind.VIDEO_CLIP]
            assert len(clip_beats) == 1
            assert clip_beats[0].video_clip is not None

    def test_legacy_jj_mix_script_migrates_to_focus_track(self):
        payload = AgentStoryHelper.build_skeleton("focus_track").model_dump(mode="json")
        payload["format"] = "jj_mix"
        payload["beats"][0]["video_clip"].update(
            start_time=2.0, end_time=7.0, original_audio_volume=0.12,
        )
        assert StoryTimeline.model_validate_json(json.dumps(payload)).format == StoryFormat.FOCUS_TRACK

        timeline, warnings = AgentStoryHelper.validate_and_normalize(payload, has_local_source_video=True)

        assert timeline.format == StoryFormat.FOCUS_TRACK
        assert timeline.total_duration == 5.0
        assert timeline.beats[0].video_clip.original_audio_volume == 1.0
        assert warnings == []

    def test_prepare_fact_pack_with_mocked_extractor(self):
        mock_extractor = MagicMock()
        mock_extractor.extract.return_value = VideoMetadata(
            id="vid99",
            url="https://www.youtube.com/watch?v=vid99",
            title="Persija vs PSM Highlights",
            channel="Liga 1 TV",
            duration=300.0,
            chapters=[Chapter(title="Babak Pertama", start_time=0.0, end_time=150.0)],
            comments_with_timestamps=[
                CommentSignal(author="fan1", text="Menit 2:10 gila banget", timestamp_seconds=130.0, like_count=42)
            ],
        )
        mock_scorer = MagicMock()
        mock_scorer.detect_highlights.return_value = [
            HighlightCandidate(
                id="c1",
                start_time=120.0,
                end_time=140.0,
                duration=20.0,
                composite_score=0.91,
                breakdown=ScoreBreakdown(heatmap_score=0.9),
                label="Momen 1",
                transcript_snippet="Gol penentu kemenangan!",
            )
        ]

        pack = AgentStoryHelper.prepare_fact_pack(
            topic="",
            story_format="context",
            video_url="https://www.youtube.com/watch?v=vid99",
            club_focus="Persija Jakarta",
            extractor=mock_extractor,
            scoring_engine=mock_scorer,
        )
        assert pack.topic == "Persija vs PSM Highlights"
        assert pack.format == StoryFormat.CONTEXT_BEHIND_CLIP
        assert len(pack.candidate_clips) == 1
        assert len(pack.top_comments) == 1
        assert pack.estimated_input_tokens > 0

    def test_validate_and_normalize_autofill_and_warnings(self):
        long_headline = "H" * 105
        long_tactical_headline = "T" * 70
        long_on_screen = "S" * 65

        minimal_payload = {
            "title": "Bedah Gol Transisi Persija",
            "format": "breakdown",
            "club_focus": "Persija Jakarta",
            "hook_line": "Celah half-space ini fatal!",
            "engagement_question": "Salah bek atau gelandang?",
            "social_caption": "Bedah taktik Persija #Liga1",
            "beats": [
                {
                    "role": "hook",
                    "visual_kind": "editorial_card",
                    "narration": "Perhatikan detik krusial ini saat garis belakang Persija terbuka.",
                    "on_screen_text": long_on_screen,
                    "editorial_card": {
                        "kicker": "BEDAH TAKTIK",
                        "headline": long_headline,
                    },
                },
                {
                    "role": "analysis",
                    "visual_kind": "tactical_2d",
                    "narration": "Bek tengah tertarik keluar sehingga ruang half-space kanan kosong.",
                    "on_screen_text": "HALF-SPACE TERBUKA",
                    "tactical": {
                        "headline": long_tactical_headline,
                        "players": [
                            {"id": "p1", "label": "CB_KANAN", "team": "home", "start_x": 45.0, "start_y": 70.0}
                        ],
                    },
                },
            ],
        }

        with pytest.raises(ValueError, match="at least one video_clip"):
            AgentStoryHelper.validate_and_normalize(minimal_payload)
        minimal_payload["beats"].append({
            "role": "context",
            "visual_kind": "video_clip",
            "narration": "",
            "on_screen_text": "CUPLIKAN",
            "target_duration": 1.0,
            "video_clip": {"start_time": 2, "end_time": 3},
        })
        timeline, warnings = AgentStoryHelper.validate_and_normalize(
            minimal_payload, has_local_source_video=True
        )

        # Auto-filled fields
        assert timeline.story_id.startswith("story_")
        assert timeline.format == StoryFormat.FOOTBALL_BREAKDOWN
        assert timeline.beats[0].beat_id == "beat_1_hook"
        assert timeline.beats[0].zoom_effect == "fast_punch"
        assert timeline.beats[0].sfx == SfxCue.WHOOSH
        assert timeline.beats[1].beat_id == "beat_2_analysis"
        assert timeline.beats[1].zoom_effect == "subtle_in"
        assert timeline.beats[1].sfx == SfxCue.NONE
        assert timeline.beats[0].start_time == 0.0
        assert timeline.beats[1].start_time == timeline.beats[0].end_time
        assert timeline.total_duration == timeline.beats[-1].end_time
        assert timeline.token_usage.total_tokens == 0
        assert timeline.token_usage.savings_percentage == 100.0

        # Layout & broadcast warnings
        joined = "\n".join(warnings)
        assert "exceeds 4 chars" in joined
        assert "editorial_card.headline exceeds 95 chars" in joined
        assert "tactical.headline exceeds 65 chars" in joined
        assert "on_screen_text exceeds 60 chars" in joined
        assert "outside the recommended 15s-55s range" in joined

    def test_video_clip_preserved_with_local_source_video(self):
        payload = {
            "title": "Momen Kunci",
            "format": "context",
            "hook_line": "Lihat momen ini!",
            "engagement_question": "Setuju?",
            "social_caption": "Momen kunci #Liga1",
            "beats": [
                {
                    "role": "hook",
                    "visual_kind": "editorial_card",
                    "narration": "Ini momen yang jarang disorot kamera saat pertandingan berlangsung.",
                    "on_screen_text": "MOMEN KUNCI",
                },
                {
                    "role": "context",
                    "visual_kind": "video_clip",
                    "narration": "Perhatikan reaksi bangku cadangan tepat sebelum gol tercipta.",
                    "on_screen_text": "REAKSI BENCH",
                    "video_clip": {"start_time": 10.0, "end_time": 18.0},
                },
                {
                    "role": "engagement",
                    "visual_kind": "editorial_card",
                    "narration": "Menurut kamu keputusan pelatih sudah tepat atau terlambat?",
                    "on_screen_text": "OPINI KAMU?",
                },
            ],
        }

        with pytest.raises(ValueError, match="Original footage is required"):
            AgentStoryHelper.validate_and_normalize(payload)

        # With local source video -> preserved
        tl_local, _ = AgentStoryHelper.validate_and_normalize(
            payload, has_local_source_video=True
        )
        assert tl_local.beats[1].visual_kind == VisualKind.VIDEO_CLIP
        assert tl_local.beats[1].video_clip is not None


class TestAgentStoryCLI:
    def test_cli_story_skeleton_and_validate_fix_json(self, tmp_path, monkeypatch, capsys):
        skeleton_path = tmp_path / "agent_script.json"

        # 1. Run `autoclip story skeleton --json`
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "autoclip",
                "story",
                "skeleton",
                "--format",
                "pause_hook",
                "--url",
                "https://www.youtube.com/watch?v=example",
                "--topic",
                "Pressing Tinggi Persija",
                "--club",
                "Persija Jakarta",
                "--out",
                str(skeleton_path),
                "--json",
            ],
        )
        cli.main()
        captured_skel = capsys.readouterr()
        skel_data = json.loads(captured_skel.out)
        assert skel_data["format"] == "pause_hook"
        assert skeleton_path.is_file()

        # 2. Mutate skeleton like an AI agent (omit story_id & sfx, use short alias)
        skel_data.pop("story_id", None)
        skel_data["format"] = "pause_hook"
        skel_data["beats"][0].pop("sfx", None)
        skel_data["beats"][0]["narration"] = "Lihat pergeseran blok tengah Persija dalam lima detik ini."
        skeleton_path.write_text(json.dumps(skel_data, indent=2), encoding="utf-8")

        # 3. Run `autoclip story validate <path> --fix --json`
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "autoclip",
                "story",
                "validate",
                str(skeleton_path),
                "--fix",
                "--json",
            ],
        )
        cli.main()
        captured_val = capsys.readouterr()
        val_data = json.loads(captured_val.out)
        assert val_data["valid"] is True
        assert val_data["fixed"] is True
        assert val_data["timeline"]["story_id"].startswith("story_")
        assert val_data["timeline"]["beats"][0]["sfx"] == "whoosh"

        # Verify file on disk was updated by --fix
        reloaded = json.loads(skeleton_path.read_text(encoding="utf-8"))
        assert reloaded["story_id"] == val_data["timeline"]["story_id"]
        assert reloaded["format"] == "pause_hook"
