"""Subtitle and caption resolution engine with strict Indonesian & English priority."""

import logging
from typing import Optional, List, Dict, Any, Tuple
import requests

from autoclip.core.config import get_settings
from autoclip.core.models import SubtitleSegment
from autoclip.extractors.transcript_parser import TranscriptParser

logger = logging.getLogger(__name__)


class SubtitleExtractor:
    """Manages discovery, language fallback, and stream parsing of video captions."""

    def __init__(self):
        self.settings = get_settings()

    def extract(
        self, info: Dict[str, Any], preferred_lang: Optional[str] = None
    ) -> Tuple[List[SubtitleSegment], Optional[str]]:
        """Fetches and parses subtitles with strict market-oriented priority:

        1. Preferred language (default: Indonesian 'id' / 'id-orig')
        2. Automatic fallback to English ('en' / 'en-orig')
        3. If neither is available, returns empty (no subtitles burned).

        Returns:
            Tuple of (list_of_segments, human_readable_language_label)
        """
        subs_dict = info.get("subtitles") or {}
        auto_subs_dict = info.get("automatic_captions") or {}

        if not subs_dict and not auto_subs_dict:
            return [], None

        pref = (preferred_lang or self.settings.default_sub_lang).strip().lower()

        # Collect all language keys available in manifest
        all_langs = list(dict.fromkeys(list(subs_dict.keys()) + list(auto_subs_dict.keys())))

        def match_langs(target: str) -> List[str]:
            target_clean = target.lower()
            matches: List[str] = []
            for l in all_langs:
                l_lower = l.lower()
                if l_lower == target_clean or l_lower.startswith(f"{target_clean}-") or l_lower.startswith(target_clean):
                    if l not in matches:
                        matches.append(l)
            return matches

        # Build priority search groups: strictly Indonesian (preferred) and English (fallback)
        priority_groups: List[Tuple[str, List[str]]] = []

        # 1. Preferred language (default: 'id')
        priority_groups.append((f"preferred ({pref})", match_langs(pref)))

        # 2. English fallback (if preferred is not already English)
        if pref != "en":
            priority_groups.append(("fallback_en", match_langs("en")))

        headers = {"User-Agent": self.settings.user_agent}
        seen_attempts: set[Tuple[str, str]] = set()

        for group_name, lang_list in priority_groups:
            # Check manual subtitles first (human accuracy), then automatic captions
            for source_name, source_dict in [("manual", subs_dict), ("auto", auto_subs_dict)]:
                for lang_code in lang_list:
                    attempt_key = (source_name, lang_code)
                    if attempt_key in seen_attempts:
                        continue
                    seen_attempts.add(attempt_key)

                    formats = source_dict.get(lang_code, [])
                    if not formats:
                        continue

                    json3_url = next((f.get("url") for f in formats if f.get("ext") == "json3"), None)
                    vtt_url = next((f.get("url") for f in formats if f.get("ext") == "vtt"), None)

                    segments = self._fetch_stream(
                        json3_url=json3_url,
                        vtt_url=vtt_url,
                        headers=headers,
                        timeout=self.settings.request_timeout,
                    )

                    if segments:
                        lang_label = self._format_label(lang_code, group_name, source_name)
                        logger.info(f"Resolved {len(segments)} subtitle segments: {lang_label}")
                        return segments, lang_label

        return [], None

    @staticmethod
    def _fetch_stream(
        json3_url: Optional[str],
        vtt_url: Optional[str],
        headers: Dict[str, str],
        timeout: int,
    ) -> List[SubtitleSegment]:
        """Attempts fetching and parsing json3 format, falling back to vtt."""
        try:
            if json3_url:
                resp = requests.get(json3_url, headers=headers, timeout=timeout)
                if resp.status_code == 200:
                    segments = TranscriptParser.parse_json3(resp.json())
                    if segments:
                        return segments
            if vtt_url:
                resp = requests.get(vtt_url, headers=headers, timeout=timeout)
                if resp.status_code == 200:
                    segments = TranscriptParser.parse_vtt(resp.text)
                    if segments:
                        return segments
        except Exception as e:
            logger.debug(f"Subtitle stream download failed: {e}")

        return []

    @staticmethod
    def _format_label(lang_code: str, group_name: str, source_name: str) -> str:
        """Formats human-friendly label for subtitle status."""
        code = lang_code.split("-")[0].lower()
        lang_name = "Indonesian" if code in ["id", "in"] else ("English" if code == "en" else lang_code)

        if "fallback" in group_name:
            return f"{lang_name} ({lang_code} - fallback)"
        elif source_name == "manual":
            return f"{lang_name} ({lang_code} - manual)"
        else:
            return f"{lang_name} ({lang_code})"
