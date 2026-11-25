"""Wormhole secure P2P file sender for rendered video clips."""

import sys
import logging
import subprocess
from pathlib import Path
from typing import Optional, List

logger = logging.getLogger(__name__)


class WormholeSender:
    """Manages transmitting rendered video clips securely using Magic Wormhole."""

    @staticmethod
    def get_latest_rendered_clip(output_dir: Path | str = "./output") -> Optional[Path]:
        """Finds the most recently modified MP4 clip in the output directory.

        Args:
            output_dir: Directory containing rendered clips.

        Returns:
            Path to the newest MP4 file, or None if none found.
        """
        p = Path(output_dir)
        if not p.exists() or not p.is_dir():
            return None

        mp4_files = [f for f in p.glob("*.mp4") if f.is_file() and f.stat().st_size > 0]
        if not mp4_files:
            return None

        # Sort by last modified time descending
        mp4_files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        return mp4_files[0]

    @staticmethod
    def get_all_clips(output_dir: Path | str = "./output") -> List[Path]:
        """Lists all rendered MP4 clips sorted by modification time descending."""
        p = Path(output_dir)
        if not p.exists() or not p.is_dir():
            return []

        mp4_files = [f for f in p.glob("*.mp4") if f.is_file() and f.stat().st_size > 0]
        mp4_files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        return mp4_files

    @classmethod
    def send(
        cls,
        path: Path | str,
        code: Optional[str] = None,
        show_qr: bool = False,
        hide_progress: bool = False,
    ) -> int:
        """Sends a file or directory via Magic Wormhole.

        Args:
            path: Target file or directory to transmit.
            code: Optional pre-shared passphrase code.
            show_qr: Whether to display an ASCII QR code in the terminal.
            hide_progress: Whether to suppress the progress bar.

        Returns:
            Process return code (0 for success).
        """
        target = Path(path).resolve()
        if not target.exists():
            raise FileNotFoundError(f"Target path for wormhole send does not exist: {target}")

        cmd = [sys.executable, "-m", "wormhole", "send"]

        if code:
            cmd.extend(["--code", code])
        if show_qr:
            cmd.append("--qr")
        if hide_progress:
            cmd.append("--hide-progress")

        cmd.append(str(target))

        logger.info("Executing wormhole send for: %s", target)
        try:
            # Run interactively with inherited stdin/stdout/stderr for live codes and progress
            result = subprocess.run(cmd)
            return result.returncode
        except KeyboardInterrupt:
            print("\n[Wormhole] Transfer cancelled by user.")
            return 130
        except Exception as e:
            logger.exception("Failed to run wormhole send: %s", e)
            return 1
