"""Editorial journalism cards, hook slates, engagement debate cards, and top-banner overlays."""

from __future__ import annotations

import subprocess
from math import cos, pi, sin, tau
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFilter

from autoclip.story.models import BeatRole, EditorialCardSpec
from autoclip.templates.hook_football import render_hook_football
from autoclip.templates.palette import (
    BG_CARD,
    STORY_PAPER,
    STORY_INK,
    STORY_YELLOW,
    STORY_CORAL,
    BORDER_SUBTLE,
    CANVAS_HEIGHT,
    CANVAS_WIDTH,
    HEADER_Y_MAX,
    HEADER_Y_MIN,
    PAYLOAD_Y_MAX,
    PAYLOAD_Y_MIN,
    SAFE_X_MAX,
    SAFE_X_MIN,
    SAFE_WIDTH,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    create_base_canvas,
    draw_pill,
    get_font,
    hex_to_rgb,
    hex_to_rgba,
    wrap_text,
)


class EditorialCardRenderer:
    """Renders 1080x1920 editorial cards and Style A Broadcast Kinetic Strip overlays."""

    @staticmethod
    def _draw_skewed_strip(
        base: Image.Image,
        text: str,
        center_x: int,
        y: int,
        font,
        bg_rgb: tuple[int, int, int],
        text_rgb: tuple[int, int, int],
        pad_x: int = 28,
        pad_y: int = 12,
        skew: int = 16,
        bg_alpha: int = 250,
    ) -> int:
        """Draw a Style A Broadcast Kinetic Strip skewed highlight block and return bottom y."""
        dummy = ImageDraw.Draw(base)
        bbox = dummy.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        box_w = min(base.width - skew * 2 - 24, tw + pad_x * 2)
        box_h = th + pad_y * 2

        layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        x0 = center_x - box_w // 2
        y0 = y
        poly = [
            (x0 + skew, y0),
            (x0 + box_w + skew, y0),
            (x0 + box_w - skew, y0 + box_h),
            (x0 - skew, y0 + box_h),
        ]
        shadow_poly = [(px + 5, py + 7) for px, py in poly]
        ld.polygon(shadow_poly, fill=(0, 0, 0, 145))
        ld.polygon(poly, fill=(bg_rgb[0], bg_rgb[1], bg_rgb[2], bg_alpha))
        ld.text((center_x - tw // 2, y0 + pad_y - bbox[1]), text, font=font, fill=(*text_rgb, 255))
        base.alpha_composite(layer)
        return y0 + box_h

    @staticmethod
    def _draw_outlined_text(
        draw: ImageDraw.ImageDraw,
        text: str,
        center_x: int,
        y: int,
        font,
        text_rgb: tuple[int, int, int],
        stroke_width: int = 5,
        stroke_rgba: tuple[int, int, int, int] = (8, 12, 20, 245),
        shadow_offset: tuple[int, int] = (3, 5),
        shadow_rgba: tuple[int, int, int, int] = (0, 0, 0, 200),
    ) -> int:
        """Draw crisp centered text directly on transparent canvas with shadow and outline."""
        bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        tx = center_x - tw // 2 - bbox[0]
        ty = y - bbox[1]
        sx, sy = shadow_offset
        if sx or sy:
            draw.text(
                (tx + sx, ty + sy),
                text,
                font=font,
                fill=shadow_rgba,
                stroke_width=stroke_width,
                stroke_fill=shadow_rgba,
            )
        draw.text(
            (tx, ty),
            text,
            font=font,
            fill=(*text_rgb, 255),
            stroke_width=stroke_width,
            stroke_fill=stroke_rgba,
        )
        return y + th

    @staticmethod
    def _draw_kicker_eyebrow(
        draw: ImageDraw.ImageDraw,
        kicker: str,
        center_x: int,
        y: int,
        accent_rgb: tuple[int, int, int],
        font_size: int = 24,
    ) -> int:
        """Draw a glowing accent dot + uppercase broadcast kicker with dark outline."""
        k_font = get_font(font_size, bold=True)
        txt = kicker.upper()
        kb = draw.textbbox((0, 0), txt, font=k_font, stroke_width=3)
        kw = kb[2] - kb[0]
        kh = kb[3] - kb[1]
        dot_r = 7
        total_w = dot_r * 2 + 12 + kw
        kx = center_x - total_w // 2
        ty = y - kb[1]
        dot_y = y + (kh - dot_r * 2) // 2
        draw.ellipse([kx + 2, dot_y + 3, kx + dot_r * 2 + 2, dot_y + dot_r * 2 + 3], fill=(0, 0, 0, 200))
        draw.ellipse([kx, dot_y, kx + dot_r * 2, dot_y + dot_r * 2], fill=(*accent_rgb, 255))
        draw.text(
            (kx + dot_r * 2 + 12 + 2, ty + 3),
            txt,
            font=k_font,
            fill=(0, 0, 0, 200),
            stroke_width=3,
            stroke_fill=(0, 0, 0, 200),
        )
        draw.text(
            (kx + dot_r * 2 + 12, ty),
            txt,
            font=k_font,
            fill=(*accent_rgb, 255),
            stroke_width=3,
            stroke_fill=(8, 12, 20, 235),
        )
        return y + kh

    @staticmethod
    def render_footage_card(spec: EditorialCardSpec, output_path: Path) -> Path:
        """Create a Style A Broadcast Kinetic Strip overlay with transparent setup line."""
        width, height = SAFE_WIDTH - 8, 195
        img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        accent_rgb = hex_to_rgb(spec.accent_color) if spec.accent_color else (250, 204, 21)
        luminance = 0.299 * accent_rgb[0] + 0.587 * accent_rgb[1] + 0.114 * accent_rgb[2]
        if luminance >= 145:
            strip_bg = (250, 204, 21)
            strip_fg = (11, 16, 32)
            eyebrow_rgb = (250, 204, 21)
        else:
            strip_bg = accent_rgb
            strip_fg = (255, 255, 255)
            eyebrow_rgb = (248, 250, 252)

        y_cur = EditorialCardRenderer._draw_kicker_eyebrow(
            draw, spec.kicker, width // 2, 12, eyebrow_rgb, font_size=24,
        )
        headline_font = get_font(42, bold=True)
        hl_lines = wrap_text(draw, spec.headline.upper(), headline_font, width - 110)[:2]
        if len(hl_lines) == 1:
            y_cur = EditorialCardRenderer._draw_skewed_strip(
                img, hl_lines[0], width // 2, y_cur + 14, headline_font, strip_bg, strip_fg,
                pad_x=26, pad_y=12, skew=15,
            )
        elif len(hl_lines) >= 2:
            small_hl = get_font(34, bold=True)
            hl_lines = wrap_text(draw, spec.headline.upper(), small_hl, width - 80)[:2]
            if len(hl_lines) == 1:
                y_cur = EditorialCardRenderer._draw_skewed_strip(
                    img, hl_lines[0], width // 2, y_cur + 14, small_hl, strip_bg, strip_fg,
                    pad_x=24, pad_y=10, skew=14,
                )
            elif len(hl_lines) >= 2:
                y_cur = EditorialCardRenderer._draw_outlined_text(
                    draw, hl_lines[0], width // 2, y_cur + 12, small_hl, (255, 255, 255),
                    stroke_width=5,
                )
                y_cur = EditorialCardRenderer._draw_skewed_strip(
                    img, hl_lines[1], width // 2, y_cur + 8, small_hl, strip_bg, strip_fg,
                    pad_x=22, pad_y=8, skew=12,
                )

        body = " ".join(filter(None, (spec.body, spec.quote_author))).strip()
        if body and y_cur + 30 <= height:
            body_font = get_font(28, bold=True)
            b_lines = wrap_text(draw, body, body_font, width - 56)[:1]
            if b_lines:
                EditorialCardRenderer._draw_outlined_text(
                    draw, b_lines[0], width // 2, y_cur + 10, body_font, (241, 245, 249),
                    stroke_width=3, shadow_offset=(2, 3),
                )

        img.save(output_path)
        return output_path

    @staticmethod
    def _ease_out_cubic(t: float) -> float:
        """Snappy cubic ease-out curve for sharp broadcast UI entrances."""
        clamped = max(0.0, min(1.0, t))
        return 1.0 - ((1.0 - clamped) ** 3)

    @staticmethod
    def _stage_progress(progress: float, start: float, end: float) -> float:
        """Normalize a sub-stage progress window [start, end] with cubic ease-out."""
        if progress >= end:
            return 1.0
        if progress <= start:
            return 0.0
        local = (progress - start) / max(1e-6, end - start)
        return EditorialCardRenderer._ease_out_cubic(local)

    @staticmethod
    def _rgba(color: tuple[int, int, int] | str, alpha: int) -> tuple[int, int, int, int]:
        rgb = hex_to_rgb(color) if isinstance(color, str) else color
        return (rgb[0], rgb[1], rgb[2], max(0, min(255, alpha)))

    @classmethod
    def _build_background(cls, spec: EditorialCardSpec, accent_rgb: tuple[int, int, int]) -> Image.Image:
        """Build base 1080x1920 canvas with optional blurred background photo and accent glow."""
        if spec.background_image_path and Path(spec.background_image_path).is_file():
            src = Image.open(spec.background_image_path).convert("RGB")
            sw, sh = src.size
            scale = max(CANVAS_WIDTH / sw, CANVAS_HEIGHT / sh)
            bw, bh = int(round(sw * scale)), int(round(sh * scale))
            bg = src.resize((bw, bh), Image.Resampling.LANCZOS)
            left = (bw - CANVAS_WIDTH) // 2
            top = (bh - CANVAS_HEIGHT) // 2
            bg = bg.crop((left, top, left + CANVAS_WIDTH, top + CANVAS_HEIGHT))
            bg = bg.filter(ImageFilter.GaussianBlur(radius=18))
            base = Image.alpha_composite(
                bg.convert("RGBA"),
                Image.new("RGBA", (CANVAS_WIDTH, CANVAS_HEIGHT), hex_to_rgba(STORY_PAPER, 235)),
            )
        else:
            base = create_base_canvas().convert("RGBA")

        # Subtle geometric accent glow in upper-right / center-top
        glow = Image.new("RGBA", (CANVAS_WIDTH, CANVAS_HEIGHT), (0, 0, 0, 0))
        gdraw = ImageDraw.Draw(glow)
        gdraw.ellipse(
            [420, -180, 1240, 640],
            fill=(accent_rgb[0], accent_rgb[1], accent_rgb[2], 36),
        )
        gdraw.ellipse(
            [-260, 720, 460, 1440],
            fill=(accent_rgb[0], accent_rgb[1], accent_rgb[2], 20),
        )
        glow = glow.filter(ImageFilter.GaussianBlur(radius=90))
        base = Image.alpha_composite(base, glow)

        # Subtle broadcast diagonal accent lines in top-right corner
        ldraw = ImageDraw.Draw(base)
        for offset in range(0, 180, 36):
            ldraw.line(
                [(CANVAS_WIDTH - 240 + offset, 0), (CANVAS_WIDTH, 240 - offset)],
                fill=(accent_rgb[0], accent_rgb[1], accent_rgb[2], 28),
                width=2,
            )

        return base.convert("RGB")

    @classmethod
    def render_frame(
        cls,
        spec: EditorialCardSpec,
        progress: float = 1.0,
        role: BeatRole = BeatRole.CONTEXT,
        *,
        elapsed_seconds: float = 0.0,
        voice_progress: float | None = None,
        previous_card: EditorialCardSpec | None = None,
        following_card: bool = False,
        _background: Image.Image | None = None,
    ) -> Image.Image:
        """Render a 1080x1920 editorial frame at animation progress [0.0..1.0]."""
        p = max(0.0, min(1.0, progress))
        if role in (BeatRole.HOOK, BeatRole.ENGAGEMENT):
            return cls._render_poster(
                spec, role, p if voice_progress is None else voice_progress, elapsed_seconds,
            )
        accent_rgb = hex_to_rgb(STORY_CORAL)
        base_rgb = _background if _background is not None else cls._build_background(previous_card or spec, accent_rgb)
        base_rgba = base_rgb.convert("RGBA")

        # Static footer watermark above subtitle safe zone
        wm_font = get_font(18, bold=True)
        ImageDraw.Draw(base_rgba).text(
            (SAFE_X_MIN, PAYLOAD_Y_MAX - 26),
            "anton.fergie",
            font=wm_font,
            fill=cls._rgba(TEXT_MUTED, 255),
        )

        fg = Image.new("RGBA", (CANVAS_WIDTH, CANVAS_HEIGHT), (0, 0, 0, 0))
        draw = ImageDraw.Draw(fg)

        top = HEADER_Y_MIN + 20
        if previous_card is not None:
            top = cls._draw_editorial_section(draw, previous_card, 1.0, top, 710) + 65
            top += round(42 * (1 - p) - 12 * sin(pi * p))
        bottom = 710 if following_card else PAYLOAD_Y_MAX - 36
        cls._draw_editorial_section(draw, spec, p, top, bottom)
        return Image.alpha_composite(base_rgba, fg).convert("RGB")

    @classmethod
    def _draw_editorial_section(
        cls, draw: ImageDraw.ImageDraw, spec: EditorialCardSpec, p: float, top: int, bottom: int,
    ) -> int:
        """Draw one section and return its settled bottom for stacking."""
        e_kicker = cls._stage_progress(p, 0.00, 0.35)
        e_hl = cls._stage_progress(p, 0.12, 0.58)
        e_box = cls._stage_progress(p, 0.32, 1.00)

        accent_rgb = hex_to_rgb(STORY_CORAL)
        kicker_font = get_font(24, bold=True)
        kicker_text = spec.kicker.upper()

        a_kicker = int(round(255 * e_kicker))
        dx_kicker = int(round((1.0 - e_kicker) * -42))
        a_hl = int(round(255 * e_hl))
        dy_hl = int(round((1.0 - e_hl) * 32))
        a_box = int(round(255 * e_box))
        dy_box = int(round((1.0 - e_box) * 44))

        y_cursor = top
        if a_kicker > 0:
            draw_pill(
                draw,
                (SAFE_X_MIN + dx_kicker, y_cursor),
                kicker_text,
                kicker_font,
                fill=cls._rgba(STORY_YELLOW, a_kicker),
                text_color=cls._rgba(hex_to_rgb(STORY_INK), a_kicker),
                padding_x=20,
                padding_y=9,
                radius=12,
            )
        y_cursor += 72

        hl_font = get_font(52, bold=True)
        hl_lines = wrap_text(draw, spec.headline, hl_font, SAFE_WIDTH)[:4]
        if a_hl > 0:
            hl_y = y_cursor + dy_hl
            for line in hl_lines:
                draw.text((SAFE_X_MIN, hl_y), line, font=hl_font, fill=cls._rgba(TEXT_PRIMARY, a_hl))
                hl_y += 64
        y_cursor += len(hl_lines) * 64

        y_cursor += 20
        if a_hl > 0:
            line_w = max(12, int(round(160 * e_hl)))
            draw.line(
                [(SAFE_X_MIN, y_cursor), (SAFE_X_MIN + line_w, y_cursor)],
                fill=cls._rgba(accent_rgb, a_hl),
                width=5,
            )
        y_cursor += 34

        card_h = 0
        if spec.body or spec.quote_author:
            body_font = get_font(34, bold=False)
            author_font = get_font(26, bold=True)
            body_lines = wrap_text(draw, spec.body or "", body_font, SAFE_WIDTH - 84)[:10]
            card_h = max(120, 48 + len(body_lines) * 48 + (56 if spec.quote_author else 0))
            card_h = min(card_h, bottom - y_cursor)
            box_y = y_cursor + dy_box
            if card_h >= 120 and a_box > 0:
                draw.rounded_rectangle(
                    [SAFE_X_MIN, box_y, SAFE_X_MAX, box_y + card_h],
                    radius=22,
                    fill=cls._rgba(hex_to_rgb(BG_CARD), a_box),
                    outline=cls._rgba(hex_to_rgb(BORDER_SUBTLE), a_box),
                    width=2,
                )
                bar_inner_h = max(16, int(round((card_h - 48) * e_box)))
                draw.rounded_rectangle(
                    [SAFE_X_MIN + 22, box_y + 24, SAFE_X_MIN + 30, box_y + 24 + bar_inner_h],
                    radius=4,
                    fill=cls._rgba(accent_rgb, a_box),
                )
                ty = box_y + 28
                for bline in body_lines:
                    if ty + 44 > box_y + card_h - (54 if spec.quote_author else 18):
                        break
                    draw.text((SAFE_X_MIN + 52, ty), bline, font=body_font, fill=cls._rgba(TEXT_PRIMARY, a_box))
                    ty += 48

                if spec.quote_author:
                    draw.text(
                        (SAFE_X_MIN + 52, box_y + card_h - 48),
                        f"— {spec.quote_author}",
                        font=author_font,
                        fill=cls._rgba(accent_rgb, a_box),
                    )

        return y_cursor + (card_h if card_h >= 120 else 0)

    @classmethod
    def _render_poster(
        cls, spec: EditorialCardSpec, role: BeatRole, speech: float, elapsed_seconds: float,
    ) -> Image.Image:
        """Keep the animated artwork and copy in one opening or closing composition."""
        paper, ink, lemon = STORY_PAPER, STORY_INK, STORY_YELLOW
        canvas = Image.new("RGBA", (CANVAS_WIDTH, CANVAS_HEIGHT), paper)
        draw = ImageDraw.Draw(canvas)

        # A single yellow silhouette carries the headline, detail and comment prompt.
        draw.rounded_rectangle((76, 460, 944, 1250), radius=198, fill=lemon)
        draw.ellipse((185, 312, 706, 822), fill=lemon)
        draw.ellipse((492, 334, 931, 854), fill=lemon)
        draw.ellipse((228, 962, 817, 1382), fill=lemon)

        draw.text(
            (SAFE_X_MIN, 304), "anton.fergie", anchor="ls",
            font=get_font(26, bold=True), fill=ink,
        )
        overlay = Image.new("RGBA", canvas.size)
        pen = ImageDraw.Draw(overlay)

        def reveal_text(text, font, x, y, reveal, color=ink):
            if reveal > 0:
                pen.text(
                    (x, y + round(24 * (1 - reveal))), text, anchor="mt", font=font,
                    fill=cls._rgba(color, round(255 * reveal)),
                )

        center_x = 505
        reveal_text(spec.kicker.upper(), get_font(32), center_x, 399,
                    cls._stage_progress(speech, 0.0, 0.10))

        # Fit the headline within the panel while favoring oversized text.
        for size in (146, 126, 108, 92, 76):
            headline_font = get_font(size)
            headline_lines = wrap_text(pen, spec.headline.upper(), headline_font, 780)
            if len(headline_lines) <= 4 and len(headline_lines) * size <= 405:
                break
        headline_lines = headline_lines[:5]
        line_height = round(size * 1.03)
        title_top = max(525, 705 - len(headline_lines) * line_height // 2)
        for idx, line in enumerate(headline_lines):
            start = 0.04 + 0.065 * idx
            reveal_text(line, headline_font, center_x, title_top + idx * line_height,
                        cls._stage_progress(speech, start, start + 0.13))

        body_font = get_font(44, bold=False)
        body_lines = wrap_text(pen, spec.body or "", body_font, 750)[:3]
        body_y = title_top + len(headline_lines) * line_height + 29
        body_reveal = cls._stage_progress(speech, 0.40, 0.62)
        for idx, line in enumerate(body_lines):
            reveal_text(line, body_font, center_x, body_y + idx * 53, body_reveal)

        cta_y = max(1082, body_y + len(body_lines) * 53 + 40)
        cta = cls._stage_progress(speech, 0.77, 0.96)
        if role == BeatRole.ENGAGEMENT and cta > 0:
            y = cta_y + round(18 * (1 - cta))
            alpha = round(255 * cta)
            pen.rounded_rectangle((166, y, 844, y + 82), radius=41, fill=cls._rgba(ink, alpha))
            pen.text(
                (center_x, y + 41), "TULIS PENDAPATMU DI KOMENTAR", anchor="mm",
                font=get_font(29), fill=cls._rgba(paper, alpha),
            )

        entrance = cls._stage_progress(speech, 0.0, 0.20)
        if role == BeatRole.HOOK:
            orbit_top = max(1000, body_y + len(body_lines) * 53 + 18)
            render_hook_football(
                overlay, (155, orbit_top, 855, 1360), hex_to_rgb(STORY_CORAL),
                entrance, elapsed_seconds,
            )
        elif entrance > 0:
            pulse = max(0.0, 1.0 - abs(speech - 0.84) / 0.11)
            sticker = Image.new("RGBA", (206, 206))
            star = ImageDraw.Draw(sticker)
            turn = -0.18 + sin(speech * tau * 2) * 0.10
            points = []
            for idx in range(32):
                angle = turn + idx * tau / 32
                radius = 98 if idx % 2 == 0 else 84
                points.append((103 + cos(angle) * radius, 103 + sin(angle) * radius))
            alpha = round(255 * entrance)
            star.polygon(points, fill=cls._rgba(STORY_CORAL, alpha))
            star.text((103, 102), "?", anchor="mm", font=get_font(135), fill=cls._rgba(ink, alpha))
            size = round(156 + 34 * entrance + 10 * pulse)
            sticker = sticker.resize((size, size), Image.Resampling.LANCZOS)
            overlay.alpha_composite(sticker, (846 - size // 2, 410 - size // 2))

        return Image.alpha_composite(canvas, overlay).convert("RGB")

    @classmethod
    def render_card(
        cls,
        spec: EditorialCardSpec,
        output_path: Path,
        role: BeatRole = BeatRole.CONTEXT,
        progress: float = 1.0,
    ) -> Path:
        """Render a 1080x1920 editorial card tailored to the narrative BeatRole."""
        img = cls.render_frame(spec=spec, progress=progress, role=role)
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out, format="PNG")
        return out

    @classmethod
    def render_animation_video(
        cls,
        spec: EditorialCardSpec,
        duration: float,
        output_mp4: Path,
        role: BeatRole = BeatRole.CONTEXT,
        zoom_effect: str = "subtle_in",
        fps: int = 30,
        preset: str = "veryfast",
        intro_seconds: float = 0.45,
        voice_seconds: float | None = None,
        previous_card: EditorialCardSpec | None = None,
        following_card: bool = False,
    ) -> Path:
        """Stream a snappy ~0.45s entrance animation + subtle camera motion directly to FFmpeg."""
        out = Path(output_mp4)
        out.parent.mkdir(parents=True, exist_ok=True)
        total_frames = max(1, int(round(duration * fps)))
        intro_frames = max(1, min(total_frames, int(round(intro_seconds * fps))))
        voice_span = min(duration, voice_seconds if voice_seconds and voice_seconds > 0 else duration)
        background = (
            None if role in (BeatRole.HOOK, BeatRole.ENGAGEMENT)
            else cls._build_background(previous_card or spec, hex_to_rgb(STORY_CORAL))
        )

        # Optional single-pass FFmpeg camera motion on top of animated card frames
        dur_safe = max(0.5, duration)
        if previous_card is not None or following_card:
            vf = "setsar=1"
        elif zoom_effect == "fast_punch":
            vf = (
                f"scale=w='trunc(1080*(1.08-0.08*min(1,t/0.45))/2)*2':h=-2:eval=frame,"
                "crop=1080:1920:(iw-1080)/2:(ih-1920)/2,setsar=1"
            )
        elif zoom_effect == "subtle_out":
            vf = (
                f"scale=w='trunc(1080*(1.06-0.06*(t/{dur_safe:.3f}))/2)*2':h=-2:eval=frame,"
                "crop=1080:1920:(iw-1080)/2:(ih-1920)/2,setsar=1"
            )
        elif zoom_effect == "pan_up":
            vf = (
                "scale=1166:2072,"
                f"crop=1080:1920:(iw-1080)/2:'(ih-1920)*(1-min(1,t/{dur_safe:.3f}))',setsar=1"
            )
        elif zoom_effect == "subtle_in":
            vf = (
                f"scale=w='trunc(1080*(1.0+0.05*(t/{dur_safe:.3f}))/2)*2':h=-2:eval=frame,"
                "crop=1080:1920:(iw-1080)/2:(ih-1920)/2,setsar=1"
            )
        else:
            vf = "setsar=1"

        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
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
            "-vf",
            vf,
            "-t",
            f"{duration:.3f}",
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
        final_bytes: Optional[bytes] = None
        try:
            for frame_idx in range(total_frames):
                elapsed = frame_idx / fps
                closing_active = role == BeatRole.ENGAGEMENT and final_bytes is None
                if role == BeatRole.HOOK or closing_active or frame_idx < intro_frames:
                    prog = min(1.0, (frame_idx + 1) / intro_frames)
                    speech = min(1.0, elapsed / max(1 / fps, voice_span - 1 / fps))
                    frame_bytes = cls.render_frame(
                        spec=spec, progress=prog, role=role, elapsed_seconds=elapsed,
                        voice_progress=speech, previous_card=previous_card,
                        following_card=following_card, _background=background,
                    ).tobytes()
                    if prog == 1.0 and (role != BeatRole.ENGAGEMENT or speech == 1.0):
                        final_bytes = frame_bytes
                else:
                    if final_bytes is None:
                        final_bytes = cls.render_frame(
                            spec=spec, progress=1.0, role=role, previous_card=previous_card,
                            following_card=following_card, _background=background,
                        ).tobytes()
                    frame_bytes = final_bytes
                proc.stdin.write(frame_bytes)
            proc.stdin.close()
            stderr_bytes = proc.stderr.read() if proc.stderr else b""
            rc = proc.wait()
            if rc != 0:
                raise RuntimeError(
                    f"FFmpeg failed encoding editorial animation (code {rc}): "
                    f"{stderr_bytes.decode('utf-8', errors='replace')}"
                )
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()

        return out

    @classmethod
    def render_top_banner_overlay(
        cls,
        headline: str,
        kicker: Optional[str] = "KONTEKS KLIP",
        accent_color: str = STORY_CORAL,
        output_path: Optional[Path] = None,
    ) -> Path:
        """Render a 1080x1920 Style A Broadcast Kinetic Strip overlay with transparent setup line."""
        img = Image.new("RGBA", (CANVAS_WIDTH, CANVAS_HEIGHT), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        yellow_rgb = (250, 204, 21)
        dark_rgb = (11, 16, 32)
        y_cursor = HEADER_Y_MIN + 12

        if kicker:
            y_cursor = cls._draw_kicker_eyebrow(
                draw, kicker, CANVAS_WIDTH // 2, y_cursor, yellow_rgb, font_size=26,
            ) + 16

        hl_font = get_font(46, bold=True)
        hl_lines = wrap_text(draw, headline.upper(), hl_font, SAFE_WIDTH - 80)[:2]
        if len(hl_lines) == 1:
            cls._draw_skewed_strip(
                img, hl_lines[0], CANVAS_WIDTH // 2, y_cursor, hl_font, yellow_rgb, dark_rgb,
                pad_x=30, pad_y=14, skew=16,
            )
        elif len(hl_lines) >= 2:
            y_cursor = cls._draw_outlined_text(
                draw, hl_lines[0], CANVAS_WIDTH // 2, y_cursor, hl_font, (255, 255, 255),
                stroke_width=6,
            ) + 12
            cls._draw_skewed_strip(
                img, hl_lines[1], CANVAS_WIDTH // 2, y_cursor, hl_font, yellow_rgb, dark_rgb,
                pad_x=30, pad_y=12, skew=16,
            )

        out = Path(output_path) if output_path is not None else Path("top_banner_overlay.png")
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out, format="PNG")
        return out
