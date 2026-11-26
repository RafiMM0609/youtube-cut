"""Constructs FFmpeg filtergraphs and CLI commands for automated rendering."""

from pathlib import Path
from typing import List, Optional
from autoclip.core.models import AspectRatio, RenderMode, ClipperConfig
from autoclip.templates.palette import STORY_PAPER


class FFmpegBuilder:
    """Generates broadcast-quality FFmpeg commands and filtergraphs."""

    @staticmethod
    def escape_filter_path(path: Path) -> str:
        """Escapes Windows path separators for FFmpeg filter arguments."""
        # FFmpeg filter parser requires forward slashes and escaped colons
        p_str = str(path.resolve()).replace("\\", "/")
        # Escape colon after drive letter: C:/ -> C\:/
        if len(p_str) > 1 and p_str[1] == ":":
            p_str = p_str[0] + "\\:" + p_str[2:]
        return p_str

    @classmethod
    def build_command(
        cls,
        input_video: Path,
        output_video: Path,
        config: ClipperConfig,
        start_time: Optional[float] = None,
        duration: Optional[float] = None,
        ass_subtitle_path: Optional[Path] = None,
    ) -> List[str]:
        """Builds complete FFmpeg execution arguments list."""
        cmd: List[str] = ["ffmpeg", "-y"]

        # Fast seek before input
        if start_time is not None and start_time > 0:
            cmd.extend(["-ss", f"{start_time:.3f}"])

        cmd.extend(["-i", str(input_video)])

        if duration is not None and duration > 0:
            cmd.extend(["-t", f"{duration:.3f}"])

        # Determine target dimensions
        target_w, target_h = 1080, 1920
        if config.target_aspect_ratio == AspectRatio.SQUARE_1_1:
            target_w, target_h = 1080, 1080
        elif config.target_aspect_ratio == AspectRatio.HORIZONTAL_16_9:
            target_w, target_h = 1920, 1080

        # Build Video Filtergraph
        v_filters: List[str] = []
        paper_color = f"0x{STORY_PAPER[1:]}"

        if config.render_mode == RenderMode.BLUR_BACKGROUND:
            # High-end TikTok/Shorts layout: Blurred background + centered foreground video
            fg_scale = f"scale={target_w}:-2"
            bg_scale_crop = (
                f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                f"crop={target_w}:{target_h},"
                f"boxblur=25:5,"
                f"eq=brightness=-0.12,"
                f"drawbox=x=0:y=0:w=iw:h=ih:color={paper_color}@0.16:t=fill"
            )
            v_filters.append(
                f"[0:v]{bg_scale_crop}[bg];"
                f"[0:v]{fg_scale}[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2[composed]"
            )
            current_v_out = "[composed]"
        elif config.render_mode == RenderMode.CENTER_CROP:
            v_filters.append(
                f"[0:v]scale=-2:{target_h},"
                f"crop={target_w}:{target_h}[composed]"
            )
            current_v_out = "[composed]"
        else: # FIT
            v_filters.append(
                f"[0:v]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
                f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color={paper_color}[composed]"
            )
            current_v_out = "[composed]"

        # Add Subtitles if provided
        if config.enable_subtitles and ass_subtitle_path and ass_subtitle_path.exists():
            escaped_ass = cls.escape_filter_path(ass_subtitle_path)
            v_filters.append(f"{current_v_out}ass='{escaped_ass}'[v_out]")
            current_v_out = "[v_out]"

        full_filtergraph = ";".join(v_filters)
        cmd.extend(["-filter_complex", full_filtergraph])
        cmd.extend(["-map", current_v_out])

        # Map audio from source (optional ?)
        cmd.extend(["-map", "0:a?"])

        # Audio Filter: EBU R128 loudness normalization
        if config.enable_loudnorm:
            cmd.extend(["-filter:a", "loudnorm=I=-16:TP=-1.5:LRA=11"])

        # Codec, color space, and encoding optimizations (Tuned for TikTok/Shorts/Reels)
        cmd.extend([
            "-c:v", "libx264",
            "-preset", config.ffmpeg_preset,
            "-profile:v", "high",
            "-level", "4.2",
            "-pix_fmt", "yuv420p",
            "-b:v", config.video_bitrate,
            "-maxrate", "8000k",
            "-bufsize", "12000k",
            "-r", "30",
            "-c:a", "aac",
            "-b:a", config.audio_bitrate,
            "-ar", "44100",
            "-ac", "2",
            "-movflags", "+faststart",
            str(output_video),
        ])

        return cmd
