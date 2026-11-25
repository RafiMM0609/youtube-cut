"""Signal processing algorithms for heatmap smoothing and peak detection."""

from typing import List


def moving_average(values: List[float], window_size: int = 3) -> List[float]:
    """Applies centered moving average smoothing to 1D curve.

    Args:
        values: Raw floating point intensity series.
        window_size: Odd integer size for smoothing window.

    Returns:
        Smoothed series with preserved boundary values.
    """
    if not values or len(values) < window_size:
        return list(values)

    half = window_size // 2
    smoothed = []
    n = len(values)

    for i in range(n):
        start = max(0, i - half)
        end = min(n, i + half + 1)
        sub = values[start:end]
        smoothed.append(sum(sub) / len(sub))

    return smoothed


def find_peaks(
    values: List[float],
    min_prominence: float = 0.05,
    min_distance: int = 2,
    threshold: float = 0.15
) -> List[int]:
    """Finds local maxima (peaks) in a smoothed 1D signal.

    Args:
        values: Smoothed intensity series.
        min_prominence: Minimum elevation required above local valleys.
        min_distance: Minimum index steps between adjacent accepted peaks.
        threshold: Absolute minimum intensity value to be considered a peak.

    Returns:
        List of indices corresponding to identified peaks, sorted by intensity descending.
    """
    if len(values) < 3:
        return []

    candidate_indices = []
    n = len(values)

    # 1. Identify local maxima
    for i in range(1, n - 1):
        v = values[i]
        if v < threshold:
            continue
        # Check if strictly higher than at least one neighbor and >= both
        if v >= values[i - 1] and v >= values[i + 1] and (v > values[i - 1] or v > values[i + 1]):
            # Calculate simple prominence: compare to lowest point within local neighborhood
            left_window = values[max(0, i - 10):i]
            right_window = values[i + 1:min(n, i + 11)]
            left_min = min(left_window) if left_window else 0.0
            right_min = min(right_window) if right_window else 0.0
            prominence = v - max(left_min, right_min)

            if prominence >= min_prominence:
                candidate_indices.append((i, v, prominence))

    if not candidate_indices:
        # Fallback: if no prominent peak found, pick top global values above threshold
        ranked = sorted(enumerate(values), key=lambda x: x[1], reverse=True)
        return [idx for idx, val in ranked[:3] if val >= threshold]

    # Sort candidates by peak value descending
    candidate_indices.sort(key=lambda x: x[1], reverse=True)

    # 2. Enforce minimum distance between peaks
    selected_indices: List[int] = []
    for idx, val, prom in candidate_indices:
        too_close = any(abs(idx - chosen) < min_distance for chosen in selected_indices)
        if not too_close:
            selected_indices.append(idx)

    return selected_indices


def calculate_time_scaled_params(
    video_duration: float,
    bucket_count: int,
    dynamic_range: float = 1.0,
    target_smoothing_seconds: float = 12.0,
    target_min_distance_seconds: float = 10.0,
    prominence_ratio: float = 0.15,
    min_threshold: float = 0.10,
) -> dict:
    """Calculates index-based signal processing parameters scaled to video duration.

    Converts second-based targets into index parameters:
    - window_size: odd integer spanning ~target_smoothing_seconds (effective span ~ ±5-8s)
    - min_distance: index distance representing ~target_min_distance_seconds (~10s)
    - min_prominence: scaled relative to the curve's own dynamic range
    - threshold: absolute minimum threshold

    Args:
        video_duration: Video length in seconds.
        bucket_count: Number of buckets in the heatmap.
        dynamic_range: Dynamic range (max - min) of the signal.
        target_smoothing_seconds: Target smoothing window in seconds.
        target_min_distance_seconds: Target minimum temporal separation in seconds.
        prominence_ratio: Minimum prominence ratio relative to dynamic range.
        min_threshold: Absolute minimum intensity threshold.

    Returns:
        Dict with keys: 'window_size', 'min_distance', 'min_prominence', 'threshold'.
    """
    if bucket_count <= 0 or video_duration <= 0:
        return {
            "window_size": 3,
            "min_distance": 2,
            "min_prominence": 0.04,
            "threshold": min_threshold,
        }

    bucket_sec = video_duration / bucket_count

    # Calculate odd window_size
    raw_w = max(1, int(round(target_smoothing_seconds / bucket_sec)))
    if raw_w % 2 == 0:
        raw_w = raw_w - 1 if raw_w > 1 else raw_w + 1
    window_size = min(raw_w, bucket_count if bucket_count % 2 != 0 else max(1, bucket_count - 1))
    window_size = max(1, window_size)

    min_distance = max(1, int(round(target_min_distance_seconds / bucket_sec)))
    min_prominence = max(0.02, dynamic_range * prominence_ratio)

    return {
        "window_size": window_size,
        "min_distance": min_distance,
        "min_prominence": round(min_prominence, 4),
        "threshold": min_threshold,
    }
