"""Editorial journalism cards, hook slates, engagement debate cards, and top-banner overlays."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFilter

from autoclip.story.models import BeatRole, EditorialCardSpec
from autoclip.templates.palette import (
    BG_CARD,
    BG_CARD_ELEVATED,
    BG_SLATE,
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
    """Renders 1080x1920 dark sports-media editorial cards and transparent top-banner overlays."""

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
                Image.new("RGBA", (CANVAS_WIDTH, CANVAS_HEIGHT), (9, 15, 26, 200)),
            )
        else:
            base = create_base_canvas(BG_SLATE).convert("RGBA")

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
    ) -> Image.Image:
        """Render a 1080x1920 dark editorial card frame at animation progress [0.0..1.0]."""
        p = max(0.0, min(1.0, progress))
        e_kicker = cls._stage_progress(p, 0.00, 0.35)
        e_hl = cls._stage_progress(p, 0.12, 0.58)
        e_box = cls._stage_progress(p, 0.32, 1.00)

        accent_rgb = hex_to_rgb(spec.accent_color)
        base_rgb = cls._build_background(spec, accent_rgb)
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

        kicker_font = get_font(24, bold=True)
        kicker_text = spec.kicker.upper()

        a_kicker = int(round(255 * e_kicker))
        dx_kicker = int(round((1.0 - e_kicker) * -42))
        a_hl = int(round(255 * e_hl))
        dy_hl = int(round((1.0 - e_hl) * 32))
        a_box = int(round(255 * e_box))
        dy_box = int(round((1.0 - e_box) * 44))

        if role == BeatRole.HOOK:
            y_cursor = 260
            if a_kicker > 0:
                draw_pill(
                    draw,
                    (SAFE_X_MIN + dx_kicker, y_cursor),
                    kicker_text,
                    kicker_font,
                    fill=cls._rgba(accent_rgb, a_kicker),
                    text_color=cls._rgba(hex_to_rgb(BG_SLATE), a_kicker),
                    padding_x=22,
                    padding_y=10,
                    radius=14,
                )
            y_cursor += 76

            hl_font = get_font(66, bold=True)
            hl_lines = wrap_text(draw, spec.headline, hl_font, SAFE_WIDTH - 32)[:5]
            bar_h = max(90, len(hl_lines) * 82)
            if a_kicker > 0:
                cur_bar_h = max(12, int(round(bar_h * e_kicker)))
                draw.rounded_rectangle(
                    [SAFE_X_MIN, y_cursor, SAFE_X_MIN + 10, y_cursor + cur_bar_h],
                    radius=5,
                    fill=cls._rgba(accent_rgb, a_kicker),
                )
            if a_hl > 0:
                hl_y = y_cursor + dy_hl
                for line in hl_lines:
                    draw.text((SAFE_X_MIN + 32, hl_y), line, font=hl_font, fill=cls._rgba(TEXT_PRIMARY, a_hl))
                    hl_y += 82
            y_cursor += len(hl_lines) * 82

            if spec.body and a_box > 0:
                y_cursor += 32 + dy_box
                body_font = get_font(34, bold=False)
                body_lines = wrap_text(draw, spec.body, body_font, SAFE_WIDTH - 56)[:5]
                card_h = len(body_lines) * 46 + 44
                if y_cursor + card_h <= PAYLOAD_Y_MAX:
                    draw.rounded_rectangle(
                        [SAFE_X_MIN, y_cursor, SAFE_X_MAX, y_cursor + card_h],
                        radius=20,
                        fill=cls._rgba(hex_to_rgb(BG_CARD), a_box),
                        outline=cls._rgba(hex_to_rgb(BORDER_SUBTLE), a_box),
                        width=2,
                    )
                    ty = y_cursor + 22
                    for bline in body_lines:
                        draw.text((SAFE_X_MIN + 28, ty), bline, font=body_font, fill=cls._rgba(TEXT_SECONDARY, a_box))
                        ty += 46

        elif role == BeatRole.ENGAGEMENT:
            y_cursor = 240
            if a_kicker > 0:
                draw_pill(
                    draw,
                    (SAFE_X_MIN + dx_kicker, y_cursor),
                    kicker_text,
                    kicker_font,
                    fill=cls._rgba(hex_to_rgb(BG_CARD_ELEVATED), a_kicker),
                    text_color=cls._rgba(accent_rgb, a_kicker),
                    padding_x=20,
                    padding_y=10,
                    radius=14,
                    outline=cls._rgba(accent_rgb, a_kicker),
                    outline_width=2,
                )
            y_cursor += 84

            card_top = y_cursor + dy_box
            hl_font = get_font(54, bold=True)
            hl_lines = wrap_text(draw, spec.headline, hl_font, SAFE_WIDTH - 80)[:5]
            body_font = get_font(32, bold=False)
            body_lines = wrap_text(draw, spec.body or "", body_font, SAFE_WIDTH - 80)[:4] if spec.body else []

            card_h = 60 + len(hl_lines) * 68 + (len(body_lines) * 44 + 24 if body_lines else 0) + 90
            card_h = min(card_h, PAYLOAD_Y_MAX - y_cursor)
            if a_box > 0:
                draw.rounded_rectangle(
                    [SAFE_X_MIN, card_top, SAFE_X_MAX, card_top + card_h],
                    radius=26,
                    fill=cls._rgba(hex_to_rgb(BG_CARD), a_box),
                    outline=cls._rgba(accent_rgb, a_box),
                    width=3,
                )
                strip_w = max(16, int(round(96 * e_box)))
                draw.rounded_rectangle(
                    [SAFE_X_MIN + 36, card_top + 32, SAFE_X_MIN + 36 + strip_w, card_top + 40],
                    radius=4,
                    fill=cls._rgba(accent_rgb, a_box),
                )

                ty = card_top + 64
                for line in hl_lines:
                    draw.text((SAFE_X_MIN + 36, ty), line, font=hl_font, fill=cls._rgba(TEXT_PRIMARY, a_box))
                    ty += 68

                if body_lines:
                    ty += 16
                    for bline in body_lines:
                        draw.text((SAFE_X_MIN + 36, ty), bline, font=body_font, fill=cls._rgba(TEXT_SECONDARY, a_box))
                        ty += 44

                cta_font = get_font(24, bold=True)
                draw_pill(
                    draw,
                    (SAFE_X_MIN + 36, card_top + card_h - 68),
                    "TULIS PENDAPATMU DI KOMENTAR",
                    cta_font,
                    fill=cls._rgba(accent_rgb, a_box),
                    text_color=cls._rgba(hex_to_rgb(BG_SLATE), a_box),
                    padding_x=18,
                    padding_y=8,
                    radius=12,
                )

        else:
            y_cursor = HEADER_Y_MIN + 20
            if a_kicker > 0:
                draw_pill(
                    draw,
                    (SAFE_X_MIN + dx_kicker, y_cursor),
                    kicker_text,
                    kicker_font,
                    fill=cls._rgba(accent_rgb, a_kicker),
                    text_color=cls._rgba(hex_to_rgb(BG_SLATE), a_kicker),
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

            if (spec.body or spec.quote_author) and a_box > 0:
                body_font = get_font(34, bold=False)
                author_font = get_font(26, bold=True)
                body_lines = wrap_text(draw, spec.body or "", body_font, SAFE_WIDTH - 84)[:10]
                card_h = 48 + len(body_lines) * 48 + (56 if spec.quote_author else 0)
                card_h = min(card_h, PAYLOAD_Y_MAX - y_cursor)
                box_y = y_cursor + dy_box
                if card_h >= 120:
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

        return Image.alpha_composite(base_rgba, fg).convert("RGB")

    @classmethod
    def render_card(
        cls,
        spec: EditorialCardSpec,
        output_path: Path,
        role: BeatRole = BeatRole.CONTEXT,
        progress: float = 1.0,
    ) -> Path:
        """Render a 1080x1920 dark editorial card tailored to the narrative BeatRole."""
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
    ) -> Path:
        """Stream a snappy ~0.45s entrance animation + subtle camera motion directly to FFmpeg."""
        out = Path(output_mp4)
        out.parent.mkdir(parents=True, exist_ok=True)
        total_frames = max(1, int(round(duration * fps)))
        intro_frames = max(1, min(total_frames, int(round(intro_seconds * fps))))

        # Optional single-pass FFmpeg camera motion on top of animated card frames
        dur_safe = max(0.5, duration)
        if zoom_effect == "fast_punch":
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
                if frame_idx < intro_frames:
                    prog = (frame_idx + 1) / intro_frames
                    frame_bytes = cls.render_frame(spec=spec, progress=prog, role=role).tobytes()
                    if frame_idx == intro_frames - 1:
                        final_bytes = frame_bytes
                else:
                    if final_bytes is None:
                        final_bytes = cls.render_frame(spec=spec, progress=1.0, role=role).tobytes()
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
        accent_color: str = "#F59E0B",
        output_path: Optional[Path] = None,
    ) -> Path:
        """Render a 1080x1920 RGBA PNG transparent everywhere except a top banner in y=110..330."""
        img = Image.new("RGBA", (CANVAS_WIDTH, CANVAS_HEIGHT), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        accent_rgba = hex_to_rgba(accent_color, 255)
        banner_fill = hex_to_rgba(BG_SLATE, 224)
        border_rgba = hex_to_rgba(BORDER_SUBTLE, 240)

        hl_font = get_font(36, bold=True)
        hl_lines = wrap_text(draw, headline, hl_font, SAFE_WIDTH - 56)[:3]

        top_y = HEADER_Y_MIN
        kicker_h = 44 if kicker else 0
        text_h = len(hl_lines) * 44
        banner_h = min(HEADER_Y_MAX - HEADER_Y_MIN, 24 + kicker_h + text_h + 20)

        draw.rounded_rectangle(
            [SAFE_X_MIN, top_y, SAFE_X_MAX, top_y + banner_h],
            radius=20,
            fill=banner_fill,
            outline=border_rgba,
            width=2,
        )
        # Left accent strip
        draw.rounded_rectangle(
            [SAFE_X_MIN + 14, top_y + 18, SAFE_X_MIN + 22, top_y + banner_h - 18],
            radius=4,
            fill=accent_rgba,
        )

        y_cursor = top_y + 18
        if kicker:
            k_font = get_font(20, bold=True)
            draw_pill(
                draw,
                (SAFE_X_MIN + 38, y_cursor),
                kicker.upper(),
                k_font,
                fill=accent_rgba,
                text_color=hex_to_rgba(BG_SLATE, 255),
                padding_x=14,
                padding_y=5,
                radius=10,
            )
            y_cursor += 44

        for line in hl_lines:
            draw.text(
                (SAFE_X_MIN + 38, y_cursor),
                line,
                font=hl_font,
                fill=hex_to_rgba(TEXT_PRIMARY, 255),
            )
            y_cursor += 44

        out = Path(output_path) if output_path is not None else Path("top_banner_overlay.png")
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out, format="PNG")
        return out
