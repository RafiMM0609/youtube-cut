"""Renderer for the `podcast_explainer` Full-Screen Cutaway preset (HTML5/SVG + 4 Themes).

Features:
- 4 built-in color themes: `swiss_minimal` (default), `editorial_paper`, `dark_neon`,
  and `midnight_emerald`.
- Harmonious full-screen 9:16 speaker view (proportional crop, 0% distortion) interleaved with
  full-screen 1080x1920 motion-graphics cutaways (100% clean full animation).
- Primary renderer: deterministic HTML5/SVG via local Headless Chrome CDP + Web Animations API
  (supports bespoke `svg_markup` per topic plus crisp HTML/SVG templates for `process_flow`,
  `animated_chart`, `takeaway_card`, and `myth_vs_fact`), with automatic Pillow fallback.
- Smooth vertical paper-slide transitions + subtle procedural micro-SFX (whoosh + pop).
"""

from __future__ import annotations

import html
import json
import math
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from autoclip.composer.html_canvas_renderer import (
    can_render_html_canvas,
    capture_html_snapshots,
    render_html_to_mp4,
)
from autoclip.story.models import (
    PodcastExplainerScene,
    PodcastExplainerSpec,
    SfxCue,
    StoryRenderResult,
    StoryTimeline,
)
from autoclip.tts.sfx_generator import ProceduralSfxGenerator

CANVAS_W, CANVAS_H = 1080, 1920
TOP_H = CANVAS_H
FPS = 25

PODCAST_THEMES: Dict[str, Dict[str, Any]] = {
    "swiss_minimal": {
        "bg": "#FAFAFA",
        "dot": "#D4D4D8",
        "ink": "#111827",
        "muted": "#52525B",
        "card": "#FFFFFF",
        "accent": "#2563EB",
        "accent_fg": "#FFFFFF",
        "secondary": "#F43F5E",
        "hl": "#BFDBFE",
        "stroke": "#111827",
        "shadow": "#D4D4D8",
        "bar_track": "#E5E7EB",
        "curve_fill": "rgba(37,99,235,0.12)",
    },
    "editorial_paper": {
        "bg": "#F5F1E8",
        "dot": "#D4CBB8",
        "ink": "#14161A",
        "muted": "#5F5A52",
        "card": "#FFFDF8",
        "accent": "#E04F33",
        "accent_fg": "#FFFFFF",
        "secondary": "#0F766E",
        "hl": "#FDE047",
        "stroke": "#14161A",
        "shadow": "#14161A",
        "bar_track": "#E4DDD0",
        "curve_fill": "rgba(224,79,51,0.14)",
    },
    "dark_neon": {
        "bg": "#0B0F17",
        "dot": "#233044",
        "ink": "#F8FAFC",
        "muted": "#94A3B8",
        "card": "#141C2B",
        "accent": "#FACC15",
        "accent_fg": "#0B0F17",
        "secondary": "#38BDF8",
        "hl": "rgba(56,189,248,0.34)",
        "stroke": "#334155",
        "shadow": "#000000",
        "bar_track": "#1E293B",
        "curve_fill": "rgba(250,204,21,0.14)",
    },
    "midnight_emerald": {
        "bg": "#071A17",
        "dot": "#134E4A",
        "ink": "#ECFDF5",
        "muted": "#99F6E4",
        "card": "#0D2B26",
        "accent": "#34D399",
        "accent_fg": "#052E16",
        "secondary": "#F59E0B",
        "hl": "rgba(245,158,11,0.38)",
        "stroke": "#115E59",
        "shadow": "#020B0A",
        "bar_track": "#134E4A",
        "curve_fill": "rgba(52,211,153,0.16)",
    },
}


def get_theme(theme_name: str) -> Dict[str, Any]:
    """Resolve a theme dictionary by name, defaulting to `swiss_minimal`."""
    return PODCAST_THEMES.get((theme_name or "").strip().lower(), PODCAST_THEMES["swiss_minimal"])


def _hex_rgb(code: str) -> Tuple[int, int, int]:
    c = code.lstrip("#")
    if len(c) != 6:
        return (17, 24, 39)
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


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


def ease_out_cubic(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return 1.0 - (1.0 - u) ** 3


def ease_out_back(u: float) -> float:
    u = max(0.0, min(1.0, u))
    c1 = 1.55
    c3 = c1 + 1.0
    return 1.0 + c3 * ((u - 1.0) ** 3) + c1 * ((u - 1.0) ** 2)


def make_paper_base(drift_px: int = 0, theme_name: str = "swiss_minimal") -> Image.Image:
    """Create a 1080x1920 themed dot-grid canvas (used for Pillow fallback & unit tests)."""
    t = get_theme(theme_name)
    im = Image.new("RGB", (CANVAS_W, CANVAS_H), _hex_rgb(t["bg"]))
    draw = ImageDraw.Draw(im)
    dot_rgb = _hex_rgb(t["dot"])
    step = 36
    off = drift_px % step
    for y in range(off, CANVAS_H - 16, step):
        for x in range(24, CANVAS_W, step):
            draw.ellipse([x - 2, y - 2, x + 2, y + 2], fill=dot_rgb)
    draw.rectangle([0, CANVAS_H - 10, CANVAS_W, CANVAS_H], fill=_hex_rgb(t["stroke"]))
    return im


def _draw_hard_card(
    draw: ImageDraw.ImageDraw,
    box: Tuple[int, int, int, int],
    fill,
    shadow_color,
    shadow_offset: int = 12,
    radius: int = 22,
    outline=None,
    outline_w: int = 4,
) -> None:
    x1, y1, x2, y2 = box
    draw.rounded_rectangle(
        [x1 + shadow_offset, y1 + shadow_offset, x2 + shadow_offset, y2 + shadow_offset],
        radius=radius,
        fill=shadow_color,
    )
    draw.rounded_rectangle([x1, y1, x2, y2], radius=radius, fill=fill, outline=outline, width=outline_w)


def render_explainer_scene_frame(
    base_paper: Image.Image,
    scene: PodcastExplainerScene,
    t: float,
    total_duration: float,
    fonts: Optional[dict] = None,
    theme_name: str = "swiss_minimal",
) -> Image.Image:
    """Pillow fallback renderer for 1080x1920 themed motion-graphics frames."""
    th = get_theme(theme_name)
    ink = _hex_rgb(th["ink"])
    muted = _hex_rgb(th["muted"])
    card_bg = _hex_rgb(th["card"])
    accent = _hex_rgb(th["accent"])
    accent_fg = _hex_rgb(th["accent_fg"])
    secondary = _hex_rgb(th["secondary"])
    stroke = _hex_rgb(th["stroke"])
    shadow = _hex_rgb(th["shadow"])
    bar_track = _hex_rgb(th["bar_track"])
    hl_rgb = _hex_rgb(th["hl"]) if th["hl"].startswith("#") else accent

    f = fonts or {
        "kicker": _load_font(30, bold=True),
        "title": _load_font(64, bold=True),
        "h2": _load_font(44, bold=True),
        "body": _load_font(36, bold=True),
        "small": _load_font(28, bold=True),
        "num": _load_font(30, bold=True),
    }
    frame = base_paper.copy()
    draw = ImageDraw.Draw(frame)
    local_t = max(0.0, t - scene.start)
    progress = t / max(0.1, total_duration)

    draw.rectangle([0, 0, CANVAS_W, 12], fill=bar_track)
    draw.rectangle([0, 0, int(CANVAS_W * max(0.0, min(1.0, progress))), 12], fill=accent)

    pulse = 1.0 + 0.2 * math.sin(local_t * 6.0)
    r = int(round(10 * pulse))
    draw.ellipse([84 - r, 152 - r, 84 + r, 152 + r], fill=accent)
    draw.text((114, 134), scene.kicker.upper(), font=f["kicker"], fill=accent)

    y = 196
    lines = scene.title_lines[:2]
    hl_p = ease_out_cubic((local_t - 0.25) / 0.55)
    for idx, line in enumerate(lines):
        if idx == len(lines) - 1 and hl_p > 0.02:
            tb = draw.textbbox((72, y), line, font=f["title"])
            sweep_w = int((tb[2] - tb[0] + 20) * hl_p)
            draw.rounded_rectangle([66, tb[3] - 24, 66 + sweep_w, tb[3] + 6], radius=6, fill=hl_rgb)
        draw.text((72, y), line, font=f["title"], fill=ink)
        y += 80

    kind = scene.kind.strip().lower()
    if kind == "process_flow":
        y = 430
        for idx, step in enumerate(scene.steps[:3]):
            raw_u = (local_t - step.appear_at) / 0.52
            if raw_u <= 0.01:
                y += 335
                continue
            sp = ease_out_back(raw_u)
            dy = int((1.0 - sp) * 44)
            bg = accent if step.highlight else card_bg
            fg = accent_fg if step.highlight else ink
            sub_fg = accent_fg if step.highlight else muted
            _draw_hard_card(draw, (72, y + dy, CANVAS_W - 72, y + 235 + dy), bg, shadow, outline=stroke)
            draw.text((116, y + 48 + dy), step.title, font=f["h2"], fill=fg)
            if step.description:
                draw.text((116, y + 122 + dy), step.description, font=f["small"], fill=sub_fg)
            y += 335
    elif kind == "animated_chart":
        _draw_hard_card(draw, (72, 420, CANVAS_W - 72, 880), card_bg, shadow, outline=stroke)
        if scene.curve_label:
            draw.text((116, 454), scene.curve_label.upper(), font=f["small"], fill=muted)
        gx1, gy1, gx2, gy2 = 128, 535, CANVAS_W - 128, 820
        draw.line([(gx1, gy2), (gx2, gy2)], fill=stroke, width=4)
        draw.line([(gx1, gy1), (gx1, gy2)], fill=stroke, width=4)
        curve_p = ease_out_cubic((local_t - 0.2) / 2.6)
        pts = [
            (int(gx1 + (gx2 - gx1) * (i / 40.0)), int(gy2 - (gy2 - gy1 - 20) * ((i / 40.0) ** 1.35)))
            for i in range(41)
            if i / 40.0 <= curve_p
        ]
        if len(pts) >= 2:
            draw.line(pts, fill=accent, width=10)
        _draw_hard_card(draw, (72, 940, CANVAS_W - 72, 1460), card_bg, shadow, outline=stroke)
        by = 1060
        for bar in scene.bars[:2]:
            bp = ease_out_cubic((local_t - bar.appear_at) / 1.35)
            draw.text((116, by), bar.label.upper(), font=f["body"], fill=ink)
            draw.rounded_rectangle([116, by + 56, 936, by + 122], radius=14, fill=bar_track)
            if bp > 0.02:
                col = secondary if bar.color.lower() == "vermilion" else accent
                draw.rounded_rectangle([116, by + 56, 116 + max(28, int(820 * bp)), by + 122], radius=14, fill=col)
            by += 188
    else:
        _draw_hard_card(draw, (72, 435, CANVAS_W - 72, 755), accent, shadow, outline=stroke)
        hy = 520
        for hline in scene.hero_lines[:2]:
            draw.text((116, hy), hline.upper(), font=f["title"], fill=accent_fg)
            hy += 82
        y = 835
        for bullet in scene.bullets[:2]:
            _draw_hard_card(draw, (72, y, CANVAS_W - 72, y + 230), card_bg, shadow, outline=stroke)
            draw.text((116, y + 54), bullet.title.upper(), font=f["h2"], fill=ink)
            if bullet.description:
                draw.text((116, y + 128), bullet.description, font=f["small"], fill=muted)
            y += 280
    return frame


def _render_scene_html_body(scene: PodcastExplainerScene, idx: int) -> str:
    """Build crisp 1080x1920 HTML5/SVG markup for one scene."""
    esc = html.escape
    kind = scene.kind.strip().lower()
    title_html = ""
    tlines = scene.title_lines[:2]
    for i, ln in enumerate(tlines):
        if i == len(tlines) - 1:
            title_html += f'<span class="hl-mark">{esc(ln)}</span>'
        else:
            title_html += f"{esc(ln)}<br>"

    if scene.svg_markup:
        pills_html = ""
        if scene.footer_pills:
            items = []
            for p_idx, pill in enumerate(scene.footer_pills[:2]):
                cls = "pill-tag accent" if pill.highlight else "pill-tag"
                delay = f"{0.45 + p_idx * 0.45:.2f}s"
                items.append(
                    f'<div class="{cls}" style="animation-delay:{delay}">'
                    f'<span class="big">{esc(pill.title)}</span>'
                    f'<span class="sub">{esc(pill.description)}</span>'
                    "</div>"
                )
            pills_html = f'<div class="kinetic-footer">{"".join(items)}</div>'
        body = f'<div class="visual-stage">{scene.svg_markup}</div>{pills_html}'
    elif kind == "process_flow":
        cards = []
        for s_idx, step in enumerate(scene.steps[:3]):
            cls = "step-card highlight" if step.highlight else "step-card"
            delay = f"{step.appear_at:.2f}s"
            cards.append(
                f'<div class="{cls}" style="animation-delay:{delay}">'
                f'<div class="step-num">0{s_idx + 1}</div>'
                f'<div class="step-copy"><div class="step-title">{esc(step.title)}</div>'
                f'<div class="step-desc">{esc(step.description)}</div></div>'
                "</div>"
            )
            if s_idx < len(scene.steps[:3]) - 1:
                arr_d = f"{step.appear_at + 0.35:.2f}s"
                cards.append(
                    f'<div class="flow-arrow" style="animation-delay:{arr_d}">'
                    '<svg width="48" height="58" viewBox="0 0 48 58" fill="none">'
                    '<line class="marching-line" x1="24" y1="2" x2="24" y2="42" stroke="var(--t-ink)" stroke-width="6" stroke-dasharray="10 8" stroke-linecap="round"/>'
                    '<polygon points="10,38 38,38 24,56" fill="var(--t-accent)"/>'
                    "</svg></div>"
                )
        body = f'<div class="flow-stack">{"".join(cards)}</div>'
    elif kind == "animated_chart":
        bars_html = []
        for bar in scene.bars[:2]:
            col = "var(--t-secondary)" if bar.color.lower() == "vermilion" else "var(--t-accent)"
            delay = f"{bar.appear_at:.2f}s"
            bars_html.append(
                '<div class="bar-group">'
                f'<div class="bar-label">{esc(bar.label.upper())}</div>'
                '<div class="bar-track">'
                f'<div class="bar-fill" style="background:{col};animation-delay:{delay}">'
                f'<span>{esc(bar.caption.upper())}</span></div></div></div>'
            )
        tag = esc((scene.curve_tag or "PEAK").upper())
        body = (
            '<div class="chart-card">'
            f'<div class="card-kicker">{esc((scene.curve_label or "").upper())}</div>'
            '<svg viewBox="0 0 840 310" width="840" height="310" fill="none">'
            '<line x1="24" y1="275" x2="816" y2="275" stroke="var(--t-stroke)" stroke-width="4"/>'
            '<line x1="24" y1="28" x2="24" y2="275" stroke="var(--t-stroke)" stroke-width="4"/>'
            '<line x1="24" y1="150" x2="816" y2="150" stroke="var(--t-bar-track)" stroke-width="2" stroke-dasharray="8 8"/>'
            '<path class="curve-area" d="M28 270 Q420 235 796 52 L796 275 L28 275 Z" fill="var(--t-curve-fill)"/>'
            '<path class="curve-stroke" d="M28 270 Q420 235 796 52" stroke="var(--t-accent)" stroke-width="11" stroke-linecap="round"/>'
            '<circle class="peak-halo" cx="796" cy="52" r="26" stroke="var(--t-accent)" stroke-width="4"/>'
            '<circle class="peak-dot" cx="796" cy="52" r="14" fill="var(--t-accent)" stroke="var(--t-stroke)" stroke-width="4"/>'
            '<g class="peak-tag">'
            '<rect x="595" y="18" width="184" height="46" rx="12" fill="var(--t-ink)"/>'
            f'<text x="687" y="49" text-anchor="middle" font-family="Segoe UI, sans-serif" font-weight="900" font-size="22" fill="var(--t-bg)">{tag}</text>'
            "</g></svg></div>"
            '<div class="bars-card">'
            f'<div class="card-kicker">{esc((scene.bars_label or "").upper())}</div>'
            f'{"".join(bars_html)}</div>'
        )
    elif kind == "myth_vs_fact":
        myth = esc((scene.hero_lines[0] if scene.hero_lines else "").upper())
        fact = esc((scene.hero_lines[1] if len(scene.hero_lines) > 1 else "").upper())
        desc = esc(scene.bullets[1].description if len(scene.bullets) > 1 else "")
        body = (
            '<div class="myth-card">'
            '<div class="card-kicker" style="color:var(--t-secondary)">✕ MITOS UMUM</div>'
            f'<div class="myth-text">{myth}'
            '<svg class="strike-svg" viewBox="0 0 820 24" preserveAspectRatio="none">'
            '<line class="strike-line" x1="0" y1="12" x2="820" y2="12" stroke="var(--t-secondary)" stroke-width="12" stroke-linecap="round"/></svg></div>'
            "</div>"
            '<div class="fact-card">'
            '<div class="card-kicker" style="color:var(--t-accent-fg);opacity:0.85">✓ FAKTA SEBENARNYA</div>'
            f'<div class="fact-text">{fact}</div>'
            f'<div class="fact-desc">{desc}</div>'
            "</div>"
        )
    else:  # takeaway_card
        h_lines = "".join(
            f'<div class="hero-ln {"sub" if i > 0 else ""}">{esc(ln.upper())}</div>'
            for i, ln in enumerate(scene.hero_lines[:2])
        )
        bullets = []
        for b in scene.bullets[:2]:
            icon = "✕" if b.kind == "x" else "✓"
            bcls = "b-icon x" if b.kind == "x" else "b-icon ok"
            delay = f"{b.appear_at:.2f}s"
            bullets.append(
                f'<div class="bullet-card" style="animation-delay:{delay}">'
                f'<div class="{bcls}">{icon}</div>'
                f'<div class="b-copy"><div class="b-title">{esc(b.title.upper())}</div>'
                f'<div class="b-desc">{esc(b.description)}</div></div></div>'
            )
        body = (
            '<div class="hero-card">'
            f'<div class="card-kicker" style="color:var(--t-accent-fg);opacity:0.85">{esc((scene.hero_kicker or "").upper())}</div>'
            f"{h_lines}</div>"
            f'<div class="bullet-stack">{"".join(bullets)}</div>'
        )

    return (
        f'<div class="scene" id="scene-{idx}">'
        f'<div class="kicker"><span class="k-dot"></span>{esc(scene.kicker.upper())}</div>'
        f'<div class="headline">{title_html}</div>'
        f"{body}</div>"
    )


def build_podcast_explainer_html(
    spec: PodcastExplainerSpec,
    duration: float,
    output_html: Path,
) -> Path:
    """Build a deterministic 1080x1920 HTML5/SVG motion-graphics document for Headless Chrome CDP."""
    t = get_theme(spec.theme)
    scenes_html = "\n".join(_render_scene_html_body(sc, i) for i, sc in enumerate(spec.scenes))
    scene_meta = [{"start": sc.start, "end": sc.end} for sc in spec.scenes]

    doc = f"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8" />
<style>
  :root {{
    --t-bg: {t["bg"]};
    --t-dot: {t["dot"]};
    --t-ink: {t["ink"]};
    --t-muted: {t["muted"]};
    --t-card: {t["card"]};
    --t-accent: {t["accent"]};
    --t-accent-fg: {t["accent_fg"]};
    --t-secondary: {t["secondary"]};
    --t-hl: {t["hl"]};
    --t-stroke: {t["stroke"]};
    --t-shadow: {t["shadow"]};
    --t-bar-track: {t["bar_track"]};
    --t-curve-fill: {t["curve_fill"]};
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px;
    height: 1920px;
    overflow: hidden;
    background: var(--t-bg);
    color: var(--t-ink);
    font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, Arial, sans-serif;
  }}
  .paper-bg {{
    position: absolute;
    inset: 0;
    background-color: var(--t-bg);
    background-image: radial-gradient(var(--t-dot) 2.6px, transparent 2.6px);
    background-size: 38px 38px;
    animation: driftGrid 6s linear infinite;
  }}
  .bottom-edge {{
    position: absolute;
    left: 0; right: 0; bottom: 0;
    height: 12px;
    background: var(--t-stroke);
    z-index: 20;
  }}
  @keyframes driftGrid {{
    from {{ background-position: 0 0; }}
    to {{ background-position: 0 76px; }}
  }}
  .top-progress {{
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 14px;
    background: var(--t-bar-track);
    z-index: 20;
  }}
  .top-progress-fill {{
    height: 100%;
    width: 0%;
    background: var(--t-accent);
  }}
  .scene {{
    position: absolute;
    inset: 0;
    padding: 132px 72px 340px;
    display: none;
    flex-direction: column;
  }}
  .scene.active {{ display: flex; }}

  .kicker {{
    display: inline-flex;
    align-items: center;
    gap: 16px;
    font-size: 30px;
    font-weight: 800;
    letter-spacing: 0.12em;
    color: var(--t-accent);
    margin-bottom: 22px;
  }}
  .k-dot {{
    width: 22px; height: 22px;
    border-radius: 50%;
    background: var(--t-accent);
    animation: pulseDot 1.6s ease-in-out infinite;
  }}
  @keyframes pulseDot {{
    0%, 100% {{ transform: scale(1); }}
    50% {{ transform: scale(1.28); }}
  }}
  .headline {{
    font-size: 68px;
    font-weight: 900;
    line-height: 1.14;
    letter-spacing: -0.02em;
    color: var(--t-ink);
    margin-bottom: 42px;
  }}
  .hl-mark {{
    position: relative;
    display: inline-block;
    z-index: 1;
  }}
  .hl-mark::after {{
    content: "";
    position: absolute;
    left: -8px; right: -8px; bottom: 4px;
    height: 26px;
    background: var(--t-hl);
    border-radius: 8px;
    z-index: -1;
    transform-origin: left center;
    animation: sweepHL 0.65s cubic-bezier(0.22, 1, 0.36, 1) 0.25s both;
  }}
  @keyframes sweepHL {{
    from {{ transform: scaleX(0); }}
    to {{ transform: scaleX(1); }}
  }}

  /* Custom SVG stage + kinetic footer */
  .visual-stage {{
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .visual-stage svg {{
    width: 100%;
    max-width: 880px;
    height: auto;
    max-height: 920px;
  }}
  .kinetic-footer {{
    display: flex;
    gap: 24px;
    margin-top: 26px;
  }}
  .pill-tag {{
    flex: 1;
    background: var(--t-card);
    border: 4px solid var(--t-stroke);
    box-shadow: 10px 10px 0 var(--t-shadow);
    border-radius: 22px;
    padding: 24px 26px;
    text-align: center;
    animation: springPop 0.55s cubic-bezier(0.34, 1.56, 0.64, 1) both;
  }}
  .pill-tag.accent {{ background: var(--t-accent); color: var(--t-accent-fg); }}
  .pill-tag .big {{ display: block; font-size: 36px; font-weight: 900; margin-bottom: 6px; }}
  .pill-tag .sub {{ display: block; font-size: 26px; font-weight: 600; opacity: 0.84; }}

  /* Process Flow */
  .flow-stack {{ display: flex; flex-direction: column; align-items: stretch; gap: 8px; }}
  .step-card {{
    display: flex;
    align-items: center;
    gap: 28px;
    background: var(--t-card);
    border: 4px solid var(--t-stroke);
    box-shadow: 12px 12px 0 var(--t-shadow);
    border-radius: 24px;
    padding: 36px 38px;
    animation: springPop 0.55s cubic-bezier(0.34, 1.56, 0.64, 1) both;
  }}
  .step-card.highlight {{ background: var(--t-accent); color: var(--t-accent-fg); }}
  .step-num {{
    width: 72px; height: 72px;
    border-radius: 50%;
    background: var(--t-ink);
    color: var(--t-bg);
    display: flex; align-items: center; justify-content: center;
    font-size: 32px; font-weight: 900; flex-shrink: 0;
  }}
  .step-card.highlight .step-num {{ background: var(--t-hl); color: #111827; }}
  .step-title {{ font-size: 42px; font-weight: 900; line-height: 1.15; margin-bottom: 10px; }}
  .step-desc {{ font-size: 28px; font-weight: 600; color: var(--t-muted); line-height: 1.3; }}
  .step-card.highlight .step-desc {{ color: var(--t-accent-fg); opacity: 0.9; }}
  .flow-arrow {{
    display: flex; justify-content: center;
    animation: fadeIn 0.35s ease both;
  }}
  .marching-line {{ animation: marchDown 0.8s linear infinite; }}
  @keyframes marchDown {{
    from {{ stroke-dashoffset: 36; }}
    to {{ stroke-dashoffset: 0; }}
  }}

  /* Animated Chart */
  .chart-card, .bars-card {{
    background: var(--t-card);
    border: 4px solid var(--t-stroke);
    box-shadow: 12px 12px 0 var(--t-shadow);
    border-radius: 24px;
    padding: 36px 42px;
    margin-bottom: 36px;
    animation: springPop 0.55s cubic-bezier(0.34, 1.56, 0.64, 1) both;
  }}
  .bars-card {{ animation-delay: 0.3s; }}
  .card-kicker {{
    font-size: 26px; font-weight: 800; letter-spacing: 0.08em;
    color: var(--t-muted); margin-bottom: 22px;
  }}
  .curve-stroke {{
    stroke-dasharray: 920; stroke-dashoffset: 920;
    animation: drawStroke 2.2s cubic-bezier(0.22, 1, 0.36, 1) 0.25s forwards;
  }}
  .curve-area {{ animation: fadeIn 1.4s ease 0.8s both; }}
  .peak-dot, .peak-tag {{
    transform-box: fill-box; transform-origin: center;
    animation: springPop 0.45s cubic-bezier(0.34, 1.56, 0.64, 1) 1.9s both;
  }}
  .peak-halo {{
    transform-box: fill-box; transform-origin: center;
    animation: pulseDot 1.4s ease-in-out 2.0s infinite, fadeIn 0.4s ease 1.9s both;
  }}
  .bar-group {{ margin-bottom: 32px; }}
  .bar-group:last-child {{ margin-bottom: 0; }}
  .bar-label {{ font-size: 32px; font-weight: 900; margin-bottom: 14px; }}
  .bar-track {{
    width: 100%; height: 74px; border-radius: 16px;
    background: var(--t-bar-track); overflow: hidden;
  }}
  .bar-fill {{
    height: 100%; width: 100%; border-radius: 16px;
    display: flex; align-items: center; padding-left: 26px;
    font-size: 26px; font-weight: 800; color: #FFFFFF;
    transform-origin: left center;
    animation: sweepHL 1.3s cubic-bezier(0.22, 1, 0.36, 1) both;
  }}

  /* Myth vs Fact */
  .myth-card, .fact-card {{
    background: var(--t-card);
    border: 4px solid var(--t-stroke);
    box-shadow: 12px 12px 0 var(--t-shadow);
    border-radius: 26px;
    padding: 48px 46px;
    margin-bottom: 42px;
    animation: springPop 0.55s cubic-bezier(0.34, 1.56, 0.64, 1) both;
  }}
  .fact-card {{ background: var(--t-accent); color: var(--t-accent-fg); animation-delay: 1.3s; }}
  .myth-text {{
    position: relative; display: inline-block;
    font-size: 52px; font-weight: 900; color: var(--t-muted);
  }}
  .strike-svg {{
    position: absolute; left: -10px; right: -10px; top: 50%;
    width: calc(100% + 20px); height: 24px; transform: translateY(-50%);
  }}
  .strike-line {{
    stroke-dasharray: 900; stroke-dashoffset: 900;
    animation: drawStroke 0.65s cubic-bezier(0.22, 1, 0.36, 1) 0.85s forwards;
  }}
  .fact-text {{ font-size: 54px; font-weight: 900; line-height: 1.15; margin-bottom: 18px; }}
  .fact-desc {{ font-size: 32px; font-weight: 600; opacity: 0.92; }}

  /* Takeaway */
  .hero-card {{
    background: var(--t-accent); color: var(--t-accent-fg);
    border: 4px solid var(--t-stroke);
    box-shadow: 16px 16px 0 var(--t-shadow);
    border-radius: 26px;
    padding: 46px 46px;
    margin-bottom: 44px;
    animation: springPop 0.55s cubic-bezier(0.34, 1.56, 0.64, 1) both;
  }}
  .hero-ln {{ font-size: 62px; font-weight: 900; line-height: 1.14; }}
  .hero-ln.sub {{ opacity: 0.92; text-decoration: underline; text-decoration-color: var(--t-hl); text-underline-offset: 10px; }}
  .bullet-stack {{ display: flex; flex-direction: column; gap: 32px; }}
  .bullet-card {{
    display: flex; align-items: center; gap: 28px;
    background: var(--t-card);
    border: 4px solid var(--t-stroke);
    box-shadow: 12px 12px 0 var(--t-shadow);
    border-radius: 24px;
    padding: 38px 40px;
    animation: springPop 0.55s cubic-bezier(0.34, 1.56, 0.64, 1) both;
  }}
  .b-icon {{
    width: 72px; height: 72px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 36px; font-weight: 900; color: #FFFFFF; flex-shrink: 0;
  }}
  .b-icon.x {{ background: var(--t-secondary); }}
  .b-icon.ok {{ background: var(--t-accent); }}
  .b-title {{ font-size: 40px; font-weight: 900; margin-bottom: 10px; }}
  .b-desc {{ font-size: 28px; font-weight: 600; color: var(--t-muted); line-height: 1.3; }}

  /* Reusable SVG animation utility classes for custom_svg scenes */
  .draw-stroke {{ stroke-dasharray: 1200; stroke-dashoffset: 1200; animation: drawStroke 1.1s cubic-bezier(0.22, 1, 0.36, 1) forwards; }}
  .steam-path {{ stroke-dasharray: 80; stroke-dashoffset: 80; animation: riseSteam 2.2s ease-in-out infinite; }}
  .steam-2 {{ animation-delay: 0.45s; }}
  .steam-3 {{ animation-delay: 0.9s; }}
  .drop-fall {{ animation: dropAnim 2.4s ease-in-out infinite; transform-origin: center; }}
  .crystal {{ opacity: 0; transform-box: fill-box; transform-origin: center; animation: crystalPop 0.6s cubic-bezier(0.34, 1.56, 0.64, 1) forwards, crystalTwinkle 2.2s ease-in-out 2.2s infinite; }}
  .mercury-fill {{ transform-box: fill-box; transform-origin: bottom center; animation: scaleUpY 2.4s cubic-bezier(0.22, 1, 0.36, 1) 0.2s both; }}
  .liquid-rise {{ transform-box: fill-box; transform-origin: bottom center; animation: scaleUpY 1.8s cubic-bezier(0.22, 1, 0.36, 1) 0.9s both; }}
  .bubble-up {{ animation: bubbleFloat 2.0s ease-in-out infinite; }}
  .heat-wave {{ animation: heatPulse 1.5s ease-in-out infinite; }}
  .pop-in {{ transform-box: fill-box; transform-origin: center; animation: springPop 0.55s cubic-bezier(0.34, 1.56, 0.64, 1) both; }}

  @keyframes drawStroke {{ to {{ stroke-dashoffset: 0; }} }}
  @keyframes fadeIn {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
  @keyframes springPop {{
    from {{ opacity: 0; transform: translateY(34px) scale(0.92); }}
    to {{ opacity: 1; transform: translateY(0) scale(1); }}
  }}
  @keyframes riseSteam {{
    0% {{ stroke-dashoffset: 80; opacity: 0; transform: translateY(14px); }}
    35% {{ opacity: 0.95; }}
    80% {{ stroke-dashoffset: 0; opacity: 0.8; transform: translateY(-28px); }}
    100% {{ stroke-dashoffset: -30; opacity: 0; transform: translateY(-42px); }}
  }}
  @keyframes dropAnim {{
    0% {{ opacity: 0; transform: translateY(-10px) scale(0.7); }}
    25% {{ opacity: 1; transform: translateY(0) scale(1); }}
    65% {{ opacity: 0.9; transform: translateY(8px) scale(0.95); }}
    100% {{ opacity: 0; transform: translateY(-16px) scale(0.5); }}
  }}
  @keyframes crystalPop {{
    0% {{ opacity: 0; transform: scale(0) rotate(-35deg); }}
    100% {{ opacity: 1; transform: scale(1) rotate(0deg); }}
  }}
  @keyframes crystalTwinkle {{
    0%, 100% {{ transform: scale(1); }}
    50% {{ transform: scale(1.22); }}
  }}
  @keyframes scaleUpY {{
    from {{ transform: scaleY(0.08); }}
    to {{ transform: scaleY(1); }}
  }}
  @keyframes bubbleFloat {{
    0% {{ opacity: 0; transform: translateY(16px); }}
    40% {{ opacity: 0.95; }}
    100% {{ opacity: 0; transform: translateY(-34px); }}
  }}
  @keyframes heatPulse {{
    0%, 100% {{ opacity: 0.25; transform: translateX(0); }}
    50% {{ opacity: 1; transform: translateX(6px); }}
  }}
</style>
</head>
<body>
  <div class="paper-bg" id="bg"></div>
  <div class="top-progress"><div class="top-progress-fill" id="prog"></div></div>
  {scenes_html}
  <div class="bottom-edge"></div>
<script>
  const SCENES = {json.dumps(scene_meta)};
  const sceneEls = SCENES.map((_, i) => document.getElementById('scene-' + i));
  const progEl = document.getElementById('prog');
  const bgEl = document.getElementById('bg');

  window.__setTime = function(t, dur) {{
    const pct = Math.max(0, Math.min(100, (t / Math.max(0.1, dur)) * 100));
    progEl.style.width = pct.toFixed(2) + '%';

    let activeIdx = SCENES.length - 1;
    for (let i = 0; i < SCENES.length; i++) {{
      const nextStart = i + 1 < SCENES.length ? SCENES[i + 1].start : Infinity;
      if (t < nextStart - 0.15) {{
        activeIdx = i;
        break;
      }}
    }}

    sceneEls.forEach((el, i) => el.classList.toggle('active', i === activeIdx));
    const localT = Math.max(0, t - SCENES[activeIdx].start);

    // Deterministic seek for background drift + active scene CSS animations
    bgEl.getAnimations().forEach(a => {{ a.pause(); a.currentTime = t * 1000; }});
    const activeEl = sceneEls[activeIdx];
    if (activeEl) {{
      activeEl.getAnimations({{ subtree: true }}).forEach(a => {{
        a.pause();
        a.currentTime = localT * 1000;
      }});
    }}
  }};
  window.__setTime(0, {duration:.3f});
</script>
</body>
</html>
"""
    output_html.parent.mkdir(parents=True, exist_ok=True)
    output_html.write_text(doc, encoding="utf-8")
    return output_html


def build_slide_y_expr(
    windows: List[Tuple[float, float]],
    duration: float,
    trans_dur: float,
    y_closed: float,
    y_open: float,
) -> str:
    """Build a cubic-eased piecewise FFmpeg overlay y-expression for full-screen paper-slide cutaways."""
    pts: List[Tuple[float, float]] = [(0.0, y_closed)]
    for s_in, s_out in windows:
        if s_in > pts[-1][0]:
            pts.append((s_in, y_closed))
        for k in range(1, 7):
            u = k / 6.0
            val = y_closed + (y_open - y_closed) * ease_out_cubic(u)
            pts.append((s_in + u * trans_dur, val))
        if s_out < duration:
            pts.append((s_out, y_open))
            for k in range(1, 7):
                u = k / 6.0
                val = y_open + (y_closed - y_open) * ease_out_cubic(u)
                pts.append((s_out + u * trans_dur, val))

    expr = f"{pts[-1][1]:.1f}"
    for i in range(len(pts) - 2, -1, -1):
        t0, v0 = pts[i]
        t1, v1 = pts[i + 1]
        dt = max(0.001, t1 - t0)
        slope = (v1 - v0) / dt
        seg = f"({v0:.1f}+({slope:.2f})*(t-{t0:.3f}))"
        expr = f"if(lt(t,{t1:.3f}),{seg},{expr})"
    return expr


def make_hook_overlay(path: Path, kicker: str, lines: List[str], theme_name: str = "swiss_minimal") -> Path:
    th = get_theme(theme_name)
    accent_rgb = _hex_rgb(th["accent"])
    accent_fg = _hex_rgb(th["accent_fg"])
    im = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    f_small = _load_font(26, bold=True)
    f_title = _load_font(58, bold=True)
    if kicker:
        kb = draw.textbbox((0, 0), kicker.upper(), font=f_small)
        kw = kb[2] - kb[0]
        draw.rounded_rectangle([72, 195, 72 + kw + 48, 250], radius=10, fill=(*accent_rgb, 245))
        draw.text((96, 206), kicker.upper(), font=f_small, fill=(*accent_fg, 255))
    y = 274
    for ln in lines[:2]:
        for ox, oy in ((-3, 0), (3, 0), (0, -3), (0, 3), (4, 6)):
            draw.text((72 + ox, y + oy), ln, font=f_title, fill=(0, 0, 0, 215))
        draw.text((72, y), ln, font=f_title, fill=(255, 255, 255, 255))
        y += 70
    im.save(path)
    return path


def _write_ass_subtitles(ass_path: Path, spec: PodcastExplainerSpec) -> None:
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: PodSub,Segoe UI,48,&H00FFFFFF,&H0000FFFF,&H0014161A,&H90000000,-1,0,0,0,100,100,0,0,1,5,2,2,60,60,165,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    def fmt_ts(sec: float) -> str:
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = sec % 60
        return f"{h}:{m:02d}:{s:05.2f}"

    lines = [header]
    for cue in spec.subtitles:
        escaped = cue.text.replace("\n", "\\N")
        lines.append(f"Dialogue: 0,{fmt_ts(cue.start)},{fmt_ts(cue.end)},PodSub,,0,0,0,,{escaped}\n")
    ass_path.write_text("".join(lines), encoding="utf-8")


def _probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        text=True,
    ).strip()
    return float(out)


def _active_scene_for_time(scenes: List[PodcastExplainerScene], t: float) -> PodcastExplainerScene:
    for idx, sc in enumerate(scenes):
        next_start = scenes[idx + 1].start if idx + 1 < len(scenes) else float("inf")
        if t < next_start - 0.15:
            return sc
    return scenes[-1]


def _collect_sfx_events(spec: PodcastExplainerSpec, duration: float) -> List[Tuple[float, str, float]]:
    events: List[Tuple[float, str, float]] = []
    for sc in spec.scenes:
        if 0.05 < sc.start < duration - 0.2:
            events.append((sc.start, "whoosh", 0.16))
        if 0.05 < sc.end < duration - 0.2:
            events.append((sc.end, "whoosh", 0.13))
        for step in sc.steps[:3]:
            t_ev = sc.start + step.appear_at
            if sc.start + 0.15 < t_ev < sc.end - 0.2:
                events.append((t_ev, "pop", 0.11))
        for bar in sc.bars[:2]:
            t_ev = sc.start + bar.appear_at
            if sc.start + 0.15 < t_ev < sc.end - 0.2:
                events.append((t_ev, "pop", 0.10))
        for bullet in sc.bullets[:2]:
            t_ev = sc.start + bullet.appear_at
            if sc.start + 0.15 < t_ev < sc.end - 0.2:
                events.append((t_ev, "pop", 0.11))
    events.sort(key=lambda x: x[0])
    return events[:16]


def render_podcast_explainer_story(
    timeline: StoryTimeline,
    source_video: Path,
    work_dir: Path,
    output_dir: Path,
    preset: str = "veryfast",
    enable_subtitles: bool = True,
    enable_loudnorm: bool = True,
) -> StoryRenderResult:
    """Render a `podcast_explainer` StoryTimeline as harmonious Full-Screen Speaker <-> Full-Screen HTML5/SVG Animation."""
    opening = timeline.beats[0]
    clip = opening.video_clip
    if clip is None or clip.podcast_explainer is None:
        raise ValueError("podcast_explainer requires video_clip with podcast_explainer spec.")

    spec: PodcastExplainerSpec = clip.podcast_explainer
    start_t = float(clip.start_time)
    duration = max(1.0, float(clip.end_time) - start_t)

    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Full-screen 9:16 speaker (100% proportional crop centered on speaker_crop_x, 0% distortion)
    cx_frac = max(0.0, min(1.0, spec.speaker_crop_x + spec.speaker_crop_w * 0.5))
    full_crop_vf = (
        f"crop=w='min(iw,ih*9/16)':h=ih:"
        f"x='max(0,min(iw-min(iw,ih*9/16),iw*{cx_frac:.4f}-min(iw,ih*9/16)/2))':y=0,"
        f"scale={CANVAS_W}:{CANVAS_H}:flags=lanczos,setsar=1,"
        "drawbox=x=0:y=1540:w=iw:h=380:color=black@0.32:t=fill,format=yuv420p"
    )
    speaker_full = work_dir / "speaker_full.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{start_t:.3f}", "-t", f"{duration:.3f}", "-i", str(source_video),
            "-vf", full_crop_vf,
            "-r", str(FPS), "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-an",
            str(speaker_full),
        ],
        check=True,
    )

    # 2. Full-screen 1080x1920 Animated Canvas (HTML5/SVG via CDP when available, else Pillow fallback)
    full_canvas = work_dir / "full_canvas.mp4"
    active_windows = [
        (max(0.0, sc.start - 0.1), min(duration, sc.end + spec.transition_duration + 0.1))
        for sc in spec.scenes
    ]
    custom_html_path = next((Path(sc.html_path) for sc in spec.scenes if sc.html_path and Path(sc.html_path).is_file()), None)

    if can_render_html_canvas():
        html_file = custom_html_path or build_podcast_explainer_html(spec, duration, work_dir / "canvas_scenes.html")
        render_html_to_mp4(
            html_file,
            full_canvas,
            duration,
            width=CANVAS_W,
            height=CANVAS_H,
            fps=FPS,
            active_windows=active_windows,
            preset=preset,
        )
    else:
        fonts = {
            "kicker": _load_font(30, bold=True),
            "title": _load_font(64, bold=True),
            "h2": _load_font(44, bold=True),
            "body": _load_font(36, bold=True),
            "small": _load_font(28, bold=True),
            "num": _load_font(30, bold=True),
        }
        total_frames = int(round(duration * FPS))
        proc = subprocess.Popen(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "rawvideo", "-pix_fmt", "rgb24",
                "-s", f"{CANVAS_W}x{CANVAS_H}", "-r", str(FPS),
                "-i", "pipe:0",
                "-c:v", "libx264", "-preset", preset, "-crf", "18", "-pix_fmt", "yuv420p",
                str(full_canvas),
            ],
            stdin=subprocess.PIPE,
        )
        assert proc.stdin is not None
        try:
            for idx in range(total_frames):
                t = idx / FPS
                sc = _active_scene_for_time(spec.scenes, t)
                base_paper = make_paper_base(drift_px=int(t * 14), theme_name=spec.theme)
                frame = render_explainer_scene_frame(base_paper, sc, t, duration, fonts=fonts, theme_name=spec.theme)
                proc.stdin.write(frame.tobytes())
        finally:
            proc.stdin.close()
            if proc.wait() != 0:
                raise RuntimeError("Failed to encode podcast_explainer full-screen canvas.")

    # 3. Harmonious full-screen paper-slide expression + opening hook + ASS subtitles + micro-SFX
    windows = [(sc.start, sc.end) for sc in spec.scenes]
    canvas_y_expr = build_slide_y_expr(windows, duration, spec.transition_duration, -float(CANVAS_H), 0.0)

    hook_png = make_hook_overlay(
        work_dir / "hook_overlay.png", spec.hook_kicker, spec.hook_lines, theme_name=spec.theme,
    )
    ass_path: Optional[Path] = None
    sub_filter = ""
    if enable_subtitles and spec.subtitles:
        ass_path = work_dir / "subs.ass"
        _write_ass_subtitles(ass_path, spec)
        ass_escaped = ass_path.resolve().as_posix().replace(":", "\\:")
        sub_filter = f",ass='{ass_escaped}'"

    sfx_events = _collect_sfx_events(spec, duration)
    sfx_inputs: List[str] = []
    sfx_filter_parts: List[str] = []
    sfx_mix_labels: List[str] = ["[a_base]"]
    if sfx_events:
        sfx_dir = work_dir / "sfx"
        whoosh_wav = ProceduralSfxGenerator.generate_sfx(SfxCue.WHOOSH, sfx_dir / "whoosh.wav")
        pop_wav = ProceduralSfxGenerator.generate_sfx(SfxCue.POP, sfx_dir / "pop.wav")
        next_in = 4
        for ev_idx, (ev_t, ev_kind, ev_vol) in enumerate(sfx_events):
            wav_path = whoosh_wav if ev_kind == "whoosh" else pop_wav
            if wav_path is None:
                continue
            sfx_inputs.extend(["-i", str(wav_path)])
            delay_ms = max(0, int(round(ev_t * 1000)))
            lbl = f"[sfx{ev_idx}]"
            sfx_filter_parts.append(
                f"[{next_in}:a]aresample=48000,volume={ev_vol:.2f},adelay={delay_ms}|{delay_ms}{lbl};"
            )
            sfx_mix_labels.append(lbl)
            next_in += 1

    base_audio = (
        "[0:a]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[a_base];"
        if enable_loudnorm
        else "[0:a]aresample=48000[a_base];"
    )
    if len(sfx_mix_labels) > 1:
        audio_graph = (
            base_audio
            + "".join(sfx_filter_parts)
            + "".join(sfx_mix_labels)
            + f"amix=inputs={len(sfx_mix_labels)}:duration=first:normalize=0[aout]"
        )
    else:
        audio_graph = base_audio.replace("[a_base];", "[aout]")

    final_mp4 = output_dir / f"{timeline.story_id}.mp4"
    hook_end = max(0.2, min(duration, float(spec.hook_end)))
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{start_t:.3f}", "-t", f"{duration:.3f}", "-i", str(source_video),
            "-i", str(speaker_full),
            "-i", str(full_canvas),
            "-loop", "1", "-t", f"{hook_end + 0.2:.3f}", "-i", str(hook_png),
            *sfx_inputs,
            "-filter_complex",
            f"[1:v][2:v]overlay=x=0:y='{canvas_y_expr}'[with_canvas];"
            f"[with_canvas][3:v]overlay=0:0:enable='between(t,0.15,{hook_end:.2f})'{sub_filter},format=yuv420p[vout];"
            f"{audio_graph}",
            "-map", "[vout]", "-map", "[aout]",
            "-t", f"{duration:.3f}",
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
        ass_path=str(ass_path.resolve()) if ass_path else None,
        duration=total_dur,
        file_size_bytes=final_mp4.stat().st_size,
        format=timeline.format,
        social_caption=timeline.social_caption,
        token_usage=timeline.token_usage,
    )
    Path(result.manifest_path).write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return result


def render_podcast_preview_sheet(
    timeline: StoryTimeline,
    output_path: Path,
    *,
    work_dir: Optional[Path] = None,
    sample_offset: float = 2.5,
    tile_width: int = 360,
    prefer_html: bool = True,
) -> Dict[str, Any]:
    """Render 1 peak snapshot per `podcast_explainer` scene into a single review contact sheet (~2-3s)."""
    opening = timeline.beats[0]
    clip = opening.video_clip
    if clip is None or clip.podcast_explainer is None:
        raise ValueError("preview-svg requires a podcast_explainer script with video_clip.podcast_explainer.")

    spec: PodcastExplainerSpec = clip.podcast_explainer
    if not spec.scenes:
        raise ValueError("podcast_explainer script has no scenes to preview.")

    duration = max(1.0, float(clip.end_time) - float(clip.start_time))
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(work_dir) if work_dir is not None else out_path.parent / "_preview_svg_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    timestamps: List[float] = []
    for sc in spec.scenes:
        sc_dur = max(0.4, sc.end - sc.start)
        t_pick = min(sc.end - 0.25, sc.start + min(sample_offset, sc_dur * 0.65))
        timestamps.append(round(max(sc.start, t_pick), 2))

    tile_h = int(round(tile_width * CANVAS_H / CANVAS_W))
    tiles: List[Image.Image] = []
    engine = "pillow"

    if prefer_html and can_render_html_canvas():
        html_file = build_podcast_explainer_html(spec, duration, tmp_dir / "preview_scenes.html")
        snap_paths = capture_html_snapshots(
            html_file,
            timestamps,
            duration,
            tmp_dir / "snaps",
            width=CANVAS_W,
            height=CANVAS_H,
        )
        engine = "html_cdp"
        for sp in snap_paths:
            with Image.open(sp) as im:
                tiles.append(im.convert("RGB").resize((tile_width, tile_h), Image.Resampling.LANCZOS))
    else:
        for sc, ts in zip(spec.scenes, timestamps):
            base = make_paper_base(drift_px=int(ts * 14), theme_name=spec.theme)
            frame = render_explainer_scene_frame(base, sc, ts, duration, theme_name=spec.theme)
            tiles.append(frame.resize((tile_width, tile_h), Image.Resampling.LANCZOS))

    n = len(tiles)
    cols = min(4, max(1, n))
    rows = math.ceil(n / cols)
    gutter = 14
    header_h = 34
    sheet_w = cols * tile_width + (cols + 1) * gutter
    sheet_h = rows * (tile_h + header_h) + (rows + 1) * gutter
    sheet = Image.new("RGB", (sheet_w, sheet_h), (14, 16, 20))
    draw = ImageDraw.Draw(sheet)
    lbl_font = _load_font(16, bold=True)

    for idx, (tile, sc, ts) in enumerate(zip(tiles, spec.scenes, timestamps)):
        c = idx % cols
        r = idx // cols
        x = gutter + c * (tile_width + gutter)
        y = gutter + r * (tile_h + header_h + gutter)
        label = f"#{idx + 1:02d} ({ts:.1f}s) {sc.kicker[:26]}"
        draw.text((x + 4, y + 7), label, font=lbl_font, fill=(241, 245, 249))
        sheet.paste(tile, (x, y + header_h))

    sheet.save(out_path, quality=92)
    return {
        "output_path": str(out_path.resolve()),
        "scene_count": n,
        "timestamps": timestamps,
        "theme": spec.theme,
        "engine": engine,
        "cols": cols,
        "rows": rows,
        "tile_size": [tile_width, tile_h],
    }
