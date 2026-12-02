from PIL import Image, ImageDraw

from autoclip.composer.football_framing import HEIGHT, WIDTH, WIDE, _fit_camera, _pitch_subjects


def test_camera_follows_a_cluster_and_widens_before_a_long_pass():
    image = Image.new("RGB", (WIDTH, HEIGHT), (35, 120, 40))
    draw = ImageDraw.Draw(image)
    draw.rectangle((232, 90, 236, 104), fill=(180, 25, 30))
    draw.rectangle((260, 98, 264, 111), fill=(230, 230, 230))
    draw.rectangle((249, 103, 250, 104), fill=(245, 245, 245))

    cluster = _pitch_subjects(image.tobytes())
    x, _, close_zoom = _fit_camera([cluster])
    assert x > 0.7
    assert close_zoom > 1.4

    draw.rectangle((8, 107, 9, 108), fill=(245, 245, 245))
    downfield = _pitch_subjects(image.tobytes())
    x, _, wide_zoom = _fit_camera([cluster, downfield])
    assert 0.4 < x < 0.6
    assert wide_zoom < close_zoom
    assert x - 0.5 / wide_zoom <= 8 / WIDTH
    assert x + 0.5 / wide_zoom >= 265 / WIDTH
    assert _fit_camera([cluster, None]) == WIDE
