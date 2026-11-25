"""Head-to-head stat comparison and simulated league standings table renderers."""

from __future__ import annotations

from pathlib import Path

from PIL import ImageDraw

from autoclip.story.models import LeagueTableSpec, StatComparisonSpec
from autoclip.templates.palette import (
    ACCENT_AMBER,
    ACCENT_BLUE,
    ACCENT_CRIMSON,
    ACCENT_EMERALD,
    ACCENT_ORANGE,
    BG_CARD,
    BG_CARD_ELEVATED,
    BG_SLATE,
    BORDER_SUBTLE,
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
    smoothstep,
    text_size,
    wrap_text,
)

_ZONE_STRIP_COLORS = {
    "champion": ACCENT_AMBER,
    "continental": ACCENT_BLUE,
    "safe": TEXT_MUTED,
    "playoff": ACCENT_ORANGE,
    "relegation": ACCENT_CRIMSON,
}


class StatAndTableRenderer:
    """Renders 1080x1920 head-to-head stat comparisons and league standings cards."""

    @staticmethod
    def _format_num(value: float) -> str:
        """Format numeric stat cleanly without trailing .0 for integers."""
        if abs(value - round(value)) < 1e-6:
            return str(int(round(value)))
        return f"{value:.2f}".rstrip("0").rstrip(".")

    @classmethod
    def render_stat_comparison(
        cls,
        spec: StatComparisonSpec,
        output_path: Path,
        progress: float = 1.0,
    ) -> Path:
        """Render a 1080x1920 head-to-head stat comparison card with opposing dual bars."""
        t_eased = smoothstep(progress)
        img = create_base_canvas(BG_SLATE)
        draw = ImageDraw.Draw(img)

        # Top header (y=110..330)
        kicker_font = get_font(22, bold=True)
        draw_pill(
            draw,
            (SAFE_X_MIN, HEADER_Y_MIN),
            "HEAD-TO-HEAD",
            kicker_font,
            fill=hex_to_rgb(ACCENT_AMBER),
            text_color=hex_to_rgb(BG_SLATE),
            padding_x=18,
            padding_y=7,
            radius=12,
        )

        title_font = get_font(44, bold=True)
        y_hdr = HEADER_Y_MIN + 52
        for line in wrap_text(draw, spec.title, title_font, SAFE_WIDTH)[:2]:
            draw.text((SAFE_X_MIN, y_hdr), line, font=title_font, fill=TEXT_PRIMARY)
            y_hdr += 52

        if spec.subtitle:
            sub_font = get_font(26, bold=False)
            for sline in wrap_text(draw, spec.subtitle, sub_font, SAFE_WIDTH)[:1]:
                draw.text((SAFE_X_MIN, y_hdr + 4), sline, font=sub_font, fill=TEXT_SECONDARY)

        # Left vs Right entity header card (y=340..490)
        card_top = PAYLOAD_Y_MIN + 8
        card_h = 132
        draw.rounded_rectangle(
            [SAFE_X_MIN, card_top, SAFE_X_MAX, card_top + card_h],
            radius=20,
            fill=hex_to_rgb(BG_CARD),
            outline=hex_to_rgb(BORDER_SUBTLE),
            width=2,
        )

        mid_x = (SAFE_X_MIN + SAFE_X_MAX) // 2
        name_font = get_font(32, bold=True)
        team_font = get_font(22, bold=False)

        # Left entity
        draw.text((SAFE_X_MIN + 28, card_top + 26), spec.left_name, font=name_font, fill=TEXT_PRIMARY)
        if spec.left_team:
            draw.text((SAFE_X_MIN + 28, card_top + 74), spec.left_team, font=team_font, fill=TEXT_SECONDARY)

        # Right entity (right-aligned)
        rw, _ = text_size(draw, spec.right_name, name_font)
        draw.text((SAFE_X_MAX - 28 - rw, card_top + 26), spec.right_name, font=name_font, fill=TEXT_PRIMARY)
        if spec.right_team:
            rtw, _ = text_size(draw, spec.right_team, team_font)
            draw.text((SAFE_X_MAX - 28 - rtw, card_top + 74), spec.right_team, font=team_font, fill=TEXT_SECONDARY)

        # Center VS badge
        vs_font = get_font(22, bold=True)
        vs_w, vs_h = text_size(draw, "VS", vs_font)
        draw.rounded_rectangle(
            [mid_x - 32, card_top + 42, mid_x + 32, card_top + 90],
            radius=14,
            fill=hex_to_rgb(BG_CARD_ELEVATED),
            outline=hex_to_rgb(ACCENT_AMBER),
            width=2,
        )
        draw.text((mid_x - vs_w // 2, card_top + 66 - vs_h // 2 - 2), "VS", font=vs_font, fill=ACCENT_AMBER)

        # Metric rows inside payload y=500..1440
        metrics = spec.metrics[:8]
        y_row = card_top + card_h + 26
        available_h = PAYLOAD_Y_MAX - y_row
        row_step = min(114, max(82, available_h // max(1, len(metrics))))

        lbl_font = get_font(24, bold=True)
        val_font = get_font(28, bold=True)
        bar_max_w = (SAFE_WIDTH - 48) // 2 - 10
        bar_h = 22

        win_color = hex_to_rgb(ACCENT_EMERALD)
        lose_color = hex_to_rgb("#334155")
        tie_color = hex_to_rgb(ACCENT_AMBER)

        for item in metrics:
            # Metric label centered
            lw, _ = text_size(draw, item.label.upper(), lbl_font)
            draw.text((mid_x - lw // 2, y_row), item.label.upper(), font=lbl_font, fill=TEXT_SECONDARY)

            # Determine winner
            if abs(item.left_value - item.right_value) < 1e-9:
                l_color = r_color = tie_color
                l_text_c = r_text_c = hex_to_rgb(ACCENT_AMBER)
            else:
                left_wins = (
                    item.left_value > item.right_value
                    if item.higher_is_better
                    else item.left_value < item.right_value
                )
                l_color = win_color if left_wins else lose_color
                r_color = lose_color if left_wins else win_color
                l_text_c = hex_to_rgb(ACCENT_EMERALD) if left_wins else hex_to_rgb(TEXT_PRIMARY)
                r_text_c = hex_to_rgb(TEXT_PRIMARY) if left_wins else hex_to_rgb(ACCENT_EMERALD)

            l_disp = item.left_display or cls._format_num(item.left_value)
            r_disp = item.right_display or cls._format_num(item.right_value)

            draw.text((SAFE_X_MIN + 12, y_row + 2), l_disp, font=val_font, fill=l_text_c)
            rw_val, _ = text_size(draw, r_disp, val_font)
            draw.text((SAFE_X_MAX - 12 - rw_val, y_row + 2), r_disp, font=val_font, fill=r_text_c)

            # Opposing horizontal bars growing outward from center
            bar_y = y_row + 42
            denom = max(abs(item.left_value), abs(item.right_value), 1e-6)
            l_ratio = max(0.06, min(1.0, abs(item.left_value) / denom)) * t_eased
            r_ratio = max(0.06, min(1.0, abs(item.right_value) / denom)) * t_eased

            # Background tracks
            draw.rounded_rectangle(
                [mid_x - 8 - bar_max_w, bar_y, mid_x - 8, bar_y + bar_h],
                radius=8,
                fill=hex_to_rgb(BG_CARD),
            )
            draw.rounded_rectangle(
                [mid_x + 8, bar_y, mid_x + 8 + bar_max_w, bar_y + bar_h],
                radius=8,
                fill=hex_to_rgb(BG_CARD),
            )

            # Active filled bars
            l_w = max(8, int(round(bar_max_w * l_ratio)))
            r_w = max(8, int(round(bar_max_w * r_ratio)))
            draw.rounded_rectangle(
                [mid_x - 8 - l_w, bar_y, mid_x - 8, bar_y + bar_h],
                radius=8,
                fill=l_color,
            )
            draw.rounded_rectangle(
                [mid_x + 8, bar_y, mid_x + 8 + r_w, bar_y + bar_h],
                radius=8,
                fill=r_color,
            )

            y_row += row_step

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out, format="PNG")
        return out

    @classmethod
    def render_league_table(
        cls,
        spec: LeagueTableSpec,
        output_path: Path,
    ) -> Path:
        """Render a 1080x1920 simulated league standings table card."""
        img = create_base_canvas(BG_SLATE)
        draw = ImageDraw.Draw(img)

        # Header (y=110..330)
        kicker_font = get_font(22, bold=True)
        draw_pill(
            draw,
            (SAFE_X_MIN, HEADER_Y_MIN),
            "SIMULASI KLASEMEN",
            kicker_font,
            fill=hex_to_rgb(ACCENT_EMERALD),
            text_color=hex_to_rgb(BG_SLATE),
            padding_x=18,
            padding_y=7,
            radius=12,
        )

        title_font = get_font(44, bold=True)
        y_hdr = HEADER_Y_MIN + 52
        for line in wrap_text(draw, spec.title, title_font, SAFE_WIDTH)[:2]:
            draw.text((SAFE_X_MIN, y_hdr), line, font=title_font, fill=TEXT_PRIMARY)
            y_hdr += 52

        if spec.subtitle:
            sub_font = get_font(26, bold=False)
            for sline in wrap_text(draw, spec.subtitle, sub_font, SAFE_WIDTH)[:1]:
                draw.text((SAFE_X_MIN, y_hdr + 4), sline, font=sub_font, fill=TEXT_SECONDARY)

        # Table container in payload y=340..1450
        tbl_top = PAYLOAD_Y_MIN + 10
        tbl_bot = PAYLOAD_Y_MAX - 10
        draw.rounded_rectangle(
            [SAFE_X_MIN, tbl_top, SAFE_X_MAX, tbl_bot],
            radius=22,
            fill=hex_to_rgb(BG_CARD),
            outline=hex_to_rgb(BORDER_SUBTLE),
            width=2,
        )

        # Column X coordinates
        col_pos = SAFE_X_MIN + 44
        col_club = SAFE_X_MIN + 120
        col_played = SAFE_X_MAX - 280
        col_gd = SAFE_X_MAX - 175
        col_pts = SAFE_X_MAX - 64

        hdr_font = get_font(22, bold=True)
        hdr_y = tbl_top + 24
        draw.text((col_pos, hdr_y), "#", font=hdr_font, fill=TEXT_MUTED)
        draw.text((col_club, hdr_y), "KLUB", font=hdr_font, fill=TEXT_MUTED)
        draw.text((col_played, hdr_y), "M", font=hdr_font, fill=TEXT_MUTED)
        draw.text((col_gd, hdr_y), "SG", font=hdr_font, fill=TEXT_MUTED)
        draw.text((col_pts - 18, hdr_y), "POIN", font=hdr_font, fill=TEXT_MUTED)

        draw.line(
            [(SAFE_X_MIN + 20, tbl_top + 66), (SAFE_X_MAX - 20, tbl_top + 66)],
            fill=hex_to_rgb(BORDER_SUBTLE),
            width=2,
        )

        rows = spec.rows[:12]
        y_row = tbl_top + 80
        legend_h = 64
        avail_h = (tbl_bot - legend_h) - y_row
        row_h = min(84, max(54, avail_h // max(1, len(rows))))

        row_font = get_font(28, bold=True)
        club_font = get_font(28, bold=True)
        num_font = get_font(26, bold=False)

        for row in rows:
            strip_hex = _ZONE_STRIP_COLORS.get(row.zone, TEXT_MUTED)
            strip_rgb = hex_to_rgb(strip_hex)

            if row.highlight:
                draw.rounded_rectangle(
                    [SAFE_X_MIN + 14, y_row + 2, SAFE_X_MAX - 14, y_row + row_h - 6],
                    radius=14,
                    fill=hex_to_rgb(BG_CARD_ELEVATED),
                    outline=hex_to_rgb(ACCENT_AMBER),
                    width=2,
                )

            # Zone left status strip
            draw.rounded_rectangle(
                [SAFE_X_MIN + 22, y_row + 10, SAFE_X_MIN + 30, y_row + row_h - 14],
                radius=4,
                fill=strip_rgb,
            )

            cy = y_row + (row_h - 34) // 2 - 2
            draw.text((col_pos, cy), str(row.position), font=row_font, fill=strip_rgb)
            draw.text((col_club, cy), row.club[:24], font=club_font, fill=TEXT_PRIMARY)
            draw.text((col_played, cy), str(row.played), font=num_font, fill=TEXT_SECONDARY)

            gd_str = f"+{row.goal_diff}" if row.goal_diff > 0 else str(row.goal_diff)
            draw.text((col_gd, cy), gd_str, font=num_font, fill=TEXT_SECONDARY)
            draw.text((col_pts, cy), str(row.points), font=row_font, fill=TEXT_PRIMARY)

            y_row += row_h

        # Zone legend at bottom of table card
        leg_y = tbl_bot - 46
        leg_font = get_font(18, bold=True)
        legend_items = [
            ("JUARA", ACCENT_AMBER),
            ("EROPA", ACCENT_BLUE),
            ("PLAYOFF", ACCENT_ORANGE),
            ("DEGRADASI", ACCENT_CRIMSON),
        ]
        lx = SAFE_X_MIN + 32
        for label, hex_c in legend_items:
            c_rgb = hex_to_rgb(hex_c)
            draw.rounded_rectangle([lx, leg_y + 4, lx + 14, leg_y + 18], radius=3, fill=c_rgb)
            draw.text((lx + 22, leg_y), label, font=leg_font, fill=TEXT_SECONDARY)
            tw, _ = text_size(draw, label, leg_font)
            lx += tw + 54

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out, format="PNG")
        return out
