"""Render a tracked crop on the vertical highlight canvas."""

from autoclip.story.models import FramingKeyframe


def framing_filter(points: list[FramingKeyframe]) -> str:
    """Pan over a padded viewport so a wide view can retain the full source."""
    def interpolate(field: str) -> str:
        terms = [f"{getattr(points[0], field):.6f}"]
        for first, last in zip(points, points[1:]):
            start, end = getattr(first, field), getattr(last, field)
            if round(end - start, 6):
                u = f"clip((on/30-{first.time:.6f})/{last.time - first.time:.6f},0,1)"
                terms.append(f"({end - start:.6f})*({u})")
        return "+".join(terms)

    zoom = interpolate("zoom")
    x = f"clip(iw*({interpolate('x')})-iw/zoom/2,0,iw-iw/zoom)"
    y = f"clip(ih*({interpolate('y')})-ih/zoom/2,0,ih-ih/zoom)"
    return (
        "fps=30,scale=2160:1216:force_original_aspect_ratio=decrease,format=yuva420p,"
        "pad=2160:3840:(ow-iw)/2:(oh-ih)/2:color=black@0,"
        f"zoompan=z='{zoom}':x='{x}':y='{y}':d=1:s=1080x1920:fps=30,setsar=1"
    )
