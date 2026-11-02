"""Stream downloader for selective byte-range video slicing via yt-dlp."""

import shutil
import logging
from pathlib import Path
from typing import Optional
import yt_dlp

from autoclip.core.config import get_settings

logger = logging.getLogger(__name__)


class StreamDownloader:
    """Downloads selective time sections of YouTube videos to save bandwidth."""

    def __init__(self, temp_dir: Optional[Path] = None):
        self.settings = get_settings()
        self.temp_dir = temp_dir or self.settings.temp_dir
        self.temp_dir.mkdir(parents=True, exist_ok=True)

    def download_section(
        self,
        video_url: str,
        start_sec: float,
        end_sec: float,
        output_file: Path,
    ) -> Path:
        """Downloads only the specified byte section of video via yt-dlp.

        Args:
            video_url: Target YouTube watch URL.
            start_sec: Start time offset in seconds.
            end_sec: End time offset in seconds.
            output_file: Target path where sliced MP4 should be stored.

        Returns:
            Resolved Path to the downloaded video slice.
        """
        section_str = f"*{int(start_sec)}-{int(end_sec) + 1}"
        ydl_opts = {
            "format": "bestvideo[ext=mp4][height<=1080]+bestaudio[ext=m4a]/best[ext=mp4]/best/all",
            "outtmpl": str(output_file.parent / f"{output_file.stem}.%(ext)s"),
            "download_ranges": yt_dlp.utils.download_range_func(None, [(start_sec, end_sec + 1)]),
            "force_keyframes_at_cuts": True,
            "quiet": True,
            "no_warnings": True,
            "extractor_args": {
                "youtube": {
                    "player_client": self.settings.youtube_player_clients
                }
            },
        }

        logger.debug(f"Downloading stream section {section_str} to {output_file}")
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([video_url])

        # yt-dlp might append .mp4 or .mkv depending on stream container
        expected = output_file
        if not expected.exists():
            candidates = [
                c for c in self.temp_dir.glob(f"{output_file.stem}*")
                if not str(c).endswith(".part")
            ]
            if candidates:
                shutil.move(str(candidates[0]), str(expected))
            else:
                raise FileNotFoundError(f"Failed to download video section {section_str}")

        return expected
