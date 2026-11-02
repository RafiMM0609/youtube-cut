"""Deduplication and non-maximum suppression for highlight candidates."""

from typing import List
from autoclip.core.models import HighlightCandidate


def suppress_overlapping_candidates(
    candidates: List[HighlightCandidate],
    target_count: int = 3,
    max_overlap_seconds: float = 5.0,
) -> List[HighlightCandidate]:
    """Filters ranked candidates to ensure no two clips overlap significantly.

    Args:
        candidates: List of candidates pre-sorted by composite score descending.
        target_count: Maximum number of distinct highlights to return.
        max_overlap_seconds: Maximum tolerable temporal overlap between highlights.

    Returns:
        List of non-overlapping, high-scoring HighlightCandidate objects.
    """
    selected: List[HighlightCandidate] = []

    for cand in candidates:
        overlaps = False
        for chosen in selected:
            overlap_start = max(cand.start_time, chosen.start_time)
            overlap_end = min(cand.end_time, chosen.end_time)
            if (overlap_end - overlap_start) > max_overlap_seconds:
                overlaps = True
                break

        if not overlaps:
            selected.append(cand)
            if len(selected) >= target_count:
                break

    return selected
