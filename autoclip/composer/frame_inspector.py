"""Fast seek-based video frame inspector & coordinate grid contact-sheet generator.

Used by `autoclip story inspect` to inspect match moments and read exact normalized
(0.0-1.0) player/ball coordinates for `tunnel_vision` and `focus_track` without
depending on FFmpeg drawtext/fontconfig.
"""

from __future__ import annotations

import math
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image, ImageDraw


def probe_video_duration(video_path: Path) -> float:
    """Return video duration in seconds using ffprobe."""
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(video_path),
        ],
        text=True,
    ).strip()
    return float(out)


def compute_sample_timestamps(
    duration: float,
    *,
    overview: bool = False,
    start: float = 0.0,
    end: Optional[float] = None,
    step: float = 0.5,
    count: Optional[int] = None,
    max_frames: int = 36,
) -> List[float]:
    """Compute bounded, sorted timestamps in seconds for frame extraction."""
    if duration <= 0:
        raise ValueError("Video duration must be positive.")

    if overview:
        n = min(max_frames, max(4, count or 24))
        margin = min(5.0, duration * 0.04)
        t_start = margin
        t_end = max(t_start, duration - margin)
        if n == 1 or t_end <= t_start:
            return [round(t_start, 2)]
        dt = (t_end - t_start) / (n - 1)
        return [round(t_start + i * dt, 2) for i in range(n)]

    t_start = max(0.0, min(start, max(0.0, duration - 0.1)))
    t_end = min(duration, end if end is not None else t_start + 6.0)
    if t_end < t_start:
        raise ValueError(f"end ({t_end}) must be >= start ({t_start}).")

    if count is not None and count > 0:
        n = min(max_frames, count)
        if n == 1 or t_end == t_start:
            return [round(t_start, 2)]
        dt = (t_end - t_start) / (n - 1)
        return [round(t_start + i * dt, 2) for i in range(n)]

    if step <= 0:
        raise ValueError("step must be positive.")

    times: List[float] = []
    cur = t_start
    while cur <= t_end + 1e-6 and len(times) < max_frames:
        times.append(round(cur, 2))
        cur += step
    return times or [round(t_start, 2)]


def annotate_frame_image(
    im: Image.Image,
    index: int,
    timestamp: float,
    grid_step_pct: int = 0,
) -> Image.Image:
    """Draw timestamp badge and optional percentage coordinate grid onto a frame."""
    out = im.convert("RGB")
    w, h = out.size
    draw = ImageDraw.Draw(out)

    if grid_step_pct in (5, 10, 20):
        steps = 100 // grid_step_pct
        for g in range(1, steps):
            pct = g * grid_step_pct
            x = int(round(w * pct / 100.0))
            y = int(round(h * pct / 100.0))
            is_major = pct % 10 == 0
            col = (255, 255, 0) if is_major else (180, 180, 0)
            draw.line([(x, 0), (x, h)], fill=col, width=1)
            draw.line([(0, y), (w, y)], fill=col, width=1)
            if is_major and w >= 360:
                draw.text((x + 2, 22), str(pct), fill=(255, 255, 0))
                draw.text((4, y + 2), str(pct), fill=(255, 255, 0))

    label = f"#{index:02d} {timestamp:.2f}s"
    draw.rectangle([(2, 2), (118, 20)], fill=(0, 0, 0))
    draw.text((6, 5), label, fill=(255, 255, 255))
    return out


def build_contact_sheet(
    video_path: Path | str,
    output_path: Path | str,
    *,
    overview: bool = False,
    start: float = 0.0,
    end: Optional[float] = None,
    step: float = 0.5,
    count: Optional[int] = None,
    cols: Optional[int] = None,
    tile_width: int = 480,
    grid_step_pct: int = 0,
) -> Dict[str, Any]:
    """Extract frames via fast ffmpeg seeking and tile them into a single JPEG contact sheet."""
    src = Path(video_path)
    if not src.is_file():
        raise FileNotFoundError(f"Source video not found: {src}")

    duration = probe_video_duration(src)
    timestamps = compute_sample_timestamps(
        duration,
        overview=overview,
        start=start,
        end=end,
        step=step,
        count=count,
    )

    tile_w = max(160, int(tile_width))
    tile_h = max(90, int(round(tile_w * 9 / 16)))

    frames: List[Image.Image] = []
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)
        for idx, t in enumerate(timestamps):
            frame_p = tmp / f"f_{idx:03d}.jpg"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-ss",
                    f"{t:.3f}",
                    "-i",
                    str(src),
                    "-frames:v",
                    "1",
                    "-vf",
                    f"scale={tile_w}:{tile_h}",
                    str(frame_p),
                ],
                check=True,
            )
            with Image.open(frame_p) as raw_im:
                frames.append(annotate_frame_image(raw_im, idx, t, grid_step_pct=grid_step_pct))

    n = len(frames)
    num_cols = max(1, cols or (6 if overview else min(4, n)))
    num_rows = max(1, math.ceil(n / num_cols))

    sheet = Image.new("RGB", (tile_w * num_cols, tile_h * num_rows), (12, 12, 16))
    for idx, im in enumerate(frames):
        sheet.paste(im, ((idx % num_cols) * tile_w, (idx // num_cols) * tile_h))

    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_p, quality=88)

    return {
        "video_path": str(src.resolve()),
        "output_path": str(out_p.resolve()),
        "duration": round(duration, 2),
        "frame_count": n,
        "timestamps": timestamps,
        "grid_step_pct": grid_step_pct,
        "tile_size": [tile_w, tile_h],
        "cols": num_cols,
        "rows": num_rows,
    }
