"""Deduplication and non-maximum suppression for highlight candidates."""

import logging
from typing import List
from autoclip.core.models import HighlightCandidate

logger = logging.getLogger(__name__)


def suppress_overlapping_candidates(
    candidates: List[HighlightCandidate],
    target_count: int = 3,
    max_overlap_seconds: float = 5.0,
    min_separation_seconds: float = 90.0,
) -> List[HighlightCandidate]:
    """Filters ranked candidates to ensure clips do not cluster or overlap significantly.

    Applies non-maximum suppression with temporal separation:
    1. Enforces max_overlap_seconds (adjacent temporal overlap).
    2. Enforces min_separation_seconds so output clips span distinct moments.
    3. If fewer than target_count candidates survive, progressively relaxes
       min_separation down to 0 to prevent silent under-delivery.

    Args:
        candidates: List of candidates pre-sorted by composite score descending.
        target_count: Maximum number of distinct highlights to return.
        max_overlap_seconds: Maximum tolerable temporal overlap between highlights.
        min_separation_seconds: Preferred minimum distance between clip start times.

    Returns:
        List of non-overlapping, high-scoring HighlightCandidate objects.
    """
    if not candidates or target_count <= 0:
        return []

    # Progressive relaxation steps: e.g. [90.0, 45.0, 22.5, 0.0]
    separation_steps = [min_separation_seconds]
    curr = min_separation_seconds
    while curr > 15.0:
        curr /= 2.0
        separation_steps.append(round(curr, 1))
    if 0.0 not in separation_steps:
        separation_steps.append(0.0)

    for sep in separation_steps:
        selected: List[HighlightCandidate] = []
        for cand in candidates:
            overlaps = False
            for chosen in selected:
                # 1. Temporal overlap check
                overlap_start = max(cand.start_time, chosen.start_time)
                overlap_end = min(cand.end_time, chosen.end_time)
                if (overlap_end - overlap_start) > max_overlap_seconds:
                    overlaps = True
                    break
                # 2. Separation check
                if sep > 0:
                    distance = abs(cand.start_time - chosen.start_time)
                    if distance < sep:
                        overlaps = True
                        break

            if not overlaps:
                selected.append(cand)
                if len(selected) >= target_count:
                    break

        if len(selected) >= target_count or sep == 0.0:
            if sep < min_separation_seconds:
                logger.info(
                    "Relaxed candidate min_separation from %.1fs to %.1fs to satisfy target_count=%d (yielded %d)",
                    min_separation_seconds, sep, target_count, len(selected),
                )
            return selected

    return selected
