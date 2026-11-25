"""Local audio excitement analysis using FFmpeg RMS and silence detection."""

import re
import logging
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

from autoclip.core.models import (
    AudioSample,
    SilenceInterval,
    AudioAnalysisResult,
)
from autoclip.engine.signal_processing import find_peaks

logger = logging.getLogger(__name__)


class AudioExcitementAnalyzer:
    """Analyzes audio loudness and transition dynamics to locate exciting moments.

    Extracts RMS levels and silence gaps in a single local FFmpeg pass without
    cloud APIs or heavy ML frameworks. Emits:
    - rms_norm: normalized loudness envelope [0.0 - 1.0] (sustained action)
    - rms_delta: positive first difference of rms_norm (onset of loud events)
    - silence_intervals: dead air and anticipation pauses before payoffs
    """

    PTS_TIME_RE = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")
    RMS_LEVEL_RE = re.compile(r"lavfi\.astats\.Overall\.RMS_level=(-?[0-9]+(?:\.[0-9]+)?|-?inf)", re.IGNORECASE)
    SILENCE_START_RE = re.compile(r"silence_start:\s*(-?[0-9]+(?:\.[0-9]+)?)")
    SILENCE_END_RE = re.compile(
        r"silence_end:\s*(-?[0-9]+(?:\.[0-9]+)?)\s*\|\s*silence_duration:\s*(-?[0-9]+(?:\.[0-9]+)?)"
    )

    def analyze_file(self, audio_path: Path) -> AudioAnalysisResult:
        """Runs single-pass FFmpeg analysis over an audio file.

        Args:
            audio_path: Path to input audio file (m4a, mp3, wav, mp4, etc.).

        Returns:
            AudioAnalysisResult model with extracted samples and metrics.
        """
        if not audio_path.exists():
            logger.warning("Audio file does not exist: %s", audio_path)
            return AudioAnalysisResult(is_available=False)

        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(audio_path.resolve()),
            "-af",
            (
                "aresample=16000,highpass=f=80,"
                "asetnsamples=n=8000:p=0,"
                "astats=metadata=1:reset=1,"
                "ametadata=print:key=lavfi.astats.Overall.RMS_level,"
                "silencedetect=noise=-35dB:d=0.8"
            ),
            "-f",
            "null",
            "-",
        ]

        logger.debug("Executing audio excitement analysis: %s", " ".join(cmd))
        try:
            result = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
        except Exception as e:
            logger.warning("FFmpeg audio analysis execution failed: %s", e)
            return AudioAnalysisResult(is_available=False)

        combined_output = (result.stderr or "") + "\n" + (result.stdout or "")
        return self.parse_ffmpeg_output(combined_output)

    def parse_ffmpeg_output(self, output_text: str) -> AudioAnalysisResult:
        """Parses FFmpeg stdout/stderr metadata output.

        Args:
            output_text: Raw console output from FFmpeg run.

        Returns:
            AudioAnalysisResult populated with normalized samples and silence gaps.
        """
        current_pts_time: Optional[float] = None
        raw_samples: List[Tuple[float, float]] = []
        silence_intervals: List[SilenceInterval] = []
        current_silence_start: Optional[float] = None

        for line in output_text.splitlines():
            # Check silence start
            m_sstart = self.SILENCE_START_RE.search(line)
            if m_sstart:
                current_silence_start = float(m_sstart.group(1))
                continue

            # Check silence end
            m_send = self.SILENCE_END_RE.search(line)
            if m_send:
                end_t = float(m_send.group(1))
                dur = float(m_send.group(2))
                start_t = current_silence_start if current_silence_start is not None else max(0.0, end_t - dur)
                silence_intervals.append(SilenceInterval(start_time=start_t, end_time=end_t, duration=dur))
                current_silence_start = None
                continue

            # Check pts_time
            m_pts = self.PTS_TIME_RE.search(line)
            if m_pts:
                current_pts_time = float(m_pts.group(1))
                continue

            # Check RMS level
            m_rms = self.RMS_LEVEL_RE.search(line)
            if m_rms and current_pts_time is not None:
                val_str = m_rms.group(1).lower()
                if "inf" in val_str:
                    val = -90.0
                else:
                    val = max(-90.0, float(val_str))
                raw_samples.append((current_pts_time, val))
                current_pts_time = None

        if not raw_samples:
            return AudioAnalysisResult(is_available=False)

        # Sort chronologically by timestamp
        raw_samples.sort(key=lambda s: s[0])

        dbs = [s[1] for s in raw_samples]
        min_db = min(dbs)
        max_db = max(dbs)
        db_range = max_db - min_db

        samples: List[AudioSample] = []
        prev_norm = 0.0

        for i, (t, db) in enumerate(raw_samples):
            if db_range > 0.001:
                norm = max(0.0, min(1.0, (db - min_db) / db_range))
            else:
                norm = 0.5

            if i == 0:
                delta = 0.0
            else:
                delta = max(0.0, norm - prev_norm)

            samples.append(
                AudioSample(
                    timestamp=round(t, 3),
                    rms_db=round(db, 3),
                    rms_norm=round(norm, 4),
                    rms_delta=round(delta, 4),
                )
            )
            prev_norm = norm

        mean_norm = sum(s.rms_norm for s in samples) / len(samples) if samples else 0.0

        return AudioAnalysisResult(
            samples=samples,
            silence_intervals=silence_intervals,
            mean_rms_norm=round(mean_norm, 4),
            is_available=True,
        )

    def score_window(
        self,
        start_time: float,
        end_time: float,
        analysis: AudioAnalysisResult,
    ) -> float:
        """Calculates audio excitement score (0.0 - 1.0) for a given time window.

        Combines:
        - Sustained loudness (rms_norm average): 50%
        - Peak loudness onset (max rms_delta): 40%
        - Dramatic pause bonus (silence preceding highlight): 10%
        """
        if not analysis or not analysis.is_available or not analysis.samples:
            return 0.20

        window_samples = [
            s for s in analysis.samples
            if start_time <= s.timestamp <= end_time
        ]
        if not window_samples:
            return 0.20

        # 1. Sustained action
        sustained = sum(s.rms_norm for s in window_samples) / len(window_samples)

        # 2. Loudness onset (explosive reaction / scream)
        max_delta = max(s.rms_delta for s in window_samples)

        # 3. Anticipation pause bonus (silence ending just before or early in the window)
        silence_bonus = 0.0
        for si in analysis.silence_intervals:
            if abs(si.end_time - start_time) <= 2.0 or (start_time <= si.end_time <= start_time + 4.0):
                silence_bonus = 0.10
                break

        score = (0.50 * sustained) + (0.40 * max_delta) + silence_bonus
        return round(min(1.0, max(0.0, score)), 3)

    def find_audio_peaks(
        self,
        analysis: AudioAnalysisResult,
        min_distance_seconds: float = 15.0,
        min_prominence: float = 0.15,
        threshold: float = 0.35,
    ) -> List[float]:
        """Identifies excitation peak timestamps from the audio curve."""
        if not analysis or not analysis.is_available or not analysis.samples:
            return []

        # Blended excitement metric: sustained energy + onset kick
        values = [(0.50 * s.rms_norm) + (0.50 * s.rms_delta) for s in analysis.samples]
        if len(values) < 3:
            return []

        sample_step = (
            analysis.samples[1].timestamp - analysis.samples[0].timestamp
            if len(analysis.samples) > 1
            else 0.5
        )
        if sample_step <= 0:
            sample_step = 0.5

        min_dist_samples = max(2, int(round(min_distance_seconds / sample_step)))
        peak_indices = find_peaks(
            values,
            min_prominence=min_prominence,
            min_distance=min_dist_samples,
            threshold=threshold,
        )

        return [analysis.samples[i].timestamp for i in peak_indices if i < len(analysis.samples)]
