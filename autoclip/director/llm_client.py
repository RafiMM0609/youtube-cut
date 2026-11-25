"""Hybrid LLM REST client supporting Gemini, OpenAI-compatible endpoints, and rule-based mode."""

import json
import re
from typing import Any, Dict, Optional, Tuple

import requests

from autoclip.core.config import Settings, get_settings
from autoclip.story.models import TokenUsageCall

# Pricing per 1M tokens: (input_usd_per_1m, output_usd_per_1m)
_PRICING_PER_1M: Dict[str, Tuple[float, float]] = {
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-pro": (1.25, 10.0),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.0),
    "rule_based": (0.0, 0.0),
}

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.DOTALL)


def _strip_json_fences(raw_text: str) -> str:
    """Strip optional markdown code fences around JSON output."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = _CODE_FENCE_RE.sub("", cleaned).strip()
    return cleaned


class HybridLLMClient:
    """Thin REST client for structured JSON generation with token & cost accounting."""

    def __init__(
        self,
        provider: str = "auto",
        settings: Optional[Settings] = None,
        timeout: int = 45,
    ) -> None:
        self.settings = settings or get_settings()
        self.timeout = timeout
        self.provider = self._resolve_provider(provider)

    def _resolve_provider(self, provider: str) -> str:
        requested = (provider or "auto").strip().lower()
        if requested != "auto":
            return requested
        if self.settings.gemini_api_key:
            return "gemini"
        if self.settings.openai_api_key:
            return "openai"
        return "rule_based"

    @staticmethod
    def estimate_cost_usd(
        provider: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        cached_tokens: int = 0,
    ) -> float:
        """Estimate USD cost from token counts using model pricing table."""
        if provider == "rule_based" or model == "rule_based":
            return 0.0

        rates = _PRICING_PER_1M.get(model)
        if rates is None:
            for key, value in _PRICING_PER_1M.items():
                if key in model:
                    rates = value
                    break
        if rates is None:
            rates = (0.15, 0.60)

        input_rate, output_rate = rates
        billable_cached = max(0, min(cached_tokens, prompt_tokens))
        uncached_prompt = max(0, prompt_tokens - billable_cached)
        cost = (
            (uncached_prompt * input_rate)
            + (billable_cached * input_rate * 0.25)
            + (completion_tokens * output_rate)
        ) / 1_000_000.0
        return round(cost, 8)

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        stage: str = "writer",
        model: Optional[str] = None,
        temperature: float = 0.4,
    ) -> Tuple[Dict[str, Any], TokenUsageCall]:
        """Execute a structured JSON completion against the configured provider."""
        if self.provider == "gemini":
            return self._call_gemini(system_prompt, user_prompt, stage, model, temperature)
        if self.provider == "openai":
            return self._call_openai(system_prompt, user_prompt, stage, model, temperature)
        if self.provider == "rule_based":
            return {}, TokenUsageCall(
                stage=stage,
                provider="rule_based",
                model="rule_based",
            )
        raise ValueError(f"Unsupported LLM provider: {self.provider}")

    def _call_gemini(
        self,
        system_prompt: str,
        user_prompt: str,
        stage: str,
        model: Optional[str],
        temperature: float,
    ) -> Tuple[Dict[str, Any], TokenUsageCall]:
        api_key = self.settings.gemini_api_key
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not configured")

        model_name = model or (
            self.settings.gemini_filter_model
            if stage == "filter"
            else self.settings.gemini_writer_model
        )
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        }
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": temperature,
            },
        }

        resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()

        candidates = data.get("candidates") or []
        if not candidates:
            raise ValueError("Gemini response contained no candidates")
        parts = candidates[0].get("content", {}).get("parts") or []
        raw_text = "".join(p.get("text", "") for p in parts)
        parsed = json.loads(_strip_json_fences(raw_text))

        usage = data.get("usageMetadata") or {}
        prompt_tokens = int(usage.get("promptTokenCount", 0))
        completion_tokens = int(usage.get("candidatesTokenCount", 0))
        cached_tokens = int(usage.get("cachedContentTokenCount", 0))
        total_tokens = int(usage.get("totalTokenCount", prompt_tokens + completion_tokens))

        call = TokenUsageCall(
            stage=stage,
            provider="gemini",
            model=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_tokens=cached_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=self.estimate_cost_usd(
                "gemini", model_name, prompt_tokens, completion_tokens, cached_tokens
            ),
        )
        return parsed, call

    def _call_openai(
        self,
        system_prompt: str,
        user_prompt: str,
        stage: str,
        model: Optional[str],
        temperature: float,
    ) -> Tuple[Dict[str, Any], TokenUsageCall]:
        api_key = self.settings.openai_api_key
        if not api_key:
            raise ValueError("OPENAI_API_KEY is not configured")

        model_name = model or (
            self.settings.openai_filter_model
            if stage == "filter"
            else self.settings.openai_writer_model
        )
        url = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        payload = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
            "temperature": temperature,
        }

        resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()

        choices = data.get("choices") or []
        if not choices:
            raise ValueError("OpenAI response contained no choices")
        raw_text = choices[0].get("message", {}).get("content", "")
        parsed = json.loads(_strip_json_fences(raw_text))

        usage = data.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens", 0))
        completion_tokens = int(usage.get("completion_tokens", 0))
        details = usage.get("prompt_tokens_details") or {}
        cached_tokens = int(details.get("cached_tokens", 0))
        total_tokens = int(usage.get("total_tokens", prompt_tokens + completion_tokens))

        call = TokenUsageCall(
            stage=stage,
            provider="openai",
            model=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_tokens=cached_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=self.estimate_cost_usd(
                "openai", model_name, prompt_tokens, completion_tokens, cached_tokens
            ),
        )
        return parsed, call
