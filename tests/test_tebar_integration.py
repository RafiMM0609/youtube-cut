"""Tests for Tebar.app integration (client, API methods, and CLI interface)."""

import os
import sys
import json
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

from autoclip.integrations.tebar import TebarClient, TebarAPIError
from autoclip.cli import main


def test_tebar_client_unconfigured():
    """Client raises TebarAPIError when API key is missing."""
    with patch.dict(os.environ, {"TEBAR_API_KEY": ""}, clear=True):
        client = TebarClient(api_key="")
        assert not client.is_configured()

        with pytest.raises(TebarAPIError) as exc_info:
            client.list_accounts()
        assert "not configured" in str(exc_info.value).lower()


def test_tebar_client_configured():
    """Client recognizes configured API key."""
    client = TebarClient(api_key="tb_live_test_12345")
    assert client.is_configured()
    assert client.base_url == "https://api.tebar.app/v1"


def test_tebar_list_accounts_direct_list():
    """list_accounts handles array responses."""
    client = TebarClient(api_key="tb_live_test")
    mock_response = MagicMock()
    mock_response.ok = True
    mock_response.json.return_value = [
        {"id": "acc_tiktok_1", "platform": "tiktok", "username": "@creator_tt", "status": "active"},
        {"id": "acc_ig_2", "platform": "instagram", "username": "@creator_ig", "status": "active"},
    ]

    with patch("requests.request", return_value=mock_response) as mock_req:
        accounts = client.list_accounts()
        assert len(accounts) == 2
        assert accounts[0]["id"] == "acc_tiktok_1"
        assert accounts[1]["platform"] == "instagram"

        # Check request headers
        mock_req.assert_called_once()
        _, kwargs = mock_req.call_args
        assert kwargs["headers"]["Authorization"] == "Bearer tb_live_test"
        assert kwargs["headers"]["Content-Type"] == "application/json"


def test_tebar_list_accounts_nested_data():
    """list_accounts handles responses wrapped in {'data': [...]}."""
    client = TebarClient(api_key="tb_live_test")
    mock_response = MagicMock()
    mock_response.ok = True
    mock_response.json.return_value = {
        "data": [
            {"id": "acc_yt_1", "platform": "youtube", "name": "My Channel", "status": "active"}
        ]
    }

    with patch("requests.request", return_value=mock_response):
        accounts = client.list_accounts()
        assert len(accounts) == 1
        assert accounts[0]["id"] == "acc_yt_1"


def test_tebar_start_presigned_upload():
    """start_presigned_upload requests upload session with correct body."""
    client = TebarClient(api_key="tb_live_test")
    mock_response = MagicMock()
    mock_response.ok = True
    mock_response.json.return_value = {
        "id": "med_123",
        "upload_url": "https://storage.tebar.app/presigned/med_123",
        "upload_headers": {"x-amz-server-side-encryption": "AES256"},
    }

    with patch("requests.request", return_value=mock_response) as mock_req:
        res = client.start_presigned_upload(mime_type="video/mp4", size_bytes=1048576)
        assert res["id"] == "med_123"
        assert res["upload_url"] == "https://storage.tebar.app/presigned/med_123"

        _, kwargs = mock_req.call_args
        assert kwargs["json"]["mime_type"] == "video/mp4"
        assert kwargs["json"]["size_bytes"] == 1048576


def test_tebar_upload_file_data_stream(tmp_path: Path):
    """upload_file_data streams binary file to storage URL."""
    test_file = tmp_path / "clip.mp4"
    test_file.write_bytes(b"VIDEO_BINARY_DATA_12345")

    client = TebarClient(api_key="tb_live_test")
    mock_put_resp = MagicMock()
    mock_put_resp.ok = True

    with patch("requests.put", return_value=mock_put_resp) as mock_put:
        client.upload_file_data(
            upload_url="https://storage.tebar.app/presigned/med_123",
            file_path=test_file,
            upload_headers={"x-amz-server-side-encryption": "AES256"},
            mime_type="video/mp4",
        )

        mock_put.assert_called_once()
        _, kwargs = mock_put.call_args
        assert kwargs["headers"]["Content-Type"] == "video/mp4"
        assert kwargs["headers"]["x-amz-server-side-encryption"] == "AES256"


def test_tebar_complete_upload():
    """complete_upload calls completion endpoint."""
    client = TebarClient(api_key="tb_live_test")
    mock_response = MagicMock()
    mock_response.ok = True
    mock_response.json.return_value = {"id": "med_123", "status": "ready"}

    with patch("requests.request", return_value=mock_response) as mock_req:
        res = client.complete_upload("med_123")
        assert res["status"] == "ready"
        _, kwargs = mock_req.call_args
        assert kwargs["url"] == "https://api.tebar.app/v1/media/med_123/complete"
        assert kwargs["method"] == "POST"


def test_tebar_upload_media_end_to_end(tmp_path: Path):
    """upload_media runs initiate -> stream -> complete."""
    test_file = tmp_path / "highlight.mp4"
    test_file.write_bytes(b"TEST_VIDEO_BYTES")

    client = TebarClient(api_key="tb_live_test")

    with patch.object(
        client,
        "start_presigned_upload",
        return_value={"id": "med_abc", "upload_url": "https://storage.tebar.app/upload"},
    ) as mock_init, patch.object(client, "upload_file_data") as mock_stream, patch.object(
        client, "complete_upload", return_value={"id": "med_abc", "status": "ready"}
    ) as mock_complete:
        media_id = client.upload_media(test_file)
        assert media_id == "med_abc"
        mock_init.assert_called_once()
        mock_stream.assert_called_once()
        mock_complete.assert_called_once_with("med_abc")


def test_tebar_create_post_auto_targets():
    """create_post auto-populates all connected account IDs when targets is None."""
    client = TebarClient(api_key="tb_live_test")

    with patch.object(
        client,
        "list_accounts",
        return_value=[
            {"id": "acc_1", "platform": "tiktok"},
            {"id": "acc_2", "platform": "youtube"},
        ],
    ), patch("requests.request") as mock_req:
        mock_resp = MagicMock()
        mock_resp.ok = True
        mock_resp.json.return_value = {"id": "post_999", "status": "queued"}
        mock_req.return_value = mock_resp

        res = client.create_post(
            content="Check this out! #shorts",
            media_ids=["med_abc"],
            scheduled_at="2026-11-20T10:00:00Z",
        )

        assert res["id"] == "post_999"
        _, kwargs = mock_req.call_args
        body = kwargs["json"]
        assert body["content"] == "Check this out! #shorts"
        assert body["media_ids"] == ["med_abc"]
        assert body["targets"] == [{"account_id": "acc_1"}, {"account_id": "acc_2"}]
        assert body["scheduled_at"] == "2026-11-20T10:00:00Z"
        assert "Idempotency-Key" in kwargs["headers"]


def test_tebar_publish_clip(tmp_path: Path):
    """publish_clip orchestrates upload and post creation."""
    test_file = tmp_path / "super_clip.mp4"
    test_file.write_bytes(b"TEST")

    client = TebarClient(api_key="tb_live_test")

    with patch.object(client, "upload_media", return_value="med_999") as mock_up, patch.object(
        client, "create_post", return_value={"id": "post_777", "status": "published"}
    ) as mock_post:
        result = client.publish_clip(test_file, caption="Awesome Play")
        assert result["media_id"] == "med_999"
        assert result["post"]["id"] == "post_777"
        mock_up.assert_called_once_with(test_file)
        mock_post.assert_called_once_with(
            content="Awesome Play",
            media_ids=["med_999"],
            target_account_ids=None,
            scheduled_at=None,
            as_draft=False,
            target_options=None,
        )


def test_cli_tebar_help(capsys):
    """CLI tebar subcommand shows help."""
    with patch.object(sys, "argv", ["autoclip", "tebar", "--help"]):
        with pytest.raises(SystemExit) as exc:
            main()
        assert exc.value.code == 0
        captured = capsys.readouterr()
        assert "accounts" in captured.out
        assert "upload" in captured.out
        assert "post" in captured.out


def test_cli_tebar_missing_api_key(capsys):
    """CLI exits with error when TEBAR_API_KEY is not set."""
    with patch.dict(os.environ, {"TEBAR_API_KEY": ""}, clear=True):
        with patch.object(sys, "argv", ["autoclip", "tebar", "accounts"]):
            with pytest.raises(SystemExit) as exc:
                main()
            assert exc.value.code == 1


def test_cli_tebar_accounts_success():
    """CLI displays connected accounts in table format."""
    mock_accounts = [
        {"id": "acc_1", "platform": "tiktok", "username": "@gaming", "status": "active"},
        {"id": "acc_2", "platform": "instagram", "name": "Gaming Reel", "status": "active"},
    ]

    with patch.dict(os.environ, {"TEBAR_API_KEY": "tb_live_test"}):
        with patch.object(sys, "argv", ["autoclip", "tebar", "accounts"]), patch(
            "autoclip.integrations.tebar.TebarClient.list_accounts", return_value=mock_accounts
        ):
            # Should run without error
            main()


def test_cli_tebar_post_latest(tmp_path: Path):
    """CLI autoclip tebar post --latest finds and posts newest clip."""
    clip = tmp_path / "clip_01.mp4"
    clip.write_bytes(b"CLIP_DATA")

    with patch.dict(os.environ, {"TEBAR_API_KEY": "tb_live_test"}):
        with patch.object(
            sys, "argv", ["autoclip", "tebar", "post", "--latest", "--out-dir", str(tmp_path), "--draft"]
        ), patch(
            "autoclip.integrations.tebar.TebarClient.publish_clip",
            return_value={"media_id": "med_1", "post": {"id": "p_1", "status": "queued"}},
        ) as mock_pub:
            main()
            mock_pub.assert_called_once()
            _, kwargs = mock_pub.call_args
            assert kwargs.get("as_draft") is True


def test_tebar_resolve_account_by_username():
    """Client resolves usernames/handles to their account UUIDs."""
    client = TebarClient(api_key="tb_live_test")
    mock_accounts = [
        {"id": "uuid-1234", "platform": "tiktok", "username": "creator.handle"},
        {"id": "uuid-5678", "platform": "instagram", "username": "other_user"},
    ]
    with patch.object(client, "list_accounts", return_value=mock_accounts):
        res = client.resolve_account_ids(["@creator.handle", "uuid-5678", "non_existent"])
        assert res == ["uuid-1234", "uuid-5678", "non_existent"]

