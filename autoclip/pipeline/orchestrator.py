"""Pipeline orchestrator for automated analysis and batch rendering."""

import uuid
import logging
from datetime import datetime, timezone
from typing import Optional, List, Dict, Callable

from autoclip.core.models import (
    ClipJob,
    JobStatus,
    VideoMetadata,
    HighlightCandidate,
    RenderedClip,
    ClipperConfig,
)
from autoclip.extractors.youtube import YouTubeExtractor
from autoclip.engine.scoring import ScoringEngine
from autoclip.processor.video_editor import VideoEditor

logger = logging.getLogger(__name__)


class PipelineOrchestrator:
    """Enterprise coordinator managing jobs, analysis, and rendering lifecycle."""

    def __init__(
        self,
        extractor: Optional[YouTubeExtractor] = None,
        scoring_engine: Optional[ScoringEngine] = None,
        editor: Optional[VideoEditor] = None,
    ):
        self.extractor = extractor or YouTubeExtractor()
        self.scoring_engine = scoring_engine or ScoringEngine()
        self.editor = editor or VideoEditor()
        self._jobs: Dict[str, ClipJob] = {}

    def get_job(self, job_id: str) -> Optional[ClipJob]:
        """Retrieves an existing job by ID."""
        return self._jobs.get(job_id)

    def analyze(self, video_url: str, config: Optional[ClipperConfig] = None) -> ClipJob:
        """Runs fast metadata extraction and scoring without rendering video files."""
        cfg = config or ClipperConfig()
        job_id = f"job_{uuid.uuid4().hex[:10]}"
        now_str = datetime.now(timezone.utc).isoformat()

        job = ClipJob(
            job_id=job_id,
            video_url=video_url,
            status=JobStatus.EXTRACTING,
            stage_message="Extracting YouTube signals (heatmap, subtitles, comments)...",
            created_at=now_str,
        )
        self._jobs[job_id] = job

        try:
            # 1. Extraction
            metadata = self.extractor.extract(
                video_url,
                preferred_lang=cfg.subtitle_language,
                extract_audio=cfg.enable_audio_analysis,
            )
            job.metadata = metadata
            job.status = JobStatus.ANALYZING
            job.stage_message = "Running multi-signal scoring algorithm..."
            job.progress = 0.50

            # 2. Highlight Detection
            candidates = self.scoring_engine.detect_highlights(
                metadata=metadata,
                target_count=cfg.top_clips_count,
                min_duration=cfg.min_clip_duration,
                max_duration=cfg.max_clip_duration,
            )
            job.candidates = candidates
            job.status = JobStatus.COMPLETED
            job.stage_message = f"Found {len(candidates)} highlight candidates."
            job.progress = 1.0
            job.completed_at = datetime.now(timezone.utc).isoformat()

        except Exception as e:
            logger.exception("Error during analysis pipeline")
            job.status = JobStatus.FAILED
            job.error = str(e)
            job.stage_message = f"Failed: {e}"

        return job

    def run_pipeline(
        self,
        video_url: str,
        config: Optional[ClipperConfig] = None,
        selected_candidate_ids: Optional[List[str]] = None,
        progress_callback: Optional[Callable[[float, str], None]] = None,
    ) -> ClipJob:
        """Full end-to-end pipeline: Analyze + Render final video clips."""
        cfg = config or ClipperConfig()
        job_id = f"job_{uuid.uuid4().hex[:10]}"
        now_str = datetime.now(timezone.utc).isoformat()

        job = ClipJob(
            job_id=job_id,
            video_url=video_url,
            status=JobStatus.EXTRACTING,
            stage_message="Extracting metadata & signals...",
            created_at=now_str,
        )
        self._jobs[job_id] = job

        def update_progress(prog: float, msg: str):
            job.progress = prog
            job.stage_message = msg
            if progress_callback:
                progress_callback(prog, msg)

        try:
            update_progress(0.15, "Extracting YouTube heatmap, audio, and transcripts...")
            metadata = self.extractor.extract(
                video_url,
                preferred_lang=cfg.subtitle_language,
                extract_audio=cfg.enable_audio_analysis,
            )
            job.metadata = metadata

            update_progress(0.40, "Scoring and detecting highlights...")
            candidates = self.scoring_engine.detect_highlights(
                metadata=metadata,
                target_count=cfg.top_clips_count,
                min_duration=cfg.min_clip_duration,
                max_duration=cfg.max_clip_duration,
            )
            job.candidates = candidates

            # Filter candidates if specific IDs requested
            targets = candidates
            if selected_candidate_ids:
                targets = [c for c in candidates if c.id in selected_candidate_ids]

            if not targets:
                update_progress(1.0, "No valid highlights found to render.")
                job.status = JobStatus.COMPLETED
                job.completed_at = datetime.now(timezone.utc).isoformat()
                return job

            # Render clips
            job.status = JobStatus.RENDERING
            rendered_clips: List[RenderedClip] = []
            total_targets = len(targets)

            for idx, cand in enumerate(targets, start=1):
                base_prog = 0.50 + ((idx - 1) / total_targets * 0.45)
                update_progress(base_prog, f"Rendering clip {idx}/{total_targets}: {cand.label}...")

                clip = self.editor.render_clip(
                    video_url=video_url,
                    candidate=cand,
                    config=cfg,
                    subtitles=metadata.subtitles,
                    clip_index=idx,
                )
                rendered_clips.append(clip)

            job.rendered_clips = rendered_clips
            job.status = JobStatus.COMPLETED
            job.completed_at = datetime.now(timezone.utc).isoformat()
            update_progress(1.0, f"Successfully rendered {len(rendered_clips)} clips!")

        except Exception as e:
            logger.exception("Error during execution pipeline")
            job.status = JobStatus.FAILED
            job.error = str(e)
            job.stage_message = f"Failed: {e}"

        return job
