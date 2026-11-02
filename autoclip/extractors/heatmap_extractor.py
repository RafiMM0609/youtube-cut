"""Heatmap extractor for parsing YouTube Most Replayed curve data."""

from typing import List, Dict, Any
from autoclip.core.models import HeatmapPoint


class HeatmapExtractor:
    """Extracts YouTube's 100-point normalized Most Replayed heatmap curve."""

    @staticmethod
    def extract(info: Dict[str, Any]) -> List[HeatmapPoint]:
        """Extracts validated HeatmapPoint objects from raw yt-dlp metadata.

        Args:
            info: Extracted yt-dlp video info dictionary.

        Returns:
            List of HeatmapPoint domain objects.
        """
        heatmap_points: List[HeatmapPoint] = []
        raw_heatmap = info.get("heatmap") or []

        for pt in raw_heatmap:
            try:
                start_time = float(pt.get("start_time", 0.0))
                end_time = float(pt.get("end_time", 0.0))
                value = float(pt.get("value", 0.0))
                heatmap_points.append(
                    HeatmapPoint(
                        start_time=start_time,
                        end_time=end_time,
                        value=value,
                    )
                )
            except (ValueError, TypeError):
                continue

        return heatmap_points
