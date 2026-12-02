"""Renderer for the `tunnel_vision` interactive vertical football preset.

Visual language:
- Phase 1 (Track): 91% dark spotlight mask with glowing tactical reticle tracking the ball/player.
- Phase 2 (Freeze): Locked spotlight on the shooter/decision-maker + Style A Broadcast Kinetic Strip
  + shrinking countdown bar + voice-over hook question.
- Phase 3 (Reveal): Smooth 0.45s spotlight reveal into full brightness with 100% original stadium audio,
  followed by a Style A Full Reveal Broadcast Kinetic Strip + engagement punchline.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from autoclip.story.models import StoryRenderResult, StoryTimeline, TunnelVisionSpec
from autoclip.tts.synthesizer import VoiceOverSynthesizer

CANVAS_W, CANVAS_H = 1080, 1920
FG_W, FG_H = 1080, 608
FG_Y = (CANVAS_H - FG_H) // 2  # 656
MASK_SIZE = 2800
FPS = 25


def _hex_to_rgb(color: str, fallback: Tuple[int, int, int] = (250, 204, 21)) -> Tuple[int, int, int]:
    cleaned = (color or "").strip().lstrip("#")
    if len(cleaned) == 6:
        try:
            return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
        except ValueError:
            return fallback
    return fallback


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def make_spotlight_mask(
    path: Path,
    inner_r: int = 122,
    outer_r: int = 210,
    accent: Tuple[int, int, int] = (250, 204, 21),
) -> Path:
    """Render a 2800x2800 dark RGBA overlay with a feathered transparent circle & tactical reticle."""
    size = MASK_SIZE
    cx = cy = size // 2
    img = Image.new("RGBA", (size, size), (6, 10, 18, 232))

    box_r = outer_r + 12
    patch = Image.new("RGBA", (box_r * 2, box_r * 2), (6, 10, 18, 232))
    px = patch.load()
    for y in range(box_r * 2):
        dy = y - box_r
        for x in range(box_r * 2):
            dx = x - box_r
            dist = math.hypot(dx, dy)
            if dist <= inner_r:
                alpha = 0
            elif dist >= outer_r:
                alpha = 232
            else:
                u = (dist - inner_r) / max(1, outer_r - inner_r)
                u = u * u * (3 - 2 * u)
                alpha = int(round(232 * u))
            px[x, y] = (6, 10, 18, alpha)

    img.paste(patch, (cx - box_r, cy - box_r))

    draw = ImageDraw.Draw(img)
    ring_r = inner_r + 16
    draw.ellipse(
        [cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r],
        outline=(*accent, 210),
        width=4,
    )
    outer_ring_r = ring_r + 10
    draw.arc(
        [cx - outer_ring_r, cy - outer_ring_r, cx + outer_ring_r, cy + outer_ring_r],
        start=-35,
        end=35,
        fill=(56, 189, 248, 200),
        width=3,
    )
    draw.arc(
        [cx - outer_ring_r, cy - outer_ring_r, cx + outer_ring_r, cy + outer_ring_r],
        start=145,
        end=215,
        fill=(56, 189, 248, 200),
        width=3,
    )
    tick_len = 16
    for ang_deg in (0, 90, 180, 270):
        rad = math.radians(ang_deg)
        x1 = cx + int((ring_r - 6) * math.cos(rad))
        y1 = cy + int((ring_r - 6) * math.sin(rad))
        x2 = cx + int((ring_r + tick_len) * math.cos(rad))
        y2 = cy + int((ring_r + tick_len) * math.sin(rad))
        draw.line([(x1, y1), (x2, y2)], fill=(*accent, 230), width=4)

    img.save(path)
    return path


def _draw_skewed_highlight(
    base: Image.Image,
    text: str,
    center_x: int,
    y: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    bg_color: Tuple[int, int, int] = (250, 204, 21),
    text_color: Tuple[int, int, int] = (11, 16, 32),
) -> int:
    dummy = ImageDraw.Draw(base)
    bbox = dummy.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad_x, pad_y = 32, 16
    box_w = tw + pad_x * 2
    box_h = th + pad_y * 2
    skew = 18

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
    shadow_poly = [(px + 6, py + 8) for px, py in poly]
    ld.polygon(shadow_poly, fill=(0, 0, 0, 145))
    ld.polygon(poly, fill=(*bg_color, 255))
    ld.text((center_x - tw // 2, y0 + pad_y - bbox[1]), text, font=font, fill=(*text_color, 255))
    base.alpha_composite(layer)
    return y0 + box_h


def _draw_centered_shadow_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    center_x: int,
    y: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: Tuple[int, int, int, int],
    shadow_offset: int = 4,
) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    x = center_x - tw // 2
    ty = y - bbox[1]
    draw.text((x + shadow_offset, ty + shadow_offset), text, font=font, fill=(0, 0, 0, 210))
    draw.text((x, ty), text, font=font, fill=fill)
    return y + th


def make_broadcast_strip(
    path: Path,
    kicker: str,
    line1: Optional[str] = None,
    highlight: Optional[str] = None,
    subline: Optional[str] = None,
    accent: Tuple[int, int, int] = (250, 204, 21),
) -> Path:
    """Style A: Broadcast Kinetic Strip overlay (no rounded app box)."""
    img = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    f_kicker = _load_font(30, bold=True)
    kicker_upper = kicker.upper()
    kb = draw.textbbox((0, 0), kicker_upper, font=f_kicker)
    kw = kb[2] - kb[0]
    dot_r = 9
    total_w = dot_r * 2 + 16 + kw
    kx = (CANVAS_W - total_w) // 2
    ky = 250 if line1 else 360

    draw.ellipse([kx, ky + 6, kx + dot_r * 2, ky + 6 + dot_r * 2], fill=(*accent, 255))
    draw.text((kx + dot_r * 2 + 16 + 2, ky + 2), kicker_upper, font=f_kicker, fill=(0, 0, 0, 200))
    draw.text((kx + dot_r * 2 + 16, ky), kicker_upper, font=f_kicker, fill=(*accent, 255))

    y_cur = ky + 56
    f_big = _load_font(62, bold=True)
    if line1:
        y_cur = _draw_centered_shadow_text(draw, line1.upper(), CANVAS_W // 2, y_cur, f_big, (255, 255, 255, 255))
        y_cur += 16
    if highlight:
        y_cur = _draw_skewed_highlight(img, highlight.upper(), CANVAS_W // 2, y_cur, f_big, bg_color=accent)
        y_cur += 22
    if subline:
        f_sub = _load_font(38, bold=True)
        _draw_centered_shadow_text(draw, subline, CANVAS_W // 2, y_cur, f_sub, (241, 245, 249, 245), shadow_offset=3)

    img.save(path)
    return path


def _wrap_subtitle_lines(text: str, max_chars: int = 34) -> List[str]:
    words = text.strip().split()
    if not words:
        return []
    lines: List[str] = []
    current: List[str] = []
    for word in words:
        candidate = " ".join(current + [word])
        if current and len(candidate) > max_chars:
            lines.append(" ".join(current))
            current = [word]
        else:
            current.append(word)
    if current:
        lines.append(" ".join(current))
    return lines[:3]


def make_subtitle_bar(path: Path, text: str) -> Path:
    """Clean borderless broadcast subtitle with dark outline & shadow."""
    img = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    f = _load_font(44, bold=True)
    lines = text.split("\n") if "\n" in text else _wrap_subtitle_lines(text)
    y = 1410
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=f)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        x = (CANVAS_W - tw) // 2
        ty = y - bbox[1]
        for ox, oy in ((-3, 0), (3, 0), (0, -3), (0, 3), (4, 5)):
            draw.text((x + ox, ty + oy), line, font=f, fill=(0, 0, 0, 225))
        draw.text((x, ty), line, font=f, fill=(255, 255, 255, 255))
        y += th + 24
    img.save(path)
    return path


def build_piecewise_expr(keyframes: List[Tuple[float, float]]) -> str:
    """Build an FFmpeg piecewise linear interpolation expression over time t."""
    if not keyframes:
        return "0.0"
    if len(keyframes) == 1:
        return f"{keyframes[0][1]:.1f}"
    expr = f"{keyframes[-1][1]:.1f}"
    for i in range(len(keyframes) - 2, -1, -1):
        t0, v0 = keyframes[i]
        t1, v1 = keyframes[i + 1]
        dt = max(0.001, t1 - t0)
        slope = (v1 - v0) / dt
        seg = f"({v0:.1f}+({slope:.2f})*(t-{t0:.3f}))"
        expr = f"if(lt(t,{t1:.3f}),{seg},{expr})"
    return expr


def _probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def render_tunnel_vision_story(
    timeline: StoryTimeline,
    source_video: Path,
    work_dir: Path,
    output_dir: Path,
    tts_synthesizer: Optional[VoiceOverSynthesizer] = None,
    preset: str = "veryfast",
    enable_subtitles: bool = True,
) -> StoryRenderResult:
    """Render a `tunnel_vision` StoryTimeline into a 1080x1920 MP4 + manifest."""
    opening = timeline.beats[0]
    clip = opening.video_clip
    if clip is None or clip.pause_at is None or clip.tunnel_vision is None:
        raise ValueError("tunnel_vision requires video_clip with pause_at and tunnel_vision spec.")

    spec: TunnelVisionSpec = clip.tunnel_vision
    accent_rgb = _hex_to_rgb(spec.accent_color)

    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Synthesize voice-overs using AutoClip's VoiceOverSynthesizer
    synthesizer = tts_synthesizer or VoiceOverSynthesizer()
    vo_dir = work_dir / "vo"
    vo_dir.mkdir(parents=True, exist_ok=True)

    vo1_path, vo1_dur = synthesizer.synthesize_text(opening.narration, vo_dir / "vo1_hook.wav")
    reveal_beat = timeline.beats[1] if len(timeline.beats) > 1 else None
    vo2_path: Optional[Path] = None
    vo2_dur = 0.0
    if reveal_beat and reveal_beat.narration.strip():
        vo2_path, vo2_dur = synthesizer.synthesize_text(reveal_beat.narration, vo_dir / "vo2_reveal.wav")

    freeze_dur = round(vo1_dur + 0.55, 2)
    start_t = float(clip.start_time)
    pause_rel = float(clip.pause_at)
    freeze_t = start_t + pause_rel
    end_t = float(clip.end_time)
    p3_dur = max(0.5, end_t - freeze_t)

    # 2. Generate Style A overlays & spotlight mask
    mask_png = make_spotlight_mask(
        work_dir / "spotlight_mask.png",
        inner_r=spec.inner_radius,
        outer_r=spec.outer_radius,
        accent=accent_rgb,
    )
    hud_track_png = make_broadcast_strip(
        work_dir / "hud_track.png",
        kicker=spec.track_kicker,
        accent=accent_rgb,
    )
    hud_freeze_png = make_broadcast_strip(
        work_dir / "hud_freeze.png",
        kicker=spec.freeze_kicker,
        line1=spec.freeze_line1,
        highlight=spec.freeze_highlight,
        subline=spec.freeze_subline,
        accent=accent_rgb,
    )
    hud_reveal_png = make_broadcast_strip(
        work_dir / "hud_reveal.png",
        kicker=spec.reveal_kicker,
        line1=spec.reveal_line1,
        highlight=spec.reveal_highlight,
        subline=spec.reveal_subline,
        accent=accent_rgb,
    )
    sub_freeze_png = make_subtitle_bar(
        work_dir / "sub_freeze.png",
        opening.narration if enable_subtitles else "",
    )
    sub_reveal_png = make_subtitle_bar(
        work_dir / "sub_reveal.png",
        (reveal_beat.narration if (reveal_beat and enable_subtitles) else ""),
    )

    # 3. Compute piecewise spotlight coordinates
    half_mask = MASK_SIZE / 2.0
    if spec.points:
        kx = [(pt.time, pt.x * FG_W - half_mask) for pt in spec.points]
        ky = [(pt.time, FG_Y + pt.y * FG_H - half_mask) for pt in spec.points]
    else:
        kx = [(0.0, 0.5 * FG_W - half_mask)]
        ky = [(0.0, FG_Y + 0.5 * FG_H - half_mask)]

    x_expr = build_piecewise_expr(kx)
    y_expr = build_piecewise_expr(ky)
    fx_freeze = kx[-1][1]
    fy_freeze = ky[-1][1]

    base_vf = (
        "[0:v]split=2[bg][fg];"
        f"[bg]scale={CANVAS_W}:{CANVAS_H}:force_original_aspect_ratio=increase,"
        f"crop={CANVAS_W}:{CANVAS_H},boxblur=24:6,eq=brightness=-0.18[bgb];"
        f"[fg]scale={FG_W}:{FG_H}[fgc];"
        f"[bgb][fgc]overlay=0:{FG_Y}[base]"
    )

    # 4. Phase 1: Tunnel Vision Tracking
    seg1 = work_dir / "seg1_track.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{start_t:.3f}", "-t", f"{pause_rel:.3f}", "-i", str(source_video),
            "-loop", "1", "-t", f"{pause_rel:.3f}", "-i", str(mask_png),
            "-loop", "1", "-t", f"{pause_rel:.3f}", "-i", str(hud_track_png),
            "-filter_complex",
            f"{base_vf};"
            f"[base][1:v]overlay=x='{x_expr}':y='{y_expr}':shortest=1[spot];"
            f"[spot][2:v]overlay=0:0:shortest=1,format=yuv420p[vout];"
            f"[0:a]lowpass=f=900,volume=0.65,aresample=48000[aout]",
            "-map", "[vout]", "-map", "[aout]",
            "-r", str(FPS), "-c:v", "libx264", "-preset", preset, "-crf", "20",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            str(seg1),
        ],
        check=True,
    )

    # 5. Phase 2: Freeze Challenge + Countdown Bar
    freeze_frame = work_dir / "freeze_raw.png"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{freeze_t:.3f}", "-i", str(source_video),
            "-frames:v", "1", str(freeze_frame),
        ],
        check=True,
    )
    bar_w = 760
    bar_x = (CANVAS_W - bar_w) // 2
    accent_hex = spec.accent_color if spec.accent_color.startswith("#") else f"#{spec.accent_color}"
    seg2 = work_dir / "seg2_freeze.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-loop", "1", "-t", f"{freeze_dur:.3f}", "-i", str(freeze_frame),
            "-loop", "1", "-t", f"{freeze_dur:.3f}", "-i", str(mask_png),
            "-loop", "1", "-t", f"{freeze_dur:.3f}", "-i", str(hud_freeze_png),
            "-loop", "1", "-t", f"{freeze_dur:.3f}", "-i", str(sub_freeze_png),
            "-i", str(vo1_path),
            "-filter_complex",
            f"{base_vf};"
            f"[base][1:v]overlay=x={fx_freeze:.1f}:y={fy_freeze:.1f}:shortest=1[spot];"
            f"[spot][2:v]overlay=0:0:shortest=1[h1];"
            f"[h1][3:v]overlay=0:0:shortest=1,"
            f"drawbox=x={bar_x}:y=1310:w={bar_w}:h=14:color=white@0.22:t=fill,"
            f"drawbox=x={bar_x}:y=1310:w='max(1,{bar_w}*(1-t/{freeze_dur:.3f}))':h=14:color={accent_hex}@0.95:t=fill,"
            f"format=yuv420p[vout];"
            f"[4:a]adelay=200|200,apad=whole_dur={freeze_dur:.3f},aresample=48000[aout]",
            "-map", "[vout]", "-map", "[aout]",
            "-t", f"{freeze_dur:.3f}",
            "-r", str(FPS), "-c:v", "libx264", "-preset", preset, "-crf", "20",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            str(seg2),
        ],
        check=True,
    )

    # 6. Phase 3: Full Reveal
    vo2_start = min(max(0.5, float(spec.reveal_vo_delay)), max(0.5, p3_dur - 1.0))
    seg3 = work_dir / "seg3_reveal.mp4"
    if vo2_path is not None:
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-ss", f"{freeze_t:.3f}", "-t", f"{p3_dur:.3f}", "-i", str(source_video),
                "-loop", "1", "-t", "0.6", "-i", str(mask_png),
                "-loop", "1", "-t", f"{p3_dur:.3f}", "-i", str(hud_reveal_png),
                "-loop", "1", "-t", f"{p3_dur:.3f}", "-i", str(sub_reveal_png),
                "-i", str(vo2_path),
                "-filter_complex",
                f"{base_vf};"
                f"[1:v]format=rgba,fade=t=out:st=0.05:d=0.45:alpha=1[maskfade];"
                f"[base][maskfade]overlay=x={fx_freeze:.1f}:y={fy_freeze:.1f}:eof_action=pass[rev];"
                f"[rev][2:v]overlay=0:0:enable='gte(t,{vo2_start:.2f})'[rev2];"
                f"[rev2][3:v]overlay=0:0:enable='between(t,{vo2_start:.2f},{vo2_start + vo2_dur + 0.4:.2f})',format=yuv420p[vout];"
                f"[0:a]volume='if(gte(t,{vo2_start:.2f}),0.38,1.0)':eval=frame,aresample=48000[orig];"
                f"[4:a]adelay={int(vo2_start * 1000)}|{int(vo2_start * 1000)},volume=1.15,aresample=48000[vo2];"
                f"[orig][vo2]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]",
                "-map", "[vout]", "-map", "[aout]",
                "-t", f"{p3_dur:.3f}",
                "-r", str(FPS), "-c:v", "libx264", "-preset", preset, "-crf", "20",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                str(seg3),
            ],
            check=True,
        )
    else:
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-ss", f"{freeze_t:.3f}", "-t", f"{p3_dur:.3f}", "-i", str(source_video),
                "-loop", "1", "-t", "0.6", "-i", str(mask_png),
                "-loop", "1", "-t", f"{p3_dur:.3f}", "-i", str(hud_reveal_png),
                "-filter_complex",
                f"{base_vf};"
                f"[1:v]format=rgba,fade=t=out:st=0.05:d=0.45:alpha=1[maskfade];"
                f"[base][maskfade]overlay=x={fx_freeze:.1f}:y={fy_freeze:.1f}:eof_action=pass[rev];"
                f"[rev][2:v]overlay=0:0:enable='gte(t,{vo2_start:.2f})',format=yuv420p[vout];"
                f"[0:a]aresample=48000[aout]",
                "-map", "[vout]", "-map", "[aout]",
                "-t", f"{p3_dur:.3f}",
                "-r", str(FPS), "-c:v", "libx264", "-preset", preset, "-crf", "20",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                str(seg3),
            ],
            check=True,
        )

    # 7. Seamless concat with normalized PTS
    final_mp4 = output_dir / f"{timeline.story_id}.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(seg1),
            "-i", str(seg2),
            "-i", str(seg3),
            "-filter_complex",
            "[0:v]setpts=PTS-STARTPTS[v0];[0:a]asetpts=PTS-STARTPTS[a0];"
            "[1:v]setpts=PTS-STARTPTS[v1];[1:a]asetpts=PTS-STARTPTS[a1];"
            "[2:v]setpts=PTS-STARTPTS[v2];[2:a]asetpts=PTS-STARTPTS[a2];"
            "[v0][a0][v1][a1][v2][a2]concat=n=3:v=1:a=1[vout][aout]",
            "-map", "[vout]", "-map", "[aout]",
            "-r", str(FPS), "-c:v", "libx264", "-preset", preset, "-crf", "20",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart",
            str(final_mp4),
        ],
        check=True,
    )

    total_dur = round(_probe_duration(final_mp4), 2)
    timeline.total_duration = total_dur
    script_path = output_dir / f"{timeline.story_id}_script.json"
    script_path.write_text(timeline.model_dump_json(indent=2), encoding="utf-8")

    result = StoryRenderResult(
        story_id=timeline.story_id,
        video_path=str(final_mp4.resolve()),
        manifest_path=str((output_dir / f"{timeline.story_id}_manifest.json").resolve()),
        script_path=str(script_path.resolve()),
        ass_path=None,
        duration=total_dur,
        file_size_bytes=final_mp4.stat().st_size,
        format=timeline.format,
        social_caption=timeline.social_caption,
        token_usage=timeline.token_usage,
    )
    Path(result.manifest_path).write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return result
