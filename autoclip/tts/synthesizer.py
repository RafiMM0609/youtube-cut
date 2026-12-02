"""Audio-driven Voice-Over TTS synthesizer for Next-Gen AI Football Storytelling."""

import asyncio
import concurrent.futures
import logging
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional

import edge_tts
import requests

from autoclip.core.config import settings
from autoclip.story.models import StoryTimeline, VisualKind

logger = logging.getLogger(__name__)


def _run_coro_sync(coro) -> None:
    """Runs an async coroutine safely from both sync and active-event-loop contexts."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(coro)
        return

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(asyncio.run, coro).result()


class VoiceOverSynthesizer:
    """Synthesizes Indonesian/English voice-overs and computes audio-driven beat timings."""

    WORDS_PER_SECOND: float = 2.45
    MIN_SYNTHETIC_DURATION: float = 1.8
    MIN_VO_BEAT_DURATION: float = 2.2

    def __init__(
        self,
        provider: Optional[str] = None,
        voice_id: Optional[str] = None,
        rate: Optional[str] = None,
        allow_fallback: bool = True,
        openai_api_key: Optional[str] = None,
        llm_base_url: Optional[str] = None,
        openai_model: Optional[str] = None,
        openai_voice: Optional[str] = None,
    ) -> None:
        self.provider = (provider or settings.tts_provider or "auto").strip().lower()
        self.voice_id = voice_id or settings.tts_voice_id
        self.rate = rate or settings.tts_rate
        self.allow_fallback = allow_fallback
        self.openai_api_key = openai_api_key if openai_api_key is not None else (settings.openai_api_key or "")
        self.llm_base_url = (llm_base_url or settings.llm_base_url).rstrip("/")
        self.openai_model = openai_model or settings.tts_openai_model
        self.openai_voice = openai_voice or settings.tts_openai_voice

    @staticmethod
    def probe_audio_duration(audio_path: Path) -> float:
        """Reads exact audio duration in seconds using ffprobe."""
        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(audio_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        raw = result.stdout.strip()
        if not raw:
            raise RuntimeError(f"ffprobe returned empty duration for {audio_path}")
        return float(raw)

    @staticmethod
    def _normalize_audio(src_path: Path, output_path: Path) -> None:
        """Normalizes synthesized audio to 44100 Hz stereo WAV or MP3."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        ext = output_path.suffix.lower()
        codec_args = ["-c:a", "pcm_s16le"] if ext == ".wav" else ["-c:a", "libmp3lame", "-b:a", "192k"]
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src_path),
            "-ar",
            "44100",
            "-ac",
            "2",
            *codec_args,
            str(output_path),
        ]
        subprocess.run(cmd, check=True)

    async def _edge_save_async(self, text: str, raw_mp3: Path, voice: str, rate: str) -> None:
        """Invokes edge_tts.Communicate and saves raw MP3."""
        communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
        await communicate.save(str(raw_mp3))

    def _synthesize_edge(
        self,
        text: str,
        output_path: Path,
        voice: str,
        rate: str,
        max_retries: int = 3,
        retry_delay: float = 1.5,
    ) -> None:
        """Synthesizes speech using Microsoft Edge TTS with automatic retry on transient errors."""
        last_exc: Optional[Exception] = None
        for attempt in range(1, max(1, max_retries) + 1):
            try:
                with tempfile.TemporaryDirectory() as tmp_dir:
                    raw_mp3 = Path(tmp_dir) / "edge_raw.mp3"
                    _run_coro_sync(
                        self._edge_save_async(text=text, raw_mp3=raw_mp3, voice=voice, rate=rate)
                    )
                    if not raw_mp3.exists() or raw_mp3.stat().st_size == 0:
                        raise RuntimeError("edge-tts produced an empty audio file.")
                    self._normalize_audio(raw_mp3, output_path)
                    return
            except Exception as exc:
                last_exc = exc
                if attempt < max_retries:
                    logger.warning(
                        "Edge-TTS attempt %d/%d failed (%s); retrying in %.1fs...",
                        attempt,
                        max_retries,
                        exc,
                        retry_delay * attempt,
                    )
                    time.sleep(retry_delay * attempt)
        assert last_exc is not None
        raise last_exc

    def _synthesize_openai(self, text: str, output_path: Path, voice: Optional[str]) -> None:
        """Synthesizes speech using OpenAI-compatible /audio/speech endpoint."""
        if not self.openai_api_key:
            raise RuntimeError("OpenAI API key is required for 'openai' TTS provider.")

        selected_voice = voice or self.openai_voice
        resp_format = "wav" if output_path.suffix.lower() == ".wav" else "mp3"
        url = f"{self.llm_base_url}/audio/speech"
        headers = {
            "Authorization": f"Bearer {self.openai_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.openai_model,
            "input": text,
            "voice": selected_voice,
            "response_format": resp_format,
        }
        response = requests.post(url, headers=headers, json=payload, timeout=30)
        response.raise_for_status()
        if not response.content:
            raise RuntimeError("OpenAI TTS endpoint returned empty audio content.")

        with tempfile.TemporaryDirectory() as tmp_dir:
            raw_file = Path(tmp_dir) / f"openai_raw.{resp_format}"
            raw_file.write_bytes(response.content)
            self._normalize_audio(raw_file, output_path)

    def _synthesize_synthetic(self, text: str, output_path: Path) -> None:
        """Generates deterministic offline audio sized from Indonesian word count (~2.45 wps, min 1.8s)."""
        word_count = len(text.split())
        duration = max(self.MIN_SYNTHETIC_DURATION, round(word_count / self.WORDS_PER_SECOND, 2))

        output_path.parent.mkdir(parents=True, exist_ok=True)
        ext = output_path.suffix.lower()
        codec_args = ["-c:a", "pcm_s16le"] if ext == ".wav" else ["-c:a", "libmp3lame", "-b:a", "192k"]
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo",
            "-t",
            f"{duration:.3f}",
            "-ar",
            "44100",
            "-ac",
            "2",
            *codec_args,
            str(output_path),
        ]
        subprocess.run(cmd, check=True)

    def synthesize_text(
        self,
        text: str,
        output_path: Path,
        voice: Optional[str] = None,
        rate: Optional[str] = None,
    ) -> tuple[Path, float]:
        """Synthesizes narration text to a normalized 44100 Hz audio file and returns (path, duration)."""
        clean_text = text.strip()
        target_voice = voice or self.voice_id
        target_rate = rate or self.rate

        if not clean_text:
            self._synthesize_synthetic("", output_path)
            return output_path, self.probe_audio_duration(output_path)

        if self.provider == "synthetic":
            self._synthesize_synthetic(clean_text, output_path)
        elif self.provider == "edge":
            self._synthesize_edge(clean_text, output_path, target_voice, target_rate)
        elif self.provider == "openai":
            self._synthesize_openai(clean_text, output_path, voice)
        elif self.provider == "auto":
            try:
                self._synthesize_edge(clean_text, output_path, target_voice, target_rate)
            except Exception as exc:
                if not self.allow_fallback:
                    raise
                logger.warning(
                    "Edge TTS failed (%s); falling back to offline 'synthetic' TTS.",
                    exc,
                )
                self._synthesize_synthetic(clean_text, output_path)
        else:
            raise ValueError(f"Unsupported TTS provider: {self.provider!r}")

        duration = self.probe_audio_duration(output_path)
        return output_path, duration

    def populate_timeline_audio(
        self,
        timeline: StoryTimeline,
        work_dir: Path,
        breath_padding: float = 0.25,
    ) -> StoryTimeline:
        """Synthesizes VO per beat and updates audio-driven beat timings on the StoryTimeline."""
        work_dir.mkdir(parents=True, exist_ok=True)
        cursor = 0.0

        for beat in timeline.beats:
            narration = beat.narration.strip()
            if narration:
                audio_file = work_dir / f"{beat.beat_id}_vo.wav"
                _, vo_dur = self.synthesize_text(narration, audio_file)
                beat.audio_path = str(audio_file.resolve())

                if beat.visual_kind == VisualKind.VIDEO_CLIP:
                    clip_dur = (
                        max(0.5, beat.video_clip.end_time - beat.video_clip.start_time)
                        if beat.video_clip is not None
                        else beat.target_duration
                    )
                    beat.actual_duration = round(max(clip_dur, vo_dur + breath_padding), 2)
                else:
                    beat.actual_duration = round(max(self.MIN_VO_BEAT_DURATION, vo_dur + breath_padding), 2)
            else:
                beat.audio_path = None
                if beat.visual_kind == VisualKind.VIDEO_CLIP and beat.video_clip is not None:
                    clip_dur = max(0.5, beat.video_clip.end_time - beat.video_clip.start_time)
                    beat.actual_duration = round(clip_dur, 2)
                else:
                    beat.actual_duration = round(beat.target_duration, 2)

            beat.start_time = round(cursor, 2)
            cursor = round(cursor + beat.actual_duration, 2)
            beat.end_time = cursor

        timeline.total_duration = round(cursor, 2)
        return timeline
