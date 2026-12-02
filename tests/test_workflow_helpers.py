"""Unit tests for the 3 workflow helpers: Edge-TTS retry, story inspect, and tebar draft-batch."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from autoclip.composer.frame_inspector import annotate_frame_image, compute_sample_timestamps
from autoclip.integrations.tebar import TebarAPIError, TebarClient
from autoclip.tts.synthesizer import VoiceOverSynthesizer


def test_edge_tts_retries_transient_errors(tmp_path: Path):
    synth = VoiceOverSynthesizer(provider="edge")
    attempts = {"count": 0}

    async def fake_edge_save(text: str, raw_mp3: Path, voice: str, rate: str) -> None:
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise RuntimeError("NoAudioReceived transient")
        raw_mp3.write_bytes(b"FAKE_MP3_DATA")

    out_wav = tmp_path / "vo.wav"
    with (
        patch.object(synth, "_edge_save_async", side_effect=fake_edge_save),
        patch.object(synth, "_normalize_audio", side_effect=lambda src, dst: dst.write_bytes(src.read_bytes())),
        patch("autoclip.tts.synthesizer.time.sleep") as mock_sleep,
    ):
        synth._synthesize_edge("Halo dunia", out_wav, "id-ID-ArdiNeural", "+0%", max_retries=3, retry_delay=0.1)

    assert attempts["count"] == 3
    assert mock_sleep.call_count == 2
    assert out_wav.read_bytes() == b"FAKE_MP3_DATA"


def test_frame_inspector_timestamps_and_grid():
    ov = compute_sample_timestamps(120.0, overview=True, count=6)
    assert len(ov) == 6
    assert ov[0] < ov[-1] <= 120.0

    rng = compute_sample_timestamps(120.0, overview=False, start=10.0, end=12.0, step=0.5)
    assert rng == [10.0, 10.5, 11.0, 11.5, 12.0]

    im = Image.new("RGB", (480, 270), (20, 90, 40))
    annotated = annotate_frame_image(im, 0, 10.5, grid_step_pct=10)
    assert annotated.size == (480, 270)
    # Yellow grid line at 10% x=48 should be drawn
    assert annotated.getpixel((48, 135)) == (255, 255, 0)


def test_tebar_publish_draft_batch_polls_and_saves_evidence(tmp_path: Path):
    clip_dir = tmp_path / "01_clip"
    clip_dir.mkdir()
    mp4 = clip_dir / "01_clip.mp4"
    mp4.write_bytes(b"mp4bytes")
    manifest = {
        "story_id": "01_clip",
        "video_path": str(mp4),
        "social_caption": "Caption tes #Football",
    }
    (clip_dir / "01_clip_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    client = TebarClient(api_key="test_key")
    poll_states = iter([
        {"id": "post-1", "status": "publishing", "targets": [{"options": {"post_mode": "draft"}}], "error": None},
        {"id": "post-1", "status": "published", "targets": [{"options": {"post_mode": "draft"}}], "error": None},
    ])

    with (
        patch.object(
            client,
            "list_accounts",
            return_value=[{"id": "acc-1", "platform": "tiktok", "username": "anton.fergie", "status": "active"}],
        ),
        patch.object(
            client,
            "publish_clip",
            return_value={
                "media_id": "med-1",
                "post": {"id": "post-1", "status": "publishing", "targets": [{"options": {"post_mode": "draft"}}]},
            },
        ) as mock_pub,
        patch.object(client, "get_post", side_effect=lambda _pid: next(poll_states)),
    ):
        results = client.publish_draft_batch(
            batch_dir=tmp_path,
            username="@anton.fergie",
            poll_attempts=3,
            poll_interval=0.0,
        )

    assert len(results) == 1
    assert results[0]["status"] == "published"
    assert results[0]["post_mode"] == ["draft"]
    assert mock_pub.call_args.kwargs["as_draft"] is True
    assert (tmp_path / "tebar_draft_results.json").is_file()


def test_tebar_publish_draft_batch_rejects_non_draft_target(tmp_path: Path):
    mp4 = tmp_path / "c.mp4"
    mp4.write_bytes(b"mp4")
    (tmp_path / "c_manifest.json").write_text(
        json.dumps({"story_id": "c", "video_path": str(mp4), "social_caption": "cap"}),
        encoding="utf-8",
    )
    client = TebarClient(api_key="test_key")
    with (
        patch.object(
            client,
            "list_accounts",
            return_value=[{"id": "acc-1", "platform": "tiktok", "username": "anton.fergie", "status": "active"}],
        ),
        patch.object(
            client,
            "publish_clip",
            return_value={"media_id": "m1", "post": {"id": "p1", "status": "published", "targets": [{"options": {"post_mode": "public"}}]}},
        ),
    ):
        with pytest.raises(TebarAPIError, match="Draft mode verification failed"):
            client.publish_draft_batch(batch_dir=tmp_path, username="anton.fergie", poll_interval=0.0)
