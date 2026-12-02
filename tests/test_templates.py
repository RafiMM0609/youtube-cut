"""Unit tests for programmatic 1080x1920 sports broadcast visual templates."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from autoclip.story.models import (
    BeatRole,
    EditorialCardSpec,
    FreezeCalloutSpec,
    LeagueTableRow,
    LeagueTableSpec,
    PitchZone,
    PlayerMarker,
    StatComparisonSpec,
    StatMetricItem,
    TacticalArrow,
    TacticalSceneSpec,
)
from autoclip.templates import (
    EditorialCardRenderer,
    StatAndTableRenderer,
    TacticalBoardRenderer,
)


def _sample_tactical_spec() -> TacticalSceneSpec:
    return TacticalSceneSpec(
        headline="Half-Space Terbuka Lebar di Sayap Kanan",
        subheadline="Transisi cepat memaksa bek sayap keluar posisi",
        home_name="TIM MERAH",
        away_name="TIM BIRU",
        home_color="#E11D48",
        away_color="#2563EB",
        ball_start=[35.0, 55.0],
        ball_end=[76.0, 28.0],
        zones=[
            PitchZone(x1=62.0, y1=18.0, x2=88.0, y2=42.0, label="RUANG KOSONG", color="red"),
        ],
        arrows=[
            TacticalArrow(from_x=35.0, from_y=55.0, to_x=76.0, to_y=28.0, style="pass", label="UMPAN"),
            TacticalArrow(from_x=72.0, from_y=52.0, to_x=76.0, to_y=28.0, style="run"),
        ],
        players=[
            PlayerMarker(
                id="p1",
                label="7",
                team="home",
                start_x=72.0,
                start_y=52.0,
                end_x=76.0,
                end_y=28.0,
                highlight=True,
            ),
            PlayerMarker(id="p2", label="8", team="home", start_x=35.0, start_y=55.0),
            PlayerMarker(id="a1", label="3", team="away", start_x=65.0, start_y=36.0, end_x=58.0, end_y=38.0),
        ],
    )


def test_tactical_board_render_frame_progress_difference(tmp_path: Path) -> None:
    spec = _sample_tactical_spec()
    out0 = tmp_path / "frame_0.png"
    out1 = tmp_path / "frame_1.png"

    img0 = TacticalBoardRenderer.render_frame(spec, progress=0.0, output_path=out0)
    img1 = TacticalBoardRenderer.render_frame(spec, progress=1.0, output_path=out1)

    assert img0.size == (1080, 1920)
    assert img1.size == (1080, 1920)
    assert out0.is_file() and out1.is_file()

    diff = ImageChops.difference(img0, img1)
    assert diff.getbbox() is not None, "Expected pixel differences between progress=0.0 and progress=1.0"


def test_tactical_board_render_animation_video(tmp_path: Path) -> None:
    spec = _sample_tactical_spec()
    out_mp4 = tmp_path / "tactical.mp4"

    result = TacticalBoardRenderer.render_animation_video(
        spec,
        duration=1.0,
        output_mp4=out_mp4,
        fps=12,
        preset="ultrafast",
    )
    assert result == out_mp4
    assert out_mp4.is_file() and out_mp4.stat().st_size > 0

    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-of",
            "json",
            str(out_mp4),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    streams = json.loads(probe.stdout)["streams"]
    v_stream = next(s for s in streams if s["codec_type"] == "video")
    assert v_stream["codec_name"] == "h264"
    assert int(v_stream["width"]) == 1080
    assert int(v_stream["height"]) == 1920


def test_freeze_frame_and_contact_sheet(tmp_path: Path) -> None:
    # Generate tiny synthetic 16:9 test video via ffmpeg
    synth_video = tmp_path / "synth.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=2:size=640x360:rate=15",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(synth_video),
        ],
        check=True,
    )

    # Extract a frame for annotate_freeze_frame
    frame_png = tmp_path / "frame.png"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(synth_video),
            "-vframes",
            "1",
            str(frame_png),
        ],
        check=True,
    )

    freeze_out = tmp_path / "freeze_annotated.png"
    freeze_spec = FreezeCalloutSpec(
        source_timestamp=0.5,
        focus_x=60.0,
        focus_y=45.0,
        radius_pct=12.0,
        callout_text="Bek tengah terlambat menutup ruang tembak!",
        arrow_from=[25.0, 25.0],
    )
    TacticalBoardRenderer.annotate_freeze_frame(
        frame_png,
        freeze_spec,
        freeze_out,
        headline="Momen Krusial Gol Pertama",
    )
    assert freeze_out.is_file()
    with Image.open(freeze_out) as fimg:
        assert fimg.size == (1080, 1920)

    sheet_out = tmp_path / "contact_sheet.jpg"
    TacticalBoardRenderer.generate_contact_sheet(synth_video, sheet_out, cols=3, rows=3)
    assert sheet_out.is_file()
    with Image.open(sheet_out) as simg:
        assert simg.size[0] == 1080
        assert simg.size[1] > 0


@pytest.mark.parametrize("role", [BeatRole.HOOK, BeatRole.CONTEXT, BeatRole.ENGAGEMENT])
def test_editorial_card_render_roles(tmp_path: Path, role: BeatRole) -> None:
    spec = EditorialCardSpec(
        kicker="ANALISIS TAKTIK",
        headline="Mengapa Pressing Tinggi Ini Runtuh di Menit ke-70?",
        body="Stamina gelandang bertahan menurun drastis sehingga jarak antar lini melebar.",
        quote_author="Catatan Pertandingan",
        accent_color="#F59E0B",
    )
    out = tmp_path / f"card_{role.value}.png"
    res = EditorialCardRenderer.render_card(spec, out, role=role)
    assert res == out
    assert out.is_file()
    with Image.open(out) as img:
        assert img.size == (1080, 1920)
        assert img.mode == "RGB"


def test_editorial_top_banner_overlay_rgba_transparency(tmp_path: Path) -> None:
    out = tmp_path / "banner.png"
    res = EditorialCardRenderer.render_top_banner_overlay(
        headline="Gol Penentu Kemenangan di Injury Time",
        kicker="KONTEKS KLIP",
        accent_color="#10B981",
        output_path=out,
    )
    assert res == out
    assert out.is_file()
    with Image.open(out) as img:
        assert img.mode == "RGBA"
        assert img.size == (1080, 1920)
        # Center of frame and bottom subtitle area must be fully transparent
        assert img.getpixel((540, 960))[3] == 0
        assert img.getpixel((540, 1600))[3] == 0
        # Top banner region should contain visible text pixels
        assert img.crop((100, 110, 980, 340)).getbbox() is not None


def test_stat_comparison_and_league_table(tmp_path: Path) -> None:
    stat_spec = StatComparisonSpec(
        title="Duel Gelandang Terbaik Musim Ini",
        subtitle="Per 90 menit di kompetisi liga",
        left_name="Pemain A",
        right_name="Pemain B",
        left_team="Klub Merah",
        right_team="Klub Biru",
        metrics=[
            StatMetricItem(label="Umpan Kunci", left_value=2.8, right_value=1.9),
            StatMetricItem(label="Intersep", left_value=1.4, right_value=2.3),
            StatMetricItem(label="Kehilangan Bola", left_value=0.9, right_value=1.6, higher_is_better=False),
        ],
    )
    stat_out = tmp_path / "stat_comp.png"
    StatAndTableRenderer.render_stat_comparison(stat_spec, stat_out, progress=1.0)
    assert stat_out.is_file()
    with Image.open(stat_out) as simg:
        assert simg.size == (1080, 1920)

    table_spec = LeagueTableSpec(
        title="Skenario Klasemen Akhir Pekan Ke-34",
        subtitle="Jika tim tamu mencuri tiga poin penuh",
        rows=[
            LeagueTableRow(position=1, club="Garuda FC", played=34, points=74, goal_diff=32, zone="champion", highlight=True),
            LeagueTableRow(position=2, club="Nusantara Utd", played=34, points=72, goal_diff=28, zone="continental"),
            LeagueTableRow(position=3, club="Elang Biru", played=34, points=65, goal_diff=15, zone="safe"),
            LeagueTableRow(position=16, club="Bintang Timur", played=34, points=31, goal_diff=-14, zone="playoff"),
            LeagueTableRow(position=17, club="Samudra FC", played=34, points=27, goal_diff=-22, zone="relegation"),
        ],
    )
    tbl_out = tmp_path / "league_table.png"
    StatAndTableRenderer.render_league_table(table_spec, tbl_out)
    assert tbl_out.is_file()
    with Image.open(tbl_out) as timg:
        assert timg.size == (1080, 1920)


def test_closing_continues_revealing_text_after_card_entrance() -> None:
    spec = EditorialCardSpec(
        kicker="PILIH MOMENMU",
        headline="Mana yang jadi titik balik?",
        body="Gol penyama atau gol penentu?",
        accent_color="#E11D48",
    )
    early = EditorialCardRenderer.render_frame(spec, role=BeatRole.ENGAGEMENT, voice_progress=0.30)
    late = EditorialCardRenderer.render_frame(spec, role=BeatRole.ENGAGEMENT, voice_progress=0.90)
    changed = ImageChops.difference(early, late)
    assert changed.crop((115, 750, 905, 1260)).getbbox()  # Body and comment prompt.
    assert changed.crop((740, 310, 950, 515)).getbbox()  # Moving question mark.
    assert changed.crop((0, 1460, 1080, 1920)).getbbox() is None


def test_stacked_editorial_keeps_context_fixed_during_analysis_entrance() -> None:
    context = EditorialCardSpec(
        kicker="LIGA CHAMPIONS", headline="Madrid berbalik unggul", body="Madrid 2–1 PSV",
    )
    analysis = EditorialCardSpec(
        kicker="TIGA SENTUHAN", headline="Angkat. Sentuh. Voli.", body="Voli sisi luar kaki.",
    )
    before = EditorialCardRenderer.render_frame(context, following_card=True)
    start = EditorialCardRenderer.render_frame(
        analysis, progress=0.0, role=BeatRole.ANALYSIS, previous_card=context,
    )
    assert ImageChops.difference(before, start).getbbox() is None
    entered = EditorialCardRenderer.render_frame(
        analysis, role=BeatRole.ANALYSIS, previous_card=context,
    )
    changed = ImageChops.difference(before, entered).getbbox()
    assert changed is not None
    assert 440 <= changed[1] < changed[3] < 1420


def test_editorial_card_entrance_animation(tmp_path: Path) -> None:
    spec = EditorialCardSpec(
        kicker="BEDAH TAKTIK",
        headline="Kenapa 4 Bek Tetap Kecolongan?",
        body="Semua pemain terpaku pada bola sehingga ruang di tiang jauh terbuka.",
        accent_color="#E11D48",
    )
    img_early = EditorialCardRenderer.render_frame(spec, progress=0.2, role=BeatRole.CONTEXT)
    img_final = EditorialCardRenderer.render_frame(spec, progress=1.0, role=BeatRole.CONTEXT)
    assert img_early.size == (1080, 1920)
    assert img_final.size == (1080, 1920)
    assert ImageChops.difference(img_early, img_final).getbbox() is not None

    out_mp4 = tmp_path / "card_anim.mp4"
    EditorialCardRenderer.render_animation_video(
        spec,
        duration=1.2,
        output_mp4=out_mp4,
        role=BeatRole.HOOK,
        zoom_effect="fast_punch",
        fps=24,
        preset="ultrafast",
    )
    assert out_mp4.is_file()
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out_mp4)],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(probe.stdout)
    vstream = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert vstream["width"] == 1080
    assert vstream["height"] == 1920
