"""Programmatic 2D tactical board, freeze-frame spotlight, and contact-sheet renderer."""

from __future__ import annotations

import math
import subprocess
import tempfile
from pathlib import Path
from typing import Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter

from autoclip.story.models import (
    FreezeCalloutSpec,
    PitchZone,
    PlayerMarker,
    TacticalArrow,
    TacticalSceneSpec,
)
from autoclip.templates.palette import (
    ACCENT_AMBER,
    ACCENT_CRIMSON,
    ACCENT_CYAN,
    BG_CARD,
    STORY_INK,
    STORY_PAPER,
    BORDER_SUBTLE,
    CANVAS_HEIGHT,
    CANVAS_WIDTH,
    HEADER_Y_MIN,
    PAYLOAD_Y_MAX,
    PAYLOAD_Y_MIN,
    PITCH_DARK,
    PITCH_LIGHT,
    PITCH_LINE,
    SAFE_X_MAX,
    SAFE_X_MIN,
    SAFE_WIDTH,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    create_base_canvas,
    draw_dashed_line,
    draw_pill,
    get_font,
    hex_to_rgb,
    hex_to_rgba,
    lerp,
    smoothstep,
    text_size,
    wrap_text,
)

# 2D Vertical Pitch bounding box inside payload safe zone (y=340..1450)
PITCH_X1 = 84
PITCH_Y1 = 350
PITCH_X2 = 996
PITCH_Y2 = 1430
PITCH_W = PITCH_X2 - PITCH_X1  # 912
PITCH_H = PITCH_Y2 - PITCH_Y1  # 1080

_ZONE_COLORS = {
    "red": ACCENT_CRIMSON,
    "amber": ACCENT_AMBER,
    "cyan": ACCENT_CYAN,
}


class TacticalBoardRenderer:
    """Renders 1080x1920 2D tactical boards, animated MP4s, freeze callouts, and contact sheets."""

    @staticmethod
    def _pitch_to_px(x_pct: float, y_pct: float) -> Tuple[float, float]:
        """Convert 0-100 pitch percentage coordinates to canvas pixel coordinates."""
        px = PITCH_X1 + (max(0.0, min(100.0, x_pct)) / 100.0) * PITCH_W
        py = PITCH_Y1 + (max(0.0, min(100.0, y_pct)) / 100.0) * PITCH_H
        return (px, py)

    @classmethod
    def _draw_header(cls, draw: ImageDraw.ImageDraw, spec: TacticalSceneSpec) -> None:
        """Draw the broadcast header (legend pills, headline, subheadline) in y=110..330."""
        legend_font = get_font(22, bold=True)
        home_rgb = hex_to_rgb(spec.home_color)
        away_rgb = hex_to_rgb(spec.away_color)

        # Team legend pills at top-left
        home_box = draw_pill(
            draw,
            (SAFE_X_MIN, HEADER_Y_MIN),
            f"● {spec.home_name.upper()}",
            legend_font,
            fill=hex_to_rgb(BG_CARD),
            text_color=TEXT_PRIMARY,
            padding_x=16,
            padding_y=7,
            radius=12,
            outline=home_rgb,
            outline_width=2,
        )
        # Re-draw dot in team color for clarity
        draw.ellipse(
            [SAFE_X_MIN + 14, HEADER_Y_MIN + 11, SAFE_X_MIN + 28, HEADER_Y_MIN + 25],
            fill=home_rgb,
        )

        away_x = home_box[2] + 14
        draw_pill(
            draw,
            (away_x, HEADER_Y_MIN),
            f"● {spec.away_name.upper()}",
            legend_font,
            fill=hex_to_rgb(BG_CARD),
            text_color=TEXT_PRIMARY,
            padding_x=16,
            padding_y=7,
            radius=12,
            outline=away_rgb,
            outline_width=2,
        )
        draw.ellipse(
            [away_x + 14, HEADER_Y_MIN + 11, away_x + 28, HEADER_Y_MIN + 25],
            fill=away_rgb,
        )

        # Headline
        headline_font = get_font(44, bold=True)
        lines = wrap_text(draw, spec.headline, headline_font, SAFE_WIDTH)[:2]
        y_cursor = HEADER_Y_MIN + 52
        for line in lines:
            draw.text((SAFE_X_MIN, y_cursor), line, font=headline_font, fill=TEXT_PRIMARY)
            y_cursor += 54

        if spec.subheadline:
            sub_font = get_font(26, bold=False)
            sub_lines = wrap_text(draw, spec.subheadline, sub_font, SAFE_WIDTH)[:2]
            for sline in sub_lines:
                draw.text((SAFE_X_MIN, y_cursor + 4), sline, font=sub_font, fill=TEXT_SECONDARY)
                y_cursor += 34

    @classmethod
    def _draw_pitch(cls, draw: ImageDraw.ImageDraw) -> None:
        """Draw the vertical 2D football pitch with mowing stripes and crisp markings."""
        # Outer pitch shadow/border frame
        draw.rounded_rectangle(
            [PITCH_X1 - 6, PITCH_Y1 - 6, PITCH_X2 + 6, PITCH_Y2 + 6],
            radius=18,
            fill=hex_to_rgb(BG_CARD),
            outline=hex_to_rgb(BORDER_SUBTLE),
            width=2,
        )

        # Alternating horizontal mowing stripes (12 stripes)
        num_stripes = 12
        stripe_h = PITCH_H / num_stripes
        dark_rgb = hex_to_rgb(PITCH_DARK)
        light_rgb = hex_to_rgb(PITCH_LIGHT)
        for i in range(num_stripes):
            sy1 = int(round(PITCH_Y1 + i * stripe_h))
            sy2 = int(round(PITCH_Y1 + (i + 1) * stripe_h))
            color = dark_rgb if i % 2 == 0 else light_rgb
            draw.rectangle([PITCH_X1, sy1, PITCH_X2, sy2], fill=color)

        line_rgb = hex_to_rgb(PITCH_LINE)
        lw = 3

        # Outer touchlines & goal lines
        draw.rectangle([PITCH_X1, PITCH_Y1, PITCH_X2, PITCH_Y2], outline=line_rgb, width=lw)

        # Halfway line & center circle
        mid_x = (PITCH_X1 + PITCH_X2) / 2.0
        mid_y = (PITCH_Y1 + PITCH_Y2) / 2.0
        draw.line([(PITCH_X1, mid_y), (PITCH_X2, mid_y)], fill=line_rgb, width=lw)

        cc_r = PITCH_W * 0.135
        draw.ellipse(
            [mid_x - cc_r, mid_y - cc_r, mid_x + cc_r, mid_y + cc_r],
            outline=line_rgb,
            width=lw,
        )
        draw.ellipse([mid_x - 5, mid_y - 5, mid_x + 5, mid_y + 5], fill=line_rgb)

        # Penalty areas (top & bottom)
        box_w = PITCH_W * 0.58
        box_h = PITCH_H * 0.165
        six_w = PITCH_W * 0.28
        six_h = PITCH_H * 0.055
        pen_spot_dist = PITCH_H * 0.11

        # Top penalty box
        draw.rectangle(
            [mid_x - box_w / 2, PITCH_Y1, mid_x + box_w / 2, PITCH_Y1 + box_h],
            outline=line_rgb,
            width=lw,
        )
        draw.rectangle(
            [mid_x - six_w / 2, PITCH_Y1, mid_x + six_w / 2, PITCH_Y1 + six_h],
            outline=line_rgb,
            width=lw,
        )
        top_spot_y = PITCH_Y1 + pen_spot_dist
        draw.ellipse([mid_x - 4, top_spot_y - 4, mid_x + 4, top_spot_y + 4], fill=line_rgb)
        arc_r = PITCH_W * 0.12
        draw.arc(
            [mid_x - arc_r, top_spot_y - arc_r, mid_x + arc_r, top_spot_y + arc_r],
            start=35,
            end=145,
            fill=line_rgb,
            width=lw,
        )

        # Bottom penalty box
        draw.rectangle(
            [mid_x - box_w / 2, PITCH_Y2 - box_h, mid_x + box_w / 2, PITCH_Y2],
            outline=line_rgb,
            width=lw,
        )
        draw.rectangle(
            [mid_x - six_w / 2, PITCH_Y2 - six_h, mid_x + six_w / 2, PITCH_Y2],
            outline=line_rgb,
            width=lw,
        )
        bot_spot_y = PITCH_Y2 - pen_spot_dist
        draw.ellipse([mid_x - 4, bot_spot_y - 4, mid_x + 4, bot_spot_y + 4], fill=line_rgb)
        draw.arc(
            [mid_x - arc_r, bot_spot_y - arc_r, mid_x + arc_r, bot_spot_y + arc_r],
            start=215,
            end=325,
            fill=line_rgb,
            width=lw,
        )

        # Corner arcs
        cr = 22
        draw.arc([PITCH_X1 - cr, PITCH_Y1 - cr, PITCH_X1 + cr, PITCH_Y1 + cr], 0, 90, fill=line_rgb, width=lw)
        draw.arc([PITCH_X2 - cr, PITCH_Y1 - cr, PITCH_X2 + cr, PITCH_Y1 + cr], 90, 180, fill=line_rgb, width=lw)
        draw.arc([PITCH_X1 - cr, PITCH_Y2 - cr, PITCH_X1 + cr, PITCH_Y2 + cr], 270, 360, fill=line_rgb, width=lw)
        draw.arc([PITCH_X2 - cr, PITCH_Y2 - cr, PITCH_X2 + cr, PITCH_Y2 + cr], 180, 270, fill=line_rgb, width=lw)

    @classmethod
    def _draw_zones(cls, img: Image.Image, zones: list[PitchZone]) -> Image.Image:
        """Composite translucent highlighted tactical zones onto the canvas."""
        if not zones:
            return img
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        zone_font = get_font(20, bold=True)

        for zone in zones:
            x1, y1 = cls._pitch_to_px(min(zone.x1, zone.x2), min(zone.y1, zone.y2))
            x2, y2 = cls._pitch_to_px(max(zone.x1, zone.x2), max(zone.y1, zone.y2))
            base_hex = _ZONE_COLORS.get(zone.color, ACCENT_CRIMSON)
            fill_rgba = hex_to_rgba(base_hex, 72)
            border_rgba = hex_to_rgba(base_hex, 220)

            odraw.rounded_rectangle([x1, y1, x2, y2], radius=10, fill=fill_rgba)
            # Dashed border around zone
            draw_dashed_line(odraw, (x1, y1), (x2, y1), border_rgba, width=3, dash_length=12, gap_length=8)
            draw_dashed_line(odraw, (x2, y1), (x2, y2), border_rgba, width=3, dash_length=12, gap_length=8)
            draw_dashed_line(odraw, (x2, y2), (x1, y2), border_rgba, width=3, dash_length=12, gap_length=8)
            draw_dashed_line(odraw, (x1, y2), (x1, y1), border_rgba, width=3, dash_length=12, gap_length=8)

            if zone.label:
                lbl = zone.label.upper()
                tw, th = text_size(odraw, lbl, zone_font)
                cx = (x1 + x2) / 2.0 - tw / 2.0
                cy = y1 + 10
                odraw.rounded_rectangle(
                    [cx - 8, cy - 3, cx + tw + 8, cy + th + 5],
                    radius=6,
                    fill=(9, 15, 26, 200),
                )
                odraw.text((cx, cy), lbl, font=zone_font, fill=hex_to_rgba(STORY_PAPER, 245), stroke_width=2, stroke_fill=STORY_INK)

        return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")

    @classmethod
    def _draw_arrowhead(
        cls,
        draw: ImageDraw.ImageDraw,
        tip: Tuple[float, float],
        angle: float,
        color: Tuple[int, int, int] | Tuple[int, int, int, int],
        size: float = 18.0,
    ) -> None:
        """Draw a crisp triangular arrowhead pointing along angle (radians) at tip."""
        spread = math.radians(28)
        p1 = (
            tip[0] - size * math.cos(angle - spread),
            tip[1] - size * math.sin(angle - spread),
        )
        p2 = (
            tip[0] - size * math.cos(angle + spread),
            tip[1] - size * math.sin(angle + spread),
        )
        draw.polygon([tip, p1, p2], fill=color)

    @classmethod
    def _draw_arrows(
        cls,
        draw: ImageDraw.ImageDraw,
        arrows: list[TacticalArrow],
        t_eased: float,
    ) -> None:
        """Draw animated tactical vectors (run, pass, danger)."""
        if t_eased <= 0.02:
            return
        lbl_font = get_font(19, bold=True)

        for arrow in arrows:
            sx, sy = cls._pitch_to_px(arrow.from_x, arrow.from_y)
            ex, ey = cls._pitch_to_px(arrow.to_x, arrow.to_y)
            cx = lerp(sx, ex, t_eased)
            cy = lerp(sy, ey, t_eased)

            dx, dy = cx - sx, cy - sy
            dist = math.hypot(dx, dy)
            if dist < 6.0:
                continue
            angle = math.atan2(dy, dx)

            if arrow.style == "pass":
                color = hex_to_rgb(STORY_PAPER)
                draw_dashed_line(draw, (sx, sy), (cx, cy), color, width=5, dash_length=16, gap_length=10)
            elif arrow.style == "danger":
                color = hex_to_rgb(ACCENT_CRIMSON)
                draw.line([(sx, sy), (cx, cy)], fill=color, width=6)
            else:
                color = hex_to_rgb(ACCENT_AMBER)
                draw.line([(sx, sy), (cx, cy)], fill=color, width=6)

            cls._draw_arrowhead(draw, (cx, cy), angle, color=color, size=20.0)

            if arrow.label and t_eased > 0.35:
                mx, my = (sx + cx) / 2.0, (sy + cy) / 2.0
                tw, th = text_size(draw, arrow.label, lbl_font)
                draw.rounded_rectangle(
                    [mx - tw / 2 - 8, my - th / 2 - 4, mx + tw / 2 + 8, my + th / 2 + 6],
                    radius=8,
                    fill=hex_to_rgb(STORY_PAPER),
                    outline=color,
                    width=1,
                )
                draw.text((mx - tw / 2, my - th / 2), arrow.label, font=lbl_font, fill=TEXT_PRIMARY)

    @classmethod
    def _draw_players(
        cls,
        draw: ImageDraw.ImageDraw,
        players: list[PlayerMarker],
        home_color: str,
        away_color: str,
        t_eased: float,
    ) -> None:
        """Draw player discs, ghost movement trails, highlight rings, and centered labels."""
        label_font = get_font(20, bold=True)
        radius = 23

        for player in players:
            sx, sy = cls._pitch_to_px(player.start_x, player.start_y)
            if player.end_x is not None and player.end_y is not None:
                ex, ey = cls._pitch_to_px(player.end_x, player.end_y)
                cx = lerp(sx, ex, t_eased)
                cy = lerp(sy, ey, t_eased)
            else:
                cx, cy = sx, sy

            team_hex = home_color if player.team == "home" else away_color
            team_rgb = hex_to_rgb(team_hex)

            # Subtle ghost trail when player has moved
            if math.hypot(cx - sx, cy - sy) > 4.0:
                draw_dashed_line(
                    draw,
                    (sx, sy),
                    (cx, cy),
                    fill=hex_to_rgb(TEXT_SECONDARY),
                    width=3,
                    dash_length=8,
                    gap_length=7,
                )
                draw.ellipse([sx - 8, sy - 8, sx + 8, sy + 8], outline=team_rgb, width=2)

            # Highlight spotlight ring
            if player.highlight:
                pulse = 4.0 * math.sin(t_eased * math.pi)
                r_outer = radius + 12 + pulse
                r_inner = radius + 6
                draw.ellipse(
                    [cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer],
                    outline=hex_to_rgb(ACCENT_AMBER),
                    width=3,
                )
                draw.ellipse(
                    [cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner],
                    outline=hex_to_rgb(STORY_PAPER),
                    width=2,
                )

            # Team disc with white border
            draw.ellipse(
                [cx - radius, cy - radius, cx + radius, cy + radius],
                fill=team_rgb,
                outline=hex_to_rgb(STORY_PAPER),
                width=3,
            )

            # Centered label
            bbox = draw.textbbox((0, 0), player.label, font=label_font)
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]
            draw.text(
                (cx - tw / 2.0 - bbox[0], cy - th / 2.0 - bbox[1]),
                player.label,
                font=label_font,
                fill=STORY_PAPER,
                stroke_width=1,
                stroke_fill=STORY_INK,
            )

    @classmethod
    def _draw_ball(
        cls,
        draw: ImageDraw.ImageDraw,
        spec: TacticalSceneSpec,
        t_eased: float,
    ) -> None:
        """Draw the animated football marker if ball_start is specified."""
        if not spec.ball_start or len(spec.ball_start) < 2:
            return
        bx1, by1 = cls._pitch_to_px(spec.ball_start[0], spec.ball_start[1])
        if spec.ball_end and len(spec.ball_end) >= 2:
            bx2, by2 = cls._pitch_to_px(spec.ball_end[0], spec.ball_end[1])
            bx, by = lerp(bx1, bx2, t_eased), lerp(by1, by2, t_eased)
        else:
            bx, by = bx1, by1

        r = 13
        draw.ellipse([bx - r, by - r, bx + r, by + r], fill=(255, 255, 255), outline=(15, 23, 42), width=3)
        draw.ellipse([bx - 4, by - 4, bx + 4, by + 4], fill=(15, 23, 42))

    @classmethod
    def render_frame(
        cls,
        spec: TacticalSceneSpec,
        progress: float = 1.0,
        output_path: Optional[Path] = None,
    ) -> Image.Image:
        """Render a single 1080x1920 2D tactical board frame at normalized progress [0.0, 1.0]."""
        t_eased = smoothstep(progress)
        img = create_base_canvas()
        draw = ImageDraw.Draw(img)

        cls._draw_header(draw, spec)
        cls._draw_pitch(draw)

        if spec.zones:
            img = cls._draw_zones(img, spec.zones)
            draw = ImageDraw.Draw(img)

        cls._draw_arrows(draw, spec.arrows, t_eased)
        cls._draw_players(draw, spec.players, spec.home_color, spec.away_color, t_eased)
        cls._draw_ball(draw, spec, t_eased)

        if output_path is not None:
            out = Path(output_path)
            out.parent.mkdir(parents=True, exist_ok=True)
            img.save(out, format="PNG")

        return img

    @classmethod
    def render_animation_video(
        cls,
        spec: TacticalSceneSpec,
        duration: float,
        output_mp4: Path,
        fps: int = 24,
        preset: str = "veryfast",
    ) -> Path:
        """Stream animated 1080x1920 RGB frames directly to FFmpeg to produce an H.264 MP4."""
        out = Path(output_mp4)
        out.parent.mkdir(parents=True, exist_ok=True)
        total_frames = max(1, int(round(duration * fps)))

        cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{CANVAS_WIDTH}x{CANVAS_HEIGHT}",
            "-r",
            str(fps),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(out),
        ]

        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert proc.stdin is not None
        try:
            for idx in range(total_frames):
                prog = 1.0 if total_frames == 1 else idx / (total_frames - 1)
                frame = cls.render_frame(spec, progress=prog)
                proc.stdin.write(frame.tobytes())
            proc.stdin.close()
            stderr_bytes = proc.stderr.read() if proc.stderr else b""
            rc = proc.wait()
            if rc != 0:
                raise RuntimeError(
                    f"FFmpeg failed encoding tactical animation (code {rc}): "
                    f"{stderr_bytes.decode('utf-8', errors='replace')}"
                )
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()

        return out

    @classmethod
    def annotate_freeze_frame(
        cls,
        frame_image_path: Path,
        spec: FreezeCalloutSpec,
        output_path: Path,
        headline: Optional[str] = None,
    ) -> Path:
        """Create a 1080x1920 broadcast freeze-frame with spotlight vignette, ring, arrow, and callout."""
        src = Image.open(frame_image_path).convert("RGB")
        sw, sh = src.size

        # 1. Darkened Gaussian-blurred background covering 1080x1920
        bg_scale = max(CANVAS_WIDTH / sw, CANVAS_HEIGHT / sh)
        bg_w, bg_h = int(round(sw * bg_scale)), int(round(sh * bg_scale))
        bg = src.resize((bg_w, bg_h), Image.Resampling.LANCZOS)
        left = (bg_w - CANVAS_WIDTH) // 2
        top = (bg_h - CANVAS_HEIGHT) // 2
        bg = bg.crop((left, top, left + CANVAS_WIDTH, top + CANVAS_HEIGHT))
        bg = bg.filter(ImageFilter.GaussianBlur(radius=22))
        canvas = Image.alpha_composite(
            bg.convert("RGBA"),
            Image.new("RGBA", (CANVAS_WIDTH, CANVAS_HEIGHT), (9, 15, 26, 175)),
        )

        # 2. Sharp centered foreground inside payload safe zone (y=340..1450)
        if sw >= sh:
            fg_w = CANVAS_WIDTH
            fg_h = int(round(sh * (fg_w / sw)))
        else:
            max_fg_h = PAYLOAD_Y_MAX - PAYLOAD_Y_MIN
            fg_h = min(max_fg_h, CANVAS_HEIGHT)
            fg_w = int(round(sw * (fg_h / sh)))
            if fg_w > CANVAS_WIDTH:
                fg_w = CANVAS_WIDTH
                fg_h = int(round(sh * (fg_w / sw)))

        fg = src.resize((fg_w, fg_h), Image.Resampling.LANCZOS).convert("RGBA")
        fg_x = (CANVAS_WIDTH - fg_w) // 2
        fg_y = PAYLOAD_Y_MIN + ((PAYLOAD_Y_MAX - PAYLOAD_Y_MIN) - fg_h) // 2
        canvas.paste(fg, (fg_x, fg_y))

        # 3. Spotlight vignette outside the focus circle
        fx = fg_x + (spec.focus_x / 100.0) * fg_w
        fy = fg_y + (spec.focus_y / 100.0) * fg_h
        radius = max(24.0, (spec.radius_pct / 100.0) * fg_w)

        vignette = Image.new("RGBA", (CANVAS_WIDTH, CANVAS_HEIGHT), (5, 9, 18, 155))
        mask = Image.new("L", (CANVAS_WIDTH, CANVAS_HEIGHT), 255)
        mdraw = ImageDraw.Draw(mask)
        mdraw.ellipse([fx - radius, fy - radius, fx + radius, fy + radius], fill=0)
        mask = mask.filter(ImageFilter.GaussianBlur(radius=14))
        vignette.putalpha(mask.point(lambda p: int(p * 0.62)))
        canvas = Image.alpha_composite(canvas, vignette)

        # 4. Crisp spotlight ring, optional arrow, headline, and callout pill
        out_img = canvas.convert("RGB")
        draw = ImageDraw.Draw(out_img)
        amber_rgb = hex_to_rgb(ACCENT_AMBER)

        draw.ellipse(
            [fx - radius - 4, fy - radius - 4, fx + radius + 4, fy + radius + 4],
            outline=amber_rgb,
            width=5,
        )
        draw.ellipse(
            [fx - radius, fy - radius, fx + radius, fy + radius],
            outline=hex_to_rgb(STORY_PAPER),
            width=2,
        )

        if spec.arrow_from and len(spec.arrow_from) >= 2:
            ax = fg_x + (spec.arrow_from[0] / 100.0) * fg_w
            ay = fg_y + (spec.arrow_from[1] / 100.0) * fg_h
            dx, dy = fx - ax, fy - ay
            dist = math.hypot(dx, dy)
            if dist > radius + 10:
                ux, uy = dx / dist, dy / dist
                tip_x = fx - ux * (radius + 8)
                tip_y = fy - uy * (radius + 8)
                draw.line([(ax, ay), (tip_x, tip_y)], fill=amber_rgb, width=6)
                cls._draw_arrowhead(draw, (tip_x, tip_y), math.atan2(dy, dx), color=amber_rgb, size=22.0)

        # Top headline in header safe zone
        if headline:
            kicker_font = get_font(22, bold=True)
            draw_pill(
                draw,
                (SAFE_X_MIN, HEADER_Y_MIN),
                "FREEZE FRAME",
                kicker_font,
                fill=amber_rgb,
                text_color=hex_to_rgb(STORY_INK),
            )
            hl_font = get_font(42, bold=True)
            y_hl = HEADER_Y_MIN + 54
            for line in wrap_text(draw, headline, hl_font, SAFE_WIDTH)[:2]:
                draw.text((SAFE_X_MIN, y_hl), line, font=hl_font, fill=STORY_PAPER,
                          stroke_width=2, stroke_fill=STORY_INK)
                y_hl += 52

        # High-contrast callout pill inside safe bounds
        callout_font = get_font(30, bold=True)
        c_lines = wrap_text(draw, spec.callout_text, callout_font, SAFE_WIDTH - 48)[:3]
        if c_lines:
            line_h = 40
            pill_w = max(text_size(draw, ln, callout_font)[0] for ln in c_lines) + 48
            pill_h = len(c_lines) * line_h + 26
            px = int(max(SAFE_X_MIN, min(SAFE_X_MAX - pill_w, fx - pill_w / 2)))
            # Place below spotlight if room, else above
            if fy + radius + 24 + pill_h <= PAYLOAD_Y_MAX:
                py = int(fy + radius + 24)
            else:
                py = int(max(PAYLOAD_Y_MIN, fy - radius - 24 - pill_h))

            draw.rounded_rectangle(
                [px, py, px + pill_w, py + pill_h],
                radius=16,
                fill=hex_to_rgb(BG_CARD),
                outline=amber_rgb,
                width=3,
            )
            ty = py + 13
            for ln in c_lines:
                draw.text((px + 24, ty), ln, font=callout_font, fill=TEXT_PRIMARY)
                ty += line_h

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out_img.save(out, format="PNG")
        return out

    @classmethod
    def generate_contact_sheet(
        cls,
        video_path: Path,
        output_path: Path,
        cols: int = 3,
        rows: int = 3,
    ) -> Path:
        """Extract evenly spaced frames via FFmpeg and compose a 1080px-wide JPEG contact sheet."""
        vpath = Path(video_path)
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)

        probe_cmd = [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(vpath),
        ]
        probe = subprocess.run(probe_cmd, capture_output=True, text=True, check=True)
        duration = max(0.1, float(probe.stdout.strip()))

        total_tiles = max(1, cols * rows)
        sheet_w = 1080
        gap = 8
        tile_w = (sheet_w - gap * (cols + 1)) // cols
        tile_h = int(round(tile_w * 9 / 16))
        sheet_h = gap + rows * (tile_h + gap)

        sheet = Image.new("RGB", (sheet_w, sheet_h), hex_to_rgb(STORY_PAPER))
        draw = ImageDraw.Draw(sheet)
        badge_font = get_font(18, bold=True)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fps_rate = total_tiles / duration
            pattern = str(tmp / "tile_%03d.jpg")
            extract_cmd = [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(vpath),
                "-vf",
                (
                    f"fps={fps_rate:.6f},"
                    f"scale={tile_w}:{tile_h}:force_original_aspect_ratio=decrease,"
                    f"pad={tile_w}:{tile_h}:(ow-iw)/2:(oh-ih)/2:color=0x090F1A"
                ),
                "-vframes",
                str(total_tiles),
                pattern,
            ]
            subprocess.run(extract_cmd, check=True)

            tiles = sorted(tmp.glob("tile_*.jpg"))
            for idx in range(min(total_tiles, len(tiles))):
                r_idx = idx // cols
                c_idx = idx % cols
                tx = gap + c_idx * (tile_w + gap)
                ty = gap + r_idx * (tile_h + gap)

                tile_img = Image.open(tiles[idx]).convert("RGB")
                sheet.paste(tile_img, (tx, ty))

                ts = (idx + 0.5) * (duration / total_tiles)
                mins = int(ts // 60)
                secs = ts % 60
                label = f"[{mins:02d}:{secs:04.1f}]"
                tw, th = text_size(draw, label, badge_font)
                draw.rounded_rectangle(
                    [tx + 6, ty + 6, tx + 16 + tw, ty + 14 + th],
                    radius=6,
                    fill=hex_to_rgb(STORY_PAPER),
                )
                draw.text((tx + 11, ty + 9), label, font=badge_font, fill=TEXT_PRIMARY)

        sheet.save(out, format="JPEG", quality=90)
        return out
