"""Heatmap informativeness analysis.

Edited gameplay is already trimmed before upload, so YouTube's replay curve is
often flat and uniform. Peak-picking a flat curve returns arbitrary buckets that
nonetheless pass every downstream check, which surfaces as "it cut a different
section". This module decides whether a curve carries real signal before the
scoring engine trusts its peaks.
"""

from dataclasses import dataclass, field
from typing import List, Sequence

from autoclip.core.models import HeatmapPoint


@dataclass(frozen=True)
class HeatmapVerdict:
    """Outcome of a heatmap informativeness check, with the metrics behind it."""

    is_flat: bool
    dynamic_range: float
    best_prominence_ratio: float
    bucket_seconds: float
    bucket_count: int
    reasons: List[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        """Serialisable form, for debug signal dumps."""
        return {
            "is_flat": self.is_flat,
            "dynamic_range": round(self.dynamic_range, 4),
            "best_prominence_ratio": round(self.best_prominence_ratio, 4),
            "bucket_seconds": round(self.bucket_seconds, 2),
            "bucket_count": self.bucket_count,
            "reasons": list(self.reasons),
        }


class HeatmapAnalyzer:
    """Classifies a replay curve as informative or flat."""

    #: A curve needs at least this many buckets for its shape to mean anything.
    MIN_USABLE_BUCKETS: int = 5

    @staticmethod
    def _prominence(values: Sequence[float], index: int) -> float:
        """Local prominence of ``index`` against its immediate valleys."""
        left_min = min(values[:index]) if index > 0 else values[index]
        right_min = min(values[index + 1:]) if index < len(values) - 1 else values[index]
        return values[index] - max(left_min, right_min)

    @classmethod
    def analyze(
        cls,
        heatmap: List[HeatmapPoint],
        video_duration: float = 0.0,
        min_dynamic_range: float = 0.25,
        min_prominence_ratio: float = 0.20,
    ) -> HeatmapVerdict:
        """Decides whether the heatmap is flat.

        Args:
            heatmap: Chronological heatmap buckets.
            video_duration: Total video length, used to report bucket width.
            min_dynamic_range: Below this max-min spread the curve is flat.
            min_prominence_ratio: Best peak prominence relative to dynamic range
                must reach this, otherwise no peak stands out.

        Returns:
            HeatmapVerdict describing the curve.
        """
        values = [p.value for p in heatmap]
        bucket_seconds = 0.0
        if heatmap:
            bucket_seconds = sum(p.end_time - p.start_time for p in heatmap) / len(heatmap)
        elif video_duration > 0:
            bucket_seconds = video_duration / 100.0

        if len(values) < cls.MIN_USABLE_BUCKETS:
            return HeatmapVerdict(
                is_flat=True,
                dynamic_range=0.0,
                best_prominence_ratio=0.0,
                bucket_seconds=bucket_seconds,
                bucket_count=len(values),
                reasons=[f"too few buckets ({len(values)} < {cls.MIN_USABLE_BUCKETS})"],
            )

        dynamic_range = max(values) - min(values)
        best_peak = max(range(len(values)), key=lambda i: values[i])
        prominence = cls._prominence(values, best_peak)
        prominence_ratio = prominence / dynamic_range if dynamic_range > 0 else 0.0

        reasons: List[str] = []
        if dynamic_range < min_dynamic_range:
            reasons.append(
                f"dynamic range {dynamic_range:.3f} < {min_dynamic_range:.2f}"
            )
        if prominence_ratio < min_prominence_ratio:
            reasons.append(
                f"best prominence ratio {prominence_ratio:.3f} < {min_prominence_ratio:.2f}"
            )

        return HeatmapVerdict(
            is_flat=bool(reasons),
            dynamic_range=dynamic_range,
            best_prominence_ratio=prominence_ratio,
            bucket_seconds=bucket_seconds,
            bucket_count=len(values),
            reasons=reasons,
        )
