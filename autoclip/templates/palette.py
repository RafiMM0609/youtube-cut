"""Shared sports-broadcast color palette, typography, safe-zone constants, and drawing helpers."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Canvas & Safe-Zone Geometry (1080x1920 Vertical 9:16)
# ---------------------------------------------------------------------------
CANVAS_WIDTH = 1080
CANVAS_HEIGHT = 1920

SAFE_X_MIN = 64
SAFE_X_MAX = 1016
SAFE_WIDTH = SAFE_X_MAX - SAFE_X_MIN  # 952px

HEADER_Y_MIN = 110
HEADER_Y_MAX = 330

PAYLOAD_Y_MIN = 340
PAYLOAD_Y_MAX = 1450

# Bottom y=1460..1820 is reserved for ASS subtitles & TikTok UI.
SUBTITLE_SAFE_Y_MIN = 1460

# ---------------------------------------------------------------------------
# Shared editorial palette for story graphics.
# ---------------------------------------------------------------------------
STORY_PAPER = "#F5F0E5"
STORY_INK = "#18161B"
STORY_YELLOW = "#FFDF58"
STORY_CORAL = "#EB5447"
BG_CARD = "#FFF9EF"
BG_CARD_ELEVATED = "#EFE3D0"
BORDER_SUBTLE = "#CEBEA7"

TEXT_PRIMARY = STORY_INK
TEXT_SECONDARY = "#4C433A"
TEXT_MUTED = "#665949"

ACCENT_AMBER = STORY_YELLOW
ACCENT_EMERALD = "#10B981"
ACCENT_CRIMSON = STORY_CORAL
ACCENT_CYAN = "#06B6D4"
ACCENT_BLUE = "#3B82F6"
ACCENT_ORANGE = "#F97316"

PITCH_DARK = "#14452F"
PITCH_LIGHT = "#185339"
PITCH_LINE = "#E2E8F0"

_BOLD_FONT_CANDIDATES = (
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
)

_REGULAR_FONT_CANDIDATES = (
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    """Convert a #RRGGBB or #RGB hex string into an (R, G, B) tuple."""
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(ch * 2 for ch in cleaned)
    if len(cleaned) != 6:
        return (248, 250, 252)
    return (
        int(cleaned[0:2], 16),
        int(cleaned[2:4], 16),
        int(cleaned[4:6], 16),
    )


def hex_to_rgba(hex_color: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    """Convert a hex color string and alpha (0-255) into an (R, G, B, A) tuple."""
    r, g, b = hex_to_rgb(hex_color)
    return (r, g, b, max(0, min(255, int(alpha))))


def ass_color(hex_color: str, transparency: int = 0) -> str:
    """Convert RGB into ASS's AABBGGRR style format."""
    red, green, blue = hex_to_rgb(hex_color)
    return f"&H{transparency:02X}{blue:02X}{green:02X}{red:02X}"


def clamp01(value: float) -> float:
    """Clamp a float to [0.0, 1.0]."""
    return max(0.0, min(1.0, float(value)))


def smoothstep(progress: float) -> float:
    """Clamp progress to [0.0, 1.0] and apply smooth ease-in-out."""
    t = clamp01(progress)
    return t * t * (3.0 - 2.0 * t)


def lerp(a: float, b: float, t: float) -> float:
    """Linearly interpolate between a and b at factor t."""
    return a + (b - a) * t


def get_font(size: int, bold: bool = True) -> ImageFont.ImageFont:
    """Load a TrueType sans-serif font across OSes, falling back to Pillow default."""
    candidates = _BOLD_FONT_CANDIDATES if bold else _REGULAR_FONT_CANDIDATES
    for candidate in candidates:
        path = Path(candidate)
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size=size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def text_size(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
) -> Tuple[int, int]:
    """Measure rendered (width, height) of a single line of text."""
    if not text:
        return (0, 0)
    bbox = draw.textbbox((0, 0), text, font=font)
    return (max(0, bbox[2] - bbox[0]), max(0, bbox[3] - bbox[1]))


def wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    max_width: int,
) -> List[str]:
    """Wrap text cleanly to fit within max_width pixels."""
    if not text:
        return []

    lines: List[str] = []
    for paragraph in text.splitlines():
        words = paragraph.split()
        if not words:
            lines.append("")
            continue

        current = words[0]
        for word in words[1:]:
            candidate = f"{current} {word}"
            w, _ = text_size(draw, candidate, font)
            if w <= max_width:
                current = candidate
            else:
                lines.append(current)
                current = word

        # Break oversized single words if necessary
        w, _ = text_size(draw, current, font)
        if w > max_width and len(current) > 1:
            chunk = ""
            for ch in current:
                cw, _ = text_size(draw, chunk + ch, font)
                if cw <= max_width or not chunk:
                    chunk += ch
                else:
                    lines.append(chunk)
                    chunk = ch
            if chunk:
                lines.append(chunk)
        else:
            lines.append(current)

    return lines


def create_base_canvas(bg_color: str = STORY_PAPER) -> Image.Image:
    """Create a 1080x1920 RGB canvas with a warm paper gradient."""
    base_rgb = hex_to_rgb(bg_color)
    top_rgb = hex_to_rgb(BG_CARD)

    img = Image.new("RGB", (CANVAS_WIDTH, CANVAS_HEIGHT), base_rgb)
    draw = ImageDraw.Draw(img)

    # Subtle top-to-mid atmospheric gradient (top 650px)
    grad_height = 650
    for y in range(grad_height):
        t = 1.0 - (y / grad_height)
        r = int(lerp(base_rgb[0], top_rgb[0], t))
        g = int(lerp(base_rgb[1], top_rgb[1], t))
        b = int(lerp(base_rgb[2], top_rgb[2], t))
        draw.line([(0, y), (CANVAS_WIDTH, y)], fill=(r, g, b))

    return img


def draw_pill(
    draw: ImageDraw.ImageDraw,
    xy: Tuple[int, int],
    text: str,
    font: ImageFont.ImageFont,
    fill: Tuple[int, int, int] | Tuple[int, int, int, int] | str,
    text_color: Tuple[int, int, int] | Tuple[int, int, int, int] | str = TEXT_PRIMARY,
    padding_x: int = 18,
    padding_y: int = 8,
    radius: int = 14,
    outline: Optional[Tuple[int, int, int] | Tuple[int, int, int, int] | str] = None,
    outline_width: int = 1,
) -> Tuple[int, int, int, int]:
    """Draw a rounded pill badge at top-left xy and return its bounding box."""
    x, y = xy
    tw, th = text_size(draw, text, font)
    x2 = x + tw + padding_x * 2
    y2 = y + th + padding_y * 2
    draw.rounded_rectangle(
        [x, y, x2, y2],
        radius=radius,
        fill=fill,
        outline=outline,
        width=outline_width if outline else 0,
    )
    bbox = draw.textbbox((0, 0), text, font=font)
    tx = x + padding_x - bbox[0]
    ty = y + padding_y - bbox[1]
    draw.text((tx, ty), text, font=font, fill=text_color)
    return (x, y, x2, y2)


def draw_dashed_line(
    draw: ImageDraw.ImageDraw,
    start: Tuple[float, float],
    end: Tuple[float, float],
    fill: Tuple[int, int, int] | Tuple[int, int, int, int] | str,
    width: int = 4,
    dash_length: float = 18.0,
    gap_length: float = 12.0,
) -> None:
    """Draw a clean dashed line between two 2D points."""
    x1, y1 = start
    x2, y2 = end
    dx = x2 - x1
    dy = y2 - y1
    dist = (dx * dx + dy * dy) ** 0.5
    if dist < 1e-3:
        return
    ux, uy = dx / dist, dy / dist
    pos = 0.0
    while pos < dist:
        seg_end = min(dist, pos + dash_length)
        p1 = (x1 + ux * pos, y1 + uy * pos)
        p2 = (x1 + ux * seg_end, y1 + uy * seg_end)
        draw.line([p1, p2], fill=fill, width=width)
        pos += dash_length + gap_length
