"""Procedural broadcast SFX generator using FFmpeg lavfi filters."""

import subprocess
from pathlib import Path
from typing import Optional

from autoclip.story.models import SfxCue


class ProceduralSfxGenerator:
    """Generates royalty-free transition sound effects locally with zero external assets."""

    @classmethod
    def generate_sfx(cls, cue: SfxCue, output_path: Path) -> Optional[Path]:
        """Generates a 44.1kHz stereo WAV for the requested SfxCue, or returns None for NONE."""
        if cue == SfxCue.NONE:
            return None

        output_path.parent.mkdir(parents=True, exist_ok=True)

        if cue == SfxCue.WHOOSH:
            filter_graph = (
                "anoisesrc=color=pink:sample_rate=44100:duration=0.45,"
                "bandpass=f=900:width_type=h:w=600,"
                "afade=t=in:st=0:d=0.12,"
                "afade=t=out:st=0.20:d=0.25,"
                "volume=0.6"
            )
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", filter_graph,
                "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
                str(output_path),
            ]
        elif cue == SfxCue.WHISTLE:
            filter_complex = (
                "sine=f=3800:sample_rate=44100:duration=0.55[a];"
                "sine=f=4100:sample_rate=44100:duration=0.55[b];"
                "[a][b]amix=inputs=2:duration=shortest,"
                "tremolo=f=22:d=0.65,"
                "afade=t=in:st=0:d=0.03,"
                "afade=t=out:st=0.40:d=0.15,"
                "volume=0.35[out]"
            )
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-filter_complex", filter_complex,
                "-map", "[out]",
                "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
                str(output_path),
            ]
        elif cue == SfxCue.IMPACT:
            filter_complex = (
                "sine=f=65:sample_rate=44100:duration=0.50,"
                "afade=t=out:st=0.05:d=0.45:curve=exp[sub];"
                "anoisesrc=color=white:sample_rate=44100:duration=0.12,"
                "lowpass=f=450,"
                "afade=t=out:st=0.01:d=0.11:curve=exp,"
                "volume=0.5[hit];"
                "[sub][hit]amix=inputs=2:duration=longest,"
                "volume=0.8[out]"
            )
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-filter_complex", filter_complex,
                "-map", "[out]",
                "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
                str(output_path),
            ]
        elif cue == SfxCue.POP:
            filter_graph = (
                "sine=f=880:sample_rate=44100:duration=0.20,"
                "afade=t=in:st=0:d=0.01,"
                "afade=t=out:st=0.03:d=0.17:curve=exp,"
                "volume=0.45"
            )
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", filter_graph,
                "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
                str(output_path),
            ]
        else:
            raise ValueError(f"Unsupported SfxCue: {cue!r}")

        subprocess.run(cmd, check=True)
        return output_path
