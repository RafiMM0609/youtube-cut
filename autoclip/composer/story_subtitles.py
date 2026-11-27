"""Generates multi-style 1080x1920 ASS subtitles for Next-Gen StoryTimeline."""

from pathlib import Path
from typing import List

from autoclip.processor.subtitle_styler import SubtitleStyler
from autoclip.story.models import StoryTimeline, VisualKind
from autoclip.templates.palette import STORY_INK, STORY_PAPER, STORY_YELLOW, ass_color


class StorySubtitleGenerator:
    """Produces chunked TikTok-style StoryVO and optional HookBadge ASS subtitles."""

    @staticmethod
    def _escape_ass_text(text: str) -> str:
        """Escapes ASS override characters and normalizes whitespace."""
        cleaned = " ".join(text.split())
        return cleaned.replace("\\", "/").replace("{", "(").replace("}", ")")

    @staticmethod
    def _chunk_words(text: str, min_words: int = 3, max_words: int = 5) -> List[str]:
        """Splits narration into balanced 3-5 word chunks for punchy mobile readability."""
        words = text.split()
        if not words:
            return []
        if len(words) <= max_words:
            return [" ".join(words)]

        chunk_size = 4
        chunks = [words[i : i + chunk_size] for i in range(0, len(words), chunk_size)]

        # Rebalance a short trailing fragment (< min_words) with the preceding chunk.
        if len(chunks) >= 2 and len(chunks[-1]) < min_words:
            combined = chunks[-2] + chunks[-1]
            if len(combined) <= max_words:
                chunks[-2] = combined
                chunks.pop()
            else:
                split_at = len(combined) - min_words
                chunks[-2] = combined[:split_at]
                chunks[-1] = combined[split_at:]

        return [" ".join(chunk) for chunk in chunks]

    @classmethod
    def generate_story_ass(
        cls,
        timeline: StoryTimeline,
        output_path: Path,
        include_hook_badge: bool = False,
    ) -> Path:
        """Builds a 1080x1920 multi-style ASS subtitle file from a timed StoryTimeline."""
        header = f"""[Script Info]
Title: AutoClip Story Subtitles
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: StoryVO,Arial,54,{ass_color(STORY_YELLOW)},{ass_color(STORY_PAPER)},{ass_color(STORY_INK)},{ass_color(STORY_INK, 128)},-1,0,0,0,100,100,0,0,1,5,2,2,48,48,290,1
Style: HookBadge,Arial,58,{ass_color(STORY_PAPER)},{ass_color(STORY_YELLOW)},{ass_color(STORY_INK)},{ass_color(STORY_INK, 153)},-1,0,0,0,100,100,0,0,1,5,2,8,56,56,340,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
        dialogue_lines: List[str] = []

        if include_hook_badge and timeline.hook_line.strip() and timeline.beats:
            first_beat = timeline.beats[0]
            hook_end = max(first_beat.start_time + 0.5, min(first_beat.end_time, first_beat.start_time + 3.5))
            t_start = SubtitleStyler._format_time(first_beat.start_time)
            t_end = SubtitleStyler._format_time(hook_end)
            safe_hook = cls._escape_ass_text(timeline.hook_line)
            dialogue_lines.append(f"Dialogue: 2,{t_start},{t_end},HookBadge,,0,0,0,,{safe_hook}")

        for beat in timeline.beats:
            narration = beat.narration.strip()
            if not narration:
                continue

            win_start = beat.start_time
            win_end = max(win_start + 0.2, beat.end_time - 0.15)
            clip = beat.video_clip if beat.visual_kind == VisualKind.VIDEO_CLIP else None
            if clip is not None and clip.pause_at is not None:
                win_start += round(clip.pause_at * 30) / 30
                hold = (beat.end_time - beat.start_time) - (clip.end_time - clip.start_time)
                win_end = win_start + max(0.2, hold - 0.15)
            win_dur = win_end - win_start

            chunks = cls._chunk_words(narration)
            if not chunks:
                continue

            step = win_dur / len(chunks)
            for idx, chunk in enumerate(chunks):
                c_start = win_start + idx * step
                c_end = win_start + (idx + 1) * step
                if idx == len(chunks) - 1:
                    c_end = win_end

                t_start = SubtitleStyler._format_time(c_start)
                t_end = SubtitleStyler._format_time(c_end)
                safe_chunk = cls._escape_ass_text(chunk)
                dialogue_lines.append(f"Dialogue: 1,{t_start},{t_end},StoryVO,,0,0,0,,{safe_chunk}")

        full_content = header + "\n".join(dialogue_lines) + ("\n" if dialogue_lines else "")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(full_content, encoding="utf-8")
        return output_path
