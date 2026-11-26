"""Generates modern, stylized ASS (Advanced SubStation Alpha) subtitles."""

from pathlib import Path
from typing import List
from autoclip.core.models import SubtitleSegment
from autoclip.templates.palette import STORY_CORAL, STORY_INK, STORY_YELLOW, ass_color


class SubtitleStyler:
    """Produces TikTok / Shorts high-impact stylized ASS subtitle files."""

    @staticmethod
    def _format_time(seconds: float) -> str:
        """Converts seconds into ASS timestamp format: H:MM:SS.cs"""
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        centisecs = int(round((seconds - int(seconds)) * 100))
        if centisecs >= 100:
            centisecs = 99
        return f"{hours}:{minutes:02d}:{secs:02d}.{centisecs:02d}"

    @classmethod
    def generate_ass(
        cls,
        subtitles: List[SubtitleSegment],
        clip_start: float,
        clip_end: float,
        output_path: Path,
        font_name: str = "Arial",
        font_size: int = 24,
    ) -> Path:
        """Builds an ASS subtitle file with relative timestamps and TikTok-style aesthetics."""
        relevant_subs = [
            s for s in subtitles
            if s.end_time > clip_start and s.start_time < clip_end
        ]

        # ASS Header with high-contrast, centered bold styling
        header = f"""[Script Info]
Title: AutoClip Stylized Captions
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: TikTokDefault,{font_name},{font_size * 2},{ass_color(STORY_YELLOW)},{ass_color(STORY_CORAL)},{ass_color(STORY_INK)},{ass_color(STORY_INK, 128)},-1,0,0,0,100,100,0,0,1,5,2,2,40,40,280,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
        dialogue_lines = []
        for s in relevant_subs:
            # Shift timestamps relative to clip start (00:00.00)
            rel_start = max(0.0, s.start_time - clip_start)
            rel_end = min(clip_end - clip_start, s.end_time - clip_start)

            if rel_end <= rel_start:
                continue

            t_start = cls._format_time(rel_start)
            t_end = cls._format_time(rel_end)
            clean_text = s.text.replace("\n", " ").strip()

            line = f"Dialogue: 0,{t_start},{t_end},TikTokDefault,,0,0,0,,{clean_text}"
            dialogue_lines.append(line)

        full_content = header + "\n".join(dialogue_lines) + "\n"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(full_content, encoding="utf-8")
        return output_path
