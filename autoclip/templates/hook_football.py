"""Procedural football artwork for the opening editorial card."""

from functools import lru_cache
from math import cos, pi, sin, sqrt, tau

from PIL import Image, ImageDraw, ImageFilter

from autoclip.templates.palette import STORY_YELLOW, hex_to_rgba


@lru_cache(maxsize=1)
def _football() -> Image.Image:
    """Shade a sphere and project its dark pentagonal panels into a reusable sprite."""
    size = 360
    turns = [side * 2 * pi / 5 for side in range(5)]
    front_sides = [(cos(turn), sin(turn), 0.0) for turn in turns]
    panels = [((0.0, 0.0, 1.0), front_sides)]
    for index in range(5):
        angle = (index + 0.5) * 2 * pi / 5
        c, s = cos(angle), sin(angle)
        normal = (0.89 * c, 0.89 * s, 0.456)
        sides = []
        for turn in turns:
            u, v = cos(turn), sin(turn)
            sides.append((0.456 * c * u - s * v, 0.456 * s * u + c * v, -0.89 * u))
        panels.append((normal, sides))

    ball = Image.new("RGBA", (size, size))
    pixels = ball.load()
    radius = size / 2 - 1
    for row in range(size):
        y = (row + 0.5 - size / 2) / radius
        for col in range(size):
            x = (col + 0.5 - size / 2) / radius
            r2 = x * x + y * y
            if r2 >= 1:
                continue
            z = sqrt(1 - r2)
            shade = 0.32 + 0.68 * max(0.0, -0.42 * x - 0.50 * y + 0.75 * z)
            tone = (231, 238, 247)
            for (nx, ny, nz), sides in panels:
                if x * nx + y * ny + z * nz < 0.88:
                    continue
                edge = max(x * u + y * v + z * w for u, v, w in sides)
                if edge < 0.302:
                    tone = (26, 37, 56) if edge < 0.289 else (87, 102, 123)
                    break
            highlight = 44 * max(0.0, -0.31 * x - 0.36 * y + 0.88 * z) ** 24
            pixels[col, row] = (
                *(min(255, int(shade * channel + highlight)) for channel in tone),
                min(255, round((1 - sqrt(r2)) * radius * 255)),
            )
    return ball


def render_hook_football(
    canvas: Image.Image,
    bounds: tuple[int, int, int, int],
    accent: tuple[int, int, int],
    entrance: float,
    elapsed_seconds: float,
) -> None:
    """Roll the ball around a glowing elliptical track."""
    left, top, right, bottom = bounds
    width, height = right - left, bottom - top
    if height < 120:
        return

    diameter = min(310, round(height * 0.60))
    center_x, center_y = width // 2, height // 2
    orbit_x = min(round(width * 0.32), (width - diameter) // 2 - 16)
    orbit_y = round(height * 0.17)
    phase = tau * elapsed_seconds / 3.6 - pi / 2
    depth = sin(phase)
    ball_x = round(center_x + orbit_x * cos(phase))
    ball_y = round(center_y + orbit_y * depth)
    ball_size = round(diameter * (0.90 + 0.10 * depth))
    layer = Image.new("RGBA", (width, height))
    glow = Image.new("L", layer.size)
    draw = ImageDraw.Draw(glow)
    draw.ellipse(
        (center_x - orbit_x - diameter // 3, center_y - orbit_y,
         center_x + orbit_x + diameter // 3, center_y + orbit_y),
        fill=170,
    )
    light = Image.new("RGBA", layer.size, hex_to_rgba(STORY_YELLOW))
    light.putalpha(glow.filter(ImageFilter.GaussianBlur(diameter / 4)))
    layer.alpha_composite(light)

    draw = ImageDraw.Draw(layer)
    orbit = (center_x - orbit_x, center_y - orbit_y,
             center_x + orbit_x, center_y + orbit_y)
    draw.arc(orbit, 180, 360, fill=(*accent, 200), width=4)
    draw.arc(orbit, 0, 180, fill=(*accent, 255), width=6)

    spin = (elapsed_seconds * 145) % 360
    ball = _football().rotate(-spin, Image.Resampling.BICUBIC)
    ball = ball.resize((ball_size, ball_size), Image.Resampling.LANCZOS)
    layer.alpha_composite(ball, (ball_x - ball_size // 2, ball_y - ball_size // 2))
    layer.putalpha(layer.getchannel("A").point(lambda alpha: round(alpha * entrance)))
    canvas.alpha_composite(layer, (left, top))
