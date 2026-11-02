"""Video rendering engine executing downloads, subtitle generation, and FFmpeg."""

import logging
import subprocess
from pathlib import Path
from typing import Optional, List

from autoclip.core.config import get_settings
from autoclip.core.models import (
    HighlightCandidate,
    RenderedClip,
    ClipperConfig,
    SubtitleSegment,
)
from autoclip.processor.ffmpeg_builder import FFmpegBuilder
from autoclip.processor.subtitle_styler import SubtitleStyler
from autoclip.processor.stream_downloader import StreamDownloader

logger = logging.getLogger(__name__)


class VideoEditor:
    """Manages downloading video sections and rendering final vertical clips."""

    def __init__(
        self,
        temp_dir: Optional[Path] = None,
        downloader: Optional[StreamDownloader] = None,
    ):
        self.settings = get_settings()
        self.temp_dir = temp_dir or self.settings.temp_dir
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.downloader = downloader or StreamDownloader(temp_dir=self.temp_dir)

    def render_clip(
        self,
        video_url: str,
        candidate: HighlightCandidate,
        config: ClipperConfig,
        subtitles: List[SubtitleSegment],
        clip_index: int = 1,
    ) -> RenderedClip:
        """Downloads segment, applies styling/crop, and outputs production MP4."""
        out_dir = Path(config.output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        clip_id = f"clip_{clip_index:02d}_{int(candidate.start_time)}s"
        final_mp4 = out_dir / f"{clip_id}.mp4"
        raw_segment_mp4 = self.temp_dir / f"raw_{clip_id}.mp4"
        ass_path = self.temp_dir / f"subs_{clip_id}.ass"

        logger.info(f"Rendering {clip_id}: {candidate.start_time:.1f}s -> {candidate.end_time:.1f}s")

        try:
            # 1. Download selective byte section
            self.downloader.download_section(
                video_url=video_url,
                start_sec=candidate.start_time,
                end_sec=candidate.end_time,
                output_file=raw_segment_mp4,
            )

            # 2. Generate stylized ASS subtitles if enabled and available
            has_subs = bool(config.enable_subtitles and subtitles)
            if has_subs:
                SubtitleStyler.generate_ass(
                    subtitles=subtitles,
                    clip_start=candidate.start_time,
                    clip_end=candidate.end_time,
                    output_path=ass_path,
                )

            # 3. Build & execute FFmpeg rendering pipeline
            cmd = FFmpegBuilder.build_command(
                input_video=raw_segment_mp4,
                output_video=final_mp4,
                config=config,
                start_time=0.0,
                duration=candidate.duration,
                ass_subtitle_path=ass_path if has_subs else None,
            )

            logger.info(f"Executing FFmpeg pipeline for {clip_id}")
            result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

            if result.returncode != 0:
                logger.error(f"FFmpeg error: {result.stderr}")
                raise RuntimeError(f"FFmpeg failed with code {result.returncode}: {result.stderr[-500:]}")

            if not final_mp4.exists() or final_mp4.stat().st_size == 0:
                raise RuntimeError("Rendered file was not created or is empty.")

            file_size = final_mp4.stat().st_size
            logger.info(f"Successfully rendered {final_mp4.name} ({file_size / (1024*1024):.2f} MB)")

            return RenderedClip(
                clip_id=clip_id,
                file_path=str(final_mp4.resolve()),
                file_size_bytes=file_size,
                duration=candidate.duration,
                start_time=candidate.start_time,
                end_time=candidate.end_time,
                title=candidate.label,
                transcript=candidate.transcript_snippet,
                composite_score=candidate.composite_score,
            )

        finally:
            # Clean up intermediate temporary files
            if raw_segment_mp4.exists():
                raw_segment_mp4.unlink(missing_ok=True)
            if ass_path.exists():
                ass_path.unlink(missing_ok=True)
