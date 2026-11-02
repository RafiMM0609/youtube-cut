"""Engagement hook detector analyzing linguistic buzzwords and curiosity triggers."""

from typing import Set


class HookDetector:
    """Detects curiosity hooks, emotional exclamations, and high-impact buzzwords."""

    # High-engagement Indonesian and English hook words commonly present in viral highlights
    DEFAULT_HOOK_KEYWORDS: Set[str] = {
        # Indonesian emotional & curiosity triggers
        "gila", "ngakak", "parah", "kaget", "anjir", "rahasia", "ternyata", "tips", "trik",
        "kacau", "kenapa", "gimana", "lucu", "seram", "horor", "viral", "sumpah", "bocoran",
        "penting", "rugi", "bahaya", "mantap", "hebat", "dijamin",
        # English viral & hook triggers
        "insane", "crazy", "shocking", "secret", "never", "truth", "unbelievable", "omg", "best",
        "warning", "exposed", "hidden", "proven", "hack", "mistake",
    }

    def __init__(self, custom_keywords: Set[str] | None = None):
        self.keywords = custom_keywords or self.DEFAULT_HOOK_KEYWORDS

    def score_transcript(self, snippet: str) -> float:
        """Calculates a normalized engagement score (0.0 - 1.0) for a transcript hook.

        Evaluates buzzword frequency, question mark intrigue, and exclamations.
        """
        if not snippet:
            return 0.20

        tokens = snippet.lower().split()
        match_count = sum(1 for t in tokens if t in self.keywords)
        has_question = "?" in snippet
        has_exclamation = "!" in snippet

        score = 0.20 + (match_count * 0.15)
        if has_question:
            score += 0.15
        if has_exclamation:
            score += 0.10

        return min(1.0, score)
