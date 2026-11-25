"""Tests for Magic Wormhole sender and CLI integration."""

import os
import sys
import time
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

from autoclip.processor.wormhole_sender import WormholeSender
from autoclip.cli import main


def test_get_latest_rendered_clip_empty(tmp_path: Path):
    """Returns None when output folder is empty or has no mp4."""
    assert WormholeSender.get_latest_rendered_clip(tmp_path) is None

    # Put a non-mp4 file
    (tmp_path / "notes.txt").write_text("hello", encoding="utf-8")
    assert WormholeSender.get_latest_rendered_clip(tmp_path) is None


def test_get_latest_rendered_clip_finds_newest(tmp_path: Path):
    """Finds the most recently modified MP4 file."""
    f1 = tmp_path / "clip_01.mp4"
    f2 = tmp_path / "clip_02.mp4"

    f1.write_bytes(b"data1")
    # Artificial timestamp shift
    os.utime(f1, (time.time() - 100, time.time() - 100))

    f2.write_bytes(b"data2")
    os.utime(f2, (time.time() - 10, time.time() - 10))

    latest = WormholeSender.get_latest_rendered_clip(tmp_path)
    assert latest is not None
    assert latest.name == "clip_02.mp4"


def test_get_all_clips(tmp_path: Path):
    """Returns all MP4 files ordered by modification time descending."""
    f1 = tmp_path / "clip_01.mp4"
    f2 = tmp_path / "clip_02.mp4"

    f1.write_bytes(b"data1")
    os.utime(f1, (time.time() - 50, time.time() - 50))

    f2.write_bytes(b"data2")
    os.utime(f2, (time.time() - 10, time.time() - 10))

    clips = WormholeSender.get_all_clips(tmp_path)
    assert len(clips) == 2
    assert clips[0].name == "clip_02.mp4"
    assert clips[1].name == "clip_01.mp4"


def test_send_missing_path_raises():
    """Raises FileNotFoundError if target path does not exist."""
    with pytest.raises(FileNotFoundError):
        WormholeSender.send("nonexistent_path_xyz_1234.mp4")


def test_send_builds_correct_command(tmp_path: Path):
    """Verifies that WormholeSender builds expected subprocess command."""
    sample_file = tmp_path / "sample.mp4"
    sample_file.write_bytes(b"video bytes")

    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0)

        # 1. Basic send
        code = WormholeSender.send(sample_file)
        assert code == 0
        mock_run.assert_called_once()
        args = mock_run.call_args[0][0]
        assert args[0] == sys.executable
        assert args[1:4] == ["-m", "wormhole", "send"]
        assert args[-1] == str(sample_file.resolve())

        # 2. Send with custom code, qr, and hide_progress
        mock_run.reset_mock()
        WormholeSender.send(sample_file, code="my-secret-123", show_qr=True, hide_progress=True)
        args2 = mock_run.call_args[0][0]
        assert "--code" in args2
        assert "my-secret-123" in args2
        assert "--qr" in args2
        assert "--hide-progress" in args2


def test_cli_send_help(monkeypatch, capsys):
    """Verifies CLI argument parsing for send subcommand."""
    monkeypatch.setattr(sys, "argv", ["autoclip", "send", "--help"])
    with pytest.raises(SystemExit) as exc_info:
        main()
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert "Magic Wormhole" in captured.out
    assert "--qr" in captured.out
    assert "--all" in captured.out
