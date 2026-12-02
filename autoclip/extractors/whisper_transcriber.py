"""Local speech-to-text transcriber powered by `faster-whisper` (CTranslate2).

Extracts only the requested `[start, end]` audio slice to 16kHz mono WAV via FFmpeg before
running Whisper on CPU (`int8`), returning both clip-relative and source-absolute timestamps
plus ready-to-use `podcast_explainer` subtitle cues.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np


def _fmt_srt_time(seconds: float) -> str:
    sec = max(0.0, float(seconds))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    if ms >= 1000:
        s += 1
        ms -= 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _extract_audio_slice(
    media_path: Path,
    wav_path: Path,
    start: Optional[float] = None,
    end: Optional[float] = None,
) -> Path:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-v", "error"]
    if start is not None and start > 0:
        cmd.extend(["-ss", f"{float(start):.3f}"])
    if end is not None:
        base_start = float(start) if start is not None and start > 0 else 0.0
        dur = max(0.2, float(end) - base_start)
        cmd.extend(["-t", f"{dur:.3f}"])
    cmd.extend([
        "-i", str(media_path),
        "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
        str(wav_path),
    ])
    subprocess.run(cmd, check=True)
    return wav_path


def _load_pcm16_wav_float32(wav_path: Path) -> np.ndarray:
    """Read 16kHz mono PCM16 WAV into a float32 array in [-1, 1] without PyAV."""
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    if not raw:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def _load_whisper_model(model_size: str, device: str, compute_type: str):
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "faster-whisper is not installed. Run `uv sync` or `uv add faster-whisper`."
        ) from exc
    return WhisperModel(model_size, device=device, compute_type=compute_type)


def transcribe_media(
    media_path: str | Path,
    *,
    start: Optional[float] = None,
    end: Optional[float] = None,
    model_size: str = "small",
    language: Optional[str] = None,
    device: str = "cpu",
    compute_type: str = "int8",
    word_timestamps: bool = True,
    out_json: Optional[str | Path] = None,
    out_srt: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Transcribe a local audio/video file (or time slice) into structured segments + SRT."""
    src = Path(media_path)
    if not src.is_file():
        raise FileNotFoundError(f"Media file not found: {src}")

    offset = float(start) if start is not None and start > 0 else 0.0
    if end is not None and float(end) <= offset:
        raise ValueError(f"end ({end}) must be greater than start ({offset}).")

    with tempfile.TemporaryDirectory(prefix="autoclip_whisper_") as tmp:
        wav_path = Path(tmp) / "slice_16k.wav"
        _extract_audio_slice(src, wav_path, start=start, end=end)
        audio_arr = _load_pcm16_wav_float32(wav_path)

        model = _load_whisper_model(model_size=model_size, device=device, compute_type=compute_type)
        raw_segments, info = model.transcribe(
            audio_arr,
            language=language or None,
            vad_filter=True,
            word_timestamps=word_timestamps,
        )

        segments: List[Dict[str, Any]] = []
        podcast_subtitles: List[Dict[str, Any]] = []
        srt_lines: List[str] = []

        for idx, seg in enumerate(raw_segments, start=1):
            text = (seg.text or "").strip()
            if not text:
                continue
            rel_s = round(float(seg.start), 2)
            rel_e = round(float(seg.end), 2)
            item: Dict[str, Any] = {
                "id": idx,
                "start": rel_s,
                "end": rel_e,
                "abs_start": round(offset + rel_s, 2),
                "abs_end": round(offset + rel_e, 2),
                "text": text,
            }
            if word_timestamps and getattr(seg, "words", None):
                item["words"] = [
                    {
                        "word": (w.word or "").strip(),
                        "start": round(float(w.start), 2),
                        "end": round(float(w.end), 2),
                    }
                    for w in seg.words
                    if (w.word or "").strip()
                ]
            segments.append(item)
            podcast_subtitles.append({"start": rel_s, "end": rel_e, "text": text})
            srt_lines.append(f"{idx}\n{_fmt_srt_time(rel_s)} --> {_fmt_srt_time(rel_e)}\n{text}\n")

    payload: Dict[str, Any] = {
        "media_path": str(src.resolve()),
        "model": model_size,
        "device": device,
        "compute_type": compute_type,
        "language": getattr(info, "language", language),
        "language_probability": round(float(getattr(info, "language_probability", 0.0)), 3),
        "clip_start": offset,
        "clip_end": float(end) if end is not None else None,
        "segment_count": len(segments),
        "segments": segments,
        "podcast_subtitles": podcast_subtitles,
    }

    if out_json is not None:
        jp = Path(out_json)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        payload["out_json"] = str(jp.resolve())

    if out_srt is not None:
        sp = Path(out_srt)
        sp.parent.mkdir(parents=True, exist_ok=True)
        sp.write_text("\n".join(srt_lines), encoding="utf-8")
        payload["out_srt"] = str(sp.resolve())

    return payload
