"""Estimate a conservative camera path from football broadcast footage."""

import logging
from pathlib import Path
import subprocess
from typing import TYPE_CHECKING

from autoclip.story.models import FramingKeyframe

if TYPE_CHECKING:
    from autoclip.story.models import PlayerFocusSpec

logger = logging.getLogger(__name__)

WIDTH = 320
HEIGHT = 180
SAMPLE_FPS = 12
VERTICAL_FRACTION = 1216 / 3840  # Padded source fraction in the 9:16 crop canvas.
WIDE = (0.5, 0.5, 1.0)
SubjectBounds = tuple[float, float, float, float]


def _pitch_subjects(frame: bytes) -> SubjectBounds | None:
    grass = bytearray(
        g > 45 and g > r + 12 and g > b + 10
        for r, g, b in zip(frame[::3], frame[1::3], frame[2::3])
    )
    if sum(grass) < WIDTH * HEIGHT * 0.30:
        return None

    # Exclude stands and graphics outside the pitch envelope.
    foreground = bytearray(len(grass))
    for y in range(HEIGHT):
        row = y * WIDTH
        pitch = grass[row:row + WIDTH]
        if sum(pitch) < WIDTH * 0.22:
            continue
        left, right = pitch.index(1), pitch.rindex(1)
        for x in range(left + 1, right):
            foreground[row + x] = 1 - pitch[x]

    players = []
    ball_candidates = []
    for index, active in enumerate(foreground):
        if not active:
            continue
        foreground[index] = 0
        pending = [index]
        x0 = x1 = index % WIDTH
        y0 = y1 = index // WIDTH
        size = 0
        bright = False
        while pending:
            pixel = pending.pop()
            y, x = divmod(pixel, WIDTH)
            x0, x1 = min(x0, x), max(x1, x)
            y0, y1 = min(y0, y), max(y1, y)
            size += 1
            bright |= sum(frame[pixel * 3:pixel * 3 + 3]) >= 450
            # Column zero and the last column are never in the pitch interior.
            for neighbor in (pixel - 1, pixel + 1, pixel - WIDTH, pixel + WIDTH):
                if 0 <= neighbor < len(foreground) and foreground[neighbor]:
                    foreground[neighbor] = 0
                    pending.append(neighbor)
        w, h = x1 - x0 + 1, y1 - y0 + 1
        box = (x0 / WIDTH, y0 / HEIGHT, (x1 + 1) / WIDTH, (y1 + 1) / HEIGHT)
        if 3 <= h <= 33 and w <= 19 and h >= w * 0.8 and size >= 5:
            players.append(box)
        elif w <= 5 and h <= 4 and bright:
            ball_candidates.append(box)

    if len(players) < 2 or not ball_candidates:
        return None
    subjects = players + ball_candidates
    return (
        min(box[0] for box in subjects), min(box[1] for box in subjects),
        max(box[2] for box in subjects), max(box[3] for box in subjects),
    )


def _fit_camera(window: list[SubjectBounds | None]) -> tuple[float, float, float]:
    boxes = [box for box in window if box is not None]
    if not boxes or len(boxes) != len(window):
        return WIDE
    left = min(box[0] for box in boxes)
    top = min(box[1] for box in boxes)
    right = max(box[2] for box in boxes)
    bottom = max(box[3] for box in boxes)
    # Leave room for fast movement between samples and for partially detected subjects.
    left, right = max(0, left - 0.07), min(1, right + 0.07)
    top, bottom = max(0, top - 0.07), min(1, bottom + 0.07)
    zoom = min(3.15, 1 / (right - left),
               1 / ((bottom - top) * VERTICAL_FRACTION))
    return (left + right) / 2, 0.5 + ((top + bottom) / 2 - 0.5) * VERTICAL_FRACTION, zoom


def camera_path(
    source: str | Path, start: float, duration: float, hints: list[FramingKeyframe],
    *, focus: "PlayerFocusSpec | None" = None,
) -> list[FramingKeyframe]:
    """Scan the clip and fit visible players and plausible ball locations together."""
    if hints:
        return [
            point.model_copy(update={"y": 0.5 + (point.y - 0.5) * VERTICAL_FRACTION})
            for point in hints
        ]
    try:
        result = subprocess.run([
            "ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{duration:.3f}",
            "-i", str(source), "-an", "-vf",
            f"fps={SAMPLE_FPS},scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
            f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1",
            "-threads", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
        ], capture_output=True, check=True)
    except subprocess.CalledProcessError:
        logger.warning("Football framing analysis failed for %s; keeping the wide view", source)
        return [FramingKeyframe(time=0, x=0.5, y=0.5, zoom=1)]

    frame_size = WIDTH * HEIGHT * 3
    samples = [
        _pitch_subjects(result.stdout[i:i + frame_size])
        for i in range(0, len(result.stdout) - frame_size + 1, frame_size)
    ]
    points = []
    # Overlap windows so the camera widens before a pass or a camera cut.
    for i in range(0, max(1, len(samples)), 3):
        time = i / SAMPLE_FPS
        if focus and focus.start - 0.25 <= time <= focus.end + 0.25:
            x, y, zoom = WIDE
        else:
            x, y, zoom = _fit_camera(samples[max(0, i - 5):i + 6])
        points.append(FramingKeyframe(time=time, x=x, y=y, zoom=zoom))
    return points
