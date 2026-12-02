"""Draw a timed name and focus ring in the source footage space."""

from pathlib import Path

from PIL import Image, ImageDraw

from autoclip.story.models import PlayerFocusSpec
from autoclip.templates.palette import STORY_INK, STORY_PAPER, STORY_YELLOW, draw_pill, get_font, text_size

RING_RADIUS = 62  # Rendered on a 2160-pixel source before reframing.


def build_player_focus(spec: PlayerFocusSpec, work_dir: Path, idx: int) -> tuple[list[str], str]:
    ring_path = work_dir / f"player_ring_{idx:02d}.png"
    label_path = work_dir / f"player_name_{idx:02d}.png"
    diameter = 2 * RING_RADIUS
    ring = Image.new("RGBA", (diameter, diameter))
    draw = ImageDraw.Draw(ring)
    draw.ellipse((0, 0, diameter - 1, diameter - 1), outline=STORY_INK, width=13)
    draw.ellipse((3, 3, diameter - 4, diameter - 4), outline=STORY_YELLOW, width=7)
    ring.save(ring_path)

    label = Image.new("RGBA", (900, 120))
    draw = ImageDraw.Draw(label)
    font = get_font(52)
    name_width, _ = text_size(draw, spec.name, font)
    if name_width > 820:
        font = get_font(int(52 * 820 / name_width))
    _, _, label_width, label_height = draw_pill(
        draw, (0, 0), spec.name, font, fill=STORY_INK, text_color=STORY_PAPER,
        padding_x=28, padding_y=13, radius=18, outline=STORY_YELLOW, outline_width=3,
    )
    label.crop((0, 0, label_width + 1, label_height + 1)).save(label_path)

    progress = f"clip((t-{spec.start:.8f})/{spec.end - spec.start:.8f},0,1)"
    x, y = f"{spec.x:.8f}", f"{spec.y:.8f}"
    if spec.end_x is not None and spec.end_y is not None:
        x = f"{x}+({spec.end_x - spec.x:.8f})*{progress}"
        y = f"{y}+({spec.end_y - spec.y:.8f})*{progress}"
    cx, cy = f"W*({x})", f"H*({y})"
    enable = f"gte(t,{spec.start:.8f})*lt(t,{spec.end:.8f})"
    gap = RING_RADIUS + 12
    label_y = f"clip(if(gte({cy},h+{gap}),{cy}-h-{gap},{cy}+{gap}),0,H-h)"
    return ["-i", str(ring_path), "-i", str(label_path)], (
        "[0:v]scale=2160:-2,setpts=PTS-STARTPTS[focus_src];"
        f"[focus_src][1:v]overlay=x='{cx}-w/2':y='{cy}-h/2':enable='{enable}'[circled];"
        f"[circled][2:v]overlay=x='clip({cx}-w/2,0,W-w)':y='{label_y}':enable='{enable}'[focused];"
    )
