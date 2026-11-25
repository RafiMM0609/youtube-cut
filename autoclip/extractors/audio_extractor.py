"""Audio stream extractor using yt-dlp and AudioExcitementAnalyzer."""

import logging
from pathlib import Path
from typing import Optional
import yt_dlp

from autoclip.core.config import get_settings
from autoclip.core.models import AudioAnalysisResult
from autoclip.engine.audio_analyzer import AudioExcitementAnalyzer

logger = logging.getLogger(__name__)


class AudioExtractor:
    """Downloads audio-only stream and executes local audio excitement analysis."""

    def __init__(
        self,
        analyzer: Optional[AudioExcitementAnalyzer] = None,
        temp_dir: Optional[Path] = None,
    ):
        self.settings = get_settings()
        self.analyzer = analyzer or AudioExcitementAnalyzer()
        self.temp_dir = temp_dir or self.settings.temp_dir
        self.temp_dir.mkdir(parents=True, exist_ok=True)

    def extract(self, video_url: str, video_id: str = "temp") -> AudioAnalysisResult:
        """Downloads audio stream for video_url, analyzes loudness, and cleans up.

        Args:
            video_url: YouTube URL or local video path.
            video_id: Unique identifier for temporary file naming.

        Returns:
            AudioAnalysisResult containing RMS samples and silence intervals.
        """
        # If video_url is a local file that exists, analyze directly
        try:
            local_path = Path(video_url)
            if local_path.is_file():
                logger.info("Analyzing local audio/video file directly: %s", local_path)
                return self.analyzer.analyze_file(local_path)
        except Exception:
            pass

        out_template = str(self.temp_dir / f"audio_{video_id}.%(ext)s")
        ydl_opts = {
            "format": "bestaudio[ext=m4a]/bestaudio/best[ext=m4a]/best",
            "outtmpl": out_template,
            "quiet": True,
            "no_warnings": True,
            "extractor_args": {
                "youtube": {
                    "player_client": self.settings.youtube_player_clients
                }
            },
        }

        downloaded_file: Optional[Path] = None
        try:
            logger.info("Fetching audio-only stream for excitement analysis: %s", video_url)
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([video_url])

            candidates = list(self.temp_dir.glob(f"audio_{video_id}.*"))
            valid_candidates = [c for c in candidates if not str(c).endswith(".part")]
            if not valid_candidates:
                logger.warning("No audio file found after yt-dlp download for %s", video_id)
                return AudioAnalysisResult(is_available=False)

            downloaded_file = valid_candidates[0]
            logger.info("Running FFmpeg excitement analysis on: %s", downloaded_file.name)
            return self.analyzer.analyze_file(downloaded_file)

        except Exception as e:
            logger.warning("Audio extraction failed for %s: %s", video_url, e)
            return AudioAnalysisResult(is_available=False)
        finally:
            if downloaded_file and downloaded_file.exists():
                downloaded_file.unlink(missing_ok=True)
            for p in self.temp_dir.glob(f"audio_{video_id}.*.part"):
                p.unlink(missing_ok=True)
