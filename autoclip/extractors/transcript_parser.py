"""Transcript and caption parser supporting WebVTT, SRT, and YouTube JSON3."""

import re
import html
from typing import List, Dict, Any
from autoclip.core.models import SubtitleSegment


class TranscriptParser:
    """Robust parser for video transcripts and timed captions."""

    @staticmethod
    def parse_json3(json3_data: Dict[str, Any]) -> List[SubtitleSegment]:
        """Parses YouTube's native JSON3 timed text format."""
        segments: List[SubtitleSegment] = []
        events = json3_data.get("events", [])

        for event in events:
            # Events with 'segs' have text
            if "segs" not in event:
                continue

            start_ms = event.get("tStartMs", 0)
            duration_ms = event.get("dDurationMs", 0)
            start_sec = start_ms / 1000.0
            end_sec = (start_ms + duration_ms) / 1000.0

            raw_text = "".join(seg.get("utf8", "") for seg in event.get("segs", []))
            cleaned_text = html.unescape(raw_text).strip()

            if cleaned_text and cleaned_text != "\n":
                segments.append(
                    SubtitleSegment(
                        start_time=start_sec,
                        end_time=end_sec,
                        text=cleaned_text
                    )
                )

        return segments

    @staticmethod
    def parse_vtt(vtt_content: str) -> List[SubtitleSegment]:
        """Parses WebVTT format subtitles into structured segments."""
        segments: List[SubtitleSegment] = []
        lines = vtt_content.splitlines()

        # Regex for WebVTT timestamp: 00:01:20.000 --> 00:01:23.500
        time_regex = re.compile(
            r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[\.,](\d{3})\s*-->\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[\.,](\d{3})"
        )

        i = 0
        n = len(lines)
        while i < n:
            line = lines[i].strip()
            match = time_regex.search(line)
            if match:
                # Calculate start seconds
                sh, sm, ss, sms = match.group(1), match.group(2), match.group(3), match.group(4)
                start_sec = (int(sh or 0) * 3600) + (int(sm) * 60) + int(ss) + (int(sms) / 1000.0)

                # Calculate end seconds
                eh, em, es, ems = match.group(5), match.group(6), match.group(7), match.group(8)
                end_sec = (int(eh or 0) * 3600) + (int(em) * 60) + int(es) + (int(ems) / 1000.0)

                i += 1
                text_lines = []
                while i < n and lines[i].strip() and not time_regex.search(lines[i]):
                    clean = re.sub(r"<[^>]+>", "", lines[i].strip())
                    clean = html.unescape(clean)
                    if clean:
                        text_lines.append(clean)
                    i += 1

                full_text = " ".join(text_lines).strip()
                if full_text:
                    segments.append(
                        SubtitleSegment(
                            start_time=round(start_sec, 3),
                            end_time=round(end_sec, 3),
                            text=full_text
                        )
                    )
            else:
                i += 1

        return segments

    @staticmethod
    def parse_srt(srt_content: str) -> List[SubtitleSegment]:
        """Parses SubRip (SRT) format subtitles."""
        return TranscriptParser.parse_vtt(srt_content)
