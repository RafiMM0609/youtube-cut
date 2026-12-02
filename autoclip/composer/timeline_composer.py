"""Multi-scene FFmpeg timeline composer for Next-Gen AI Football Storytelling."""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional

from PIL import Image

from autoclip.composer.football_framing import camera_path
from autoclip.composer.focus_track import framing_filter
from autoclip.composer.podcast_explainer import render_podcast_explainer_story
from autoclip.composer.tunnel_vision import render_tunnel_vision_story
from autoclip.composer.player_focus import build_player_focus
from autoclip.composer.story_subtitles import StorySubtitleGenerator
from autoclip.core.config import get_settings
from autoclip.processor.ffmpeg_builder import FFmpegBuilder
from autoclip.processor.stream_downloader import StreamDownloader
from autoclip.story.models import (
    BeatRole,
    EditorialCardSpec,
    SceneBeat,
    SfxCue,
    StoryFormat,
    StoryRenderResult,
    StoryTimeline,
    TacticalSceneSpec,
    VisualKind,
)
from autoclip.templates.context_card import EditorialCardRenderer
from autoclip.templates.palette import CANVAS_HEIGHT, CANVAS_WIDTH, STORY_PAPER
from autoclip.templates.stat_comparison import StatAndTableRenderer
from autoclip.templates.tactical_board import TacticalBoardRenderer
from autoclip.tts.sfx_generator import ProceduralSfxGenerator
from autoclip.tts.synthesizer import VoiceOverSynthesizer

logger = logging.getLogger(__name__)

_FOOTAGE_BACKGROUND = (
    "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
    "crop=1080:1920,boxblur=25:5,eq=brightness=-0.12,"
    f"drawbox=x=0:y=0:w=iw:h=ih:color=0x{STORY_PAPER[1:]}@0.16:t=fill[bg];"
)
_FOOTAGE_OVERLAY = "[bg][fg]overlay=(W-w)/2:(H-h)/2[reframed];"
_REFRAME_FOOTAGE = _FOOTAGE_BACKGROUND + "[0:v]scale=1080:-2[fg];" + _FOOTAGE_OVERLAY


class TimelineComposer:
    """Composes a StoryTimeline into a 1080x1920 30fps broadcast MP4 with VO, SFX, and ASS subtitles."""

    def __init__(
        self,
        temp_dir: Optional[Path] = None,
        stream_downloader: Optional[StreamDownloader] = None,
    ) -> None:
        self.settings = get_settings()
        self.temp_dir = Path(temp_dir) if temp_dir is not None else Path(self.settings.temp_dir)
        self.stream_downloader = stream_downloader or StreamDownloader(temp_dir=self.temp_dir)

    @staticmethod
    def _probe_duration(media_path: Path) -> float:
        """Return media duration in seconds via ffprobe, or 0.0 on failure."""
        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, check=True)
            val = res.stdout.strip()
            return float(val) if val else 0.0
        except Exception:
            return 0.0

    @staticmethod
    def _has_audio_stream(media_path: Path) -> bool:
        """Check whether a media file contains at least one audio stream."""
        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=index",
            "-of",
            "csv=p=0",
            str(media_path),
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, check=True)
            return bool(res.stdout.strip())
        except Exception:
            return False

    @staticmethod
    def _needs_audio_synthesis(timeline: StoryTimeline) -> bool:
        """Determine if any beat lacks synthesized audio on disk or actual_duration."""
        for beat in timeline.beats:
            if beat.actual_duration is None:
                return True
            if beat.narration.strip():
                if not beat.audio_path or not Path(beat.audio_path).is_file():
                    return True
        return False

    def _recompute_timings(self, timeline: StoryTimeline) -> None:
        """Recompute start_time, end_time, and total_duration from beat durations."""
        cursor = 0.0
        for beat in timeline.beats:
            dur = max(0.5, float(beat.actual_duration or beat.target_duration))
            if beat.visual_kind == VisualKind.VIDEO_CLIP and beat.video_clip is not None:
                dur = max(dur, beat.video_clip.end_time - beat.video_clip.start_time)
                if timeline.format == StoryFormat.FOCUS_TRACK:
                    dur = beat.video_clip.end_time - beat.video_clip.start_time
                if beat.video_clip.pause_at is not None:
                    vo_duration = self._probe_duration(Path(beat.audio_path)) if beat.audio_path else 0.0
                    if vo_duration <= 0:
                        raise ValueError(f"Cannot time pause in '{beat.beat_id}' without narration audio.")
                    dur = beat.video_clip.end_time - beat.video_clip.start_time + vo_duration + 0.18
            beat.actual_duration = round(dur, 2)
            beat.start_time = round(cursor, 2)
            cursor = round(cursor + dur, 2)
            beat.end_time = cursor
        timeline.total_duration = round(cursor, 2)

    @staticmethod
    def _encode_image_with_motion(
        image_path: Path,
        output_mp4: Path,
        duration: float,
        zoom_effect: str = "subtle_in",
        preset: str = "veryfast",
    ) -> Path:
        """Encode a 1080x1920 still image into a smooth 30fps MP4 with camera motion."""
        dur = max(0.5, duration)
        effect = (zoom_effect or "subtle_in").strip().lower()

        if effect == "none":
            vf = "scale=1080:1920,setsar=1,format=yuv420p"
        elif effect == "pan_up":
            vf = (
                f"scale=1166:2072,"
                f"crop=1080:1920:(iw-1080)/2:(ih-1920)*(1-min(1\\,t/{dur:.3f})),"
                f"setsar=1,format=yuv420p"
            )
        elif effect == "subtle_out":
            vf = (
                f"scale=w='max(1080\\,trunc(1080*(1.06-0.06*min(1\\,t/{dur:.3f}))/2)*2)'"
                f":h='max(1920\\,trunc(1920*(1.06-0.06*min(1\\,t/{dur:.3f}))/2)*2)':eval=frame,"
                f"crop=1080:1920:(iw-1080)/2:(ih-1920)/2,setsar=1,format=yuv420p"
            )
        elif effect == "fast_punch":
            punch_dur = min(0.55, dur)
            vf = (
                f"scale=w='max(1080\\,trunc(1080*(1+0.10*min(1\\,t/{punch_dur:.3f}))/2)*2)'"
                f":h='max(1920\\,trunc(1920*(1+0.10*min(1\\,t/{punch_dur:.3f}))/2)*2)':eval=frame,"
                f"crop=1080:1920:(iw-1080)/2:(ih-1920)/2,setsar=1,format=yuv420p"
            )
        else:  # subtle_in (default)
            vf = (
                f"scale=w='max(1080\\,trunc(1080*(1+0.06*min(1\\,t/{dur:.3f}))/2)*2)'"
                f":h='max(1920\\,trunc(1920*(1+0.06*min(1\\,t/{dur:.3f}))/2)*2)':eval=frame,"
                f"crop=1080:1920:(iw-1080)/2:(ih-1920)/2,setsar=1,format=yuv420p"
            )

        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-loop",
            "1",
            "-framerate",
            "30",
            "-i",
            str(image_path),
            "-t",
            f"{dur:.3f}",
            "-vf",
            vf,
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(output_mp4),
        ]
        subprocess.run(cmd, check=True)
        return output_mp4

    @staticmethod
    def _render_stat_comparison_video(
        beat: SceneBeat,
        output_mp4: Path,
        duration: float,
        work_dir: Path,
        idx: int,
        preset: str = "veryfast",
    ) -> Path:
        """Stream animated stat comparison frames to FFmpeg at 24fps and output 30fps MP4."""
        assert beat.stat_comparison is not None
        stream_fps = 24
        total_frames = max(1, int(round(duration * stream_fps)))
        anim_frames = max(1, int(round(total_frames * 0.45)))
        frame_png = work_dir / f"stat_frame_{idx:02d}.png"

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
            str(stream_fps),
            "-i",
            "-",
            "-r",
            "30",
            "-t",
            f"{duration:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(output_mp4),
        ]

        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert proc.stdin is not None
        cached_final_bytes: Optional[bytes] = None
        try:
            for frame_idx in range(total_frames):
                prog = min(1.0, frame_idx / anim_frames)
                if prog < 1.0 or cached_final_bytes is None:
                    StatAndTableRenderer.render_stat_comparison(
                        beat.stat_comparison,
                        frame_png,
                        progress=prog,
                    )
                    with Image.open(frame_png) as im:
                        frame_bytes = im.convert("RGB").tobytes()
                    if prog >= 1.0:
                        cached_final_bytes = frame_bytes
                else:
                    frame_bytes = cached_final_bytes
                proc.stdin.write(frame_bytes)
            proc.stdin.close()
            stderr_bytes = proc.stderr.read() if proc.stderr else b""
            rc = proc.wait()
            if rc != 0:
                raise RuntimeError(
                    f"FFmpeg failed encoding stat comparison (code {rc}): "
                    f"{stderr_bytes.decode('utf-8', errors='replace')}"
                )
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()

        return output_mp4

    def _render_editorial_video(
        self,
        beat: SceneBeat,
        timeline: StoryTimeline,
        raw_vis_mp4: Path,
        duration: float,
        preset: str,
        previous_card: EditorialCardSpec | None = None,
        following_card: bool = False,
    ) -> Path:
        """Render an editorial card, using measured VO length for the poster text reveal."""
        spec = beat.editorial_card or EditorialCardSpec(
            kicker=(timeline.club_focus or "SEPAK BOLA").upper(),
            headline=beat.on_screen_text or timeline.title,
            body=beat.narration[:180] if beat.narration else timeline.title,
            accent_color="#F59E0B",
        )
        return EditorialCardRenderer.render_animation_video(
            spec=spec,
            duration=duration,
            output_mp4=raw_vis_mp4,
            role=beat.role,
            zoom_effect=beat.zoom_effect,
            fps=30,
            preset=preset,
            previous_card=previous_card,
            following_card=following_card,
            intro_seconds=0.65 if previous_card is not None else 0.45,
            voice_seconds=(
                self._probe_duration(Path(beat.audio_path))
                if beat.role in (BeatRole.HOOK, BeatRole.ENGAGEMENT) and beat.audio_path
                else None
            ),
        )

    @staticmethod
    def _can_stack_editorial(first: SceneBeat, second: SceneBeat) -> bool:
        return (
            first.role == BeatRole.CONTEXT
            and second.role == BeatRole.ANALYSIS
            and first.visual_kind == second.visual_kind == VisualKind.EDITORIAL_CARD
            and first.editorial_card is not None
            and second.editorial_card is not None
        )

    def _render_editorial_over_footage(
        self,
        timeline: StoryTimeline,
        beat: SceneBeat,
        opening: SceneBeat,
        context: SceneBeat,
        duration: float,
        source_video_path: Path | None,
        output_path: Path,
        idx: int,
        preset: str,
    ) -> None:
        """Continue the opening footage while the editorial cards appear above it."""
        assert opening.video_clip is not None and beat.editorial_card is not None
        assert context.editorial_card is not None
        start = opening.video_clip.end_time + beat.start_time - opening.end_time
        work_dir = output_path.parent
        source, seek = self._resolve_video_source(
            timeline, start, start + duration, source_video_path, work_dir, idx, required=True,
        )
        if source is None or self._probe_duration(source) + 0.05 < seek + duration:
            raise ValueError(
                "Source footage must continue through the editorial cards for pause_hook. "
                "Choose an earlier action or shorten the context and analysis narration."
            )
        top = EditorialCardRenderer.render_footage_card(
            context.editorial_card, work_dir / f"context_card_{idx:02d}.png",
        )
        inputs = ["-ss", f"{seek:.3f}", "-t", f"{duration:.3f}", "-i", str(source), "-i", str(top)]
        graph = _REFRAME_FOOTAGE
        if beat.role == BeatRole.ANALYSIS:
            lower = EditorialCardRenderer.render_footage_card(
                beat.editorial_card, work_dir / f"analysis_card_{idx:02d}.png",
            )
            inputs.extend(["-i", str(lower)])
            graph += (
                "[reframed][1:v]overlay=68:108[upper];"
                "[upper][2:v]overlay=68:y='325+55*pow(1-min(t/0.56,1),3)'[cards];"
            )
        else:
            graph += "[reframed][1:v]overlay=68:y='108+38*pow(1-min(t/0.42,1),3)'[cards];"
        graph += "[cards]fps=30,setsar=1,format=yuv420p[v]"
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-filter_complex_threads", "3", *inputs,
            "-filter_complex", graph, "-map", "[v]", "-an", "-c:v", "libx264",
            "-preset", preset, str(output_path),
        ], check=True)

    def _resolve_video_source(
        self,
        timeline: StoryTimeline,
        start_time: float,
        end_time: float,
        source_video_path: Optional[Path],
        work_dir: Path,
        idx: int,
        *,
        required: bool = False,
    ) -> tuple[Optional[Path], float]:
        """Resolve local or downloaded source clip and return (path, seek_start_sec)."""
        if source_video_path is not None and Path(source_video_path).is_file():
            src = Path(source_video_path)
            seek_start = max(0.0, start_time)
            if not required:
                src_dur = self._probe_duration(src)
                if src_dur > 0.0 and seek_start >= src_dur:
                    seek_start = 0.0
            return src, seek_start

        if timeline.source_url:
            dl_path = work_dir / f"dl_clip_{idx:02d}.mp4"
            try:
                downloaded = self.stream_downloader.download_section(
                    timeline.source_url,
                    max(0.0, start_time),
                    max(start_time + 1.0, end_time),
                    dl_path,
                )
                if downloaded.is_file():
                    return downloaded, 0.0
            except Exception as exc:
                if required:
                    raise ValueError(f"Could not download original footage for beat {idx}: {exc}") from exc
                logger.warning("Failed downloading section for beat %d: %s", idx, exc)

        return None, 0.0

    def _render_video_clip_visual(
        self,
        beat: SceneBeat,
        timeline: StoryTimeline,
        raw_vis_mp4: Path,
        duration: float,
        source_video_path: Optional[Path],
        work_dir: Path,
        idx: int,
        preset: str,
    ) -> Optional[Path]:
        """Render 9:16 blur_background video clip with top banner overlay and optional extracted audio."""
        assert beat.video_clip is not None
        clip_src, seek_start = self._resolve_video_source(
            timeline=timeline,
            start_time=beat.video_clip.start_time,
            end_time=beat.video_clip.end_time,
            source_video_path=source_video_path,
            work_dir=work_dir,
            idx=idx,
            required=True,
        )
        if clip_src is None:
            raise ValueError(f"Original footage is unavailable for beat '{beat.beat_id}'.")

        src_dur = self._probe_duration(clip_src)
        req_dur = beat.video_clip.end_time - beat.video_clip.start_time
        if src_dur <= seek_start or src_dur + 0.10 < seek_start + req_dur:
            raise ValueError(f"Original footage for beat '{beat.beat_id}' does not cover the requested source range.")
        slice_dur = min(duration, req_dur, src_dur - seek_start)

        pause_at = beat.video_clip.pause_at
        hold = max(0.0, duration - req_dur) if pause_at is not None else 0.0
        banner_inputs = []
        overlay_video = "[reframed]null[with_banner];"
        if timeline.format != StoryFormat.FOCUS_TRACK:
            banner_png = work_dir / f"banner_{idx:02d}.png"
            EditorialCardRenderer.render_top_banner_overlay(
                headline=beat.video_clip.top_banner_text or beat.on_screen_text,
                output_path=banner_png,
            )
            banner_inputs = ["-i", str(banner_png)]
            overlay_video = "[reframed][1:v]overlay=0:0[with_banner];"
        if pause_at is not None:
            cut_frames = round(pause_at * 30)
            hold_frames = round(hold * 30)
            overlay_video = (
                "[reframed]fps=30,split[pre][post];"
                f"[pre]trim=end_frame={cut_frames},setpts=PTS-STARTPTS,"
                f"tpad=stop_mode=clone:stop={hold_frames}[held];"
                f"[post]trim=start_frame={cut_frames},setpts=PTS-STARTPTS[resumed];"
                "[held][resumed]concat=n=2:v=1:a=0[paused];"
                f"[paused][1:v]overlay=0:0:enable='gte(t,{cut_frames / 30:.6f})"
                f"*lt(t,{(cut_frames + hold_frames) / 30:.6f})'[with_banner];"
            )
        pad_dur = max(0.0, duration - slice_dur - hold) + 0.5
        reframe = _REFRAME_FOOTAGE
        focus_filter = ""
        if timeline.format == StoryFormat.FOCUS_TRACK:
            focus = beat.video_clip.player_focus
            points = camera_path(clip_src, seek_start, slice_dur, beat.video_clip.framing, focus=focus)
            foreground = "[0:v]"
            if focus is not None:
                banner_inputs, focus_filter = build_player_focus(focus, work_dir, idx)
                foreground = "[focused]"
            if any(point.zoom > 1.001 for point in points):
                reframe = _FOOTAGE_BACKGROUND + f"{foreground}{framing_filter(points)}[fg];" + _FOOTAGE_OVERLAY
            elif focus is not None:
                reframe = _FOOTAGE_BACKGROUND + f"{foreground}scale=1080:-2[fg];" + _FOOTAGE_OVERLAY
        filter_complex = (
            focus_filter + reframe + overlay_video +
            f"[with_banner]fps=30,tpad=stop_mode=clone:stop_duration={pad_dur:.3f},"
            f"trim=duration={duration:.3f},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[v_out]"
        )
        filter_args = ["-filter_complex", filter_complex]
        if reframe != _REFRAME_FOOTAGE:
            # Per-clip camera expressions can exceed the Windows argument limit.
            filter_path = work_dir / f"reframe_{idx:02d}.ffgraph"
            filter_path.write_text(filter_complex, encoding="ascii")
            filter_args = ["-filter_complex_script", str(filter_path)]

        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{seek_start:.3f}",
            "-t",
            f"{slice_dur:.3f}",
            "-i",
            str(clip_src),
            *banner_inputs,
            *filter_args,
            "-map",
            "[v_out]",
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(raw_vis_mp4),
        ]
        subprocess.run(cmd, check=True)
        if self._probe_duration(raw_vis_mp4) <= 0.0:
            raise ValueError(f"No video frames rendered for original-footage beat '{beat.beat_id}'.")

        if beat.video_clip.keep_original_audio and self._has_audio_stream(clip_src):
            clip_audio_wav = work_dir / f"clip_audio_{idx:02d}.wav"
            audio_cmd = [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{seek_start:.3f}",
                "-t",
                f"{slice_dur:.3f}",
                "-i",
                str(clip_src),
                "-vn",
                "-ar",
                "44100",
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(clip_audio_wav),
            ]
            if pause_at is not None:
                cut = cut_frames / 30
                audio_cmd[-1:-1] = [
                    "-af",
                    f"asplit[pre][post];[pre]atrim=end={cut:.6f},asetpts=PTS-STARTPTS,"
                    f"apad=pad_dur={hold_frames / 30:.6f}[held];"
                    f"[post]atrim=start={cut:.6f},asetpts=PTS-STARTPTS[resumed];"
                    "[held][resumed]concat=n=2:v=0:a=1",
                ]
            subprocess.run(audio_cmd, check=True)
            if clip_audio_wav.is_file():
                return clip_audio_wav

        return None

    def _render_freeze_callout_visual(
        self,
        beat: SceneBeat,
        timeline: StoryTimeline,
        raw_vis_mp4: Path,
        duration: float,
        source_video_path: Optional[Path],
        work_dir: Path,
        idx: int,
        preset: str,
    ) -> Path:
        """Extract or synthesize a base frame, annotate spotlight callout, and encode MP4."""
        assert beat.freeze_callout is not None
        base_png = work_dir / f"freeze_base_{idx:02d}.png"
        annotated_png = work_dir / f"freeze_annotated_{idx:02d}.png"
        ts = max(0.0, beat.freeze_callout.source_timestamp)

        clip_src, seek_start = self._resolve_video_source(
            timeline=timeline,
            start_time=ts,
            end_time=ts + 2.0,
            source_video_path=source_video_path,
            work_dir=work_dir,
            idx=idx,
        )

        extracted = False
        if clip_src is not None:
            try:
                extract_cmd = [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-ss",
                    f"{seek_start:.3f}",
                    "-i",
                    str(clip_src),
                    "-vframes",
                    "1",
                    str(base_png),
                ]
                subprocess.run(extract_cmd, check=True)
                extracted = base_png.is_file() and base_png.stat().st_size > 0
            except Exception as exc:
                logger.warning("Failed extracting freeze frame for beat %d: %s", idx, exc)

        if not extracted:
            pitch_spec = beat.tactical or TacticalSceneSpec(
                headline=beat.on_screen_text or timeline.title,
                home_name=(timeline.club_focus or "HOME")[:12].upper(),
            )
            TacticalBoardRenderer.render_frame(pitch_spec, progress=1.0, output_path=base_png)

        TacticalBoardRenderer.annotate_freeze_frame(
            frame_image_path=base_png,
            spec=beat.freeze_callout,
            output_path=annotated_png,
            headline=beat.on_screen_text,
        )
        return self._encode_image_with_motion(
            annotated_png,
            raw_vis_mp4,
            duration=duration,
            zoom_effect="subtle_in",
            preset=preset,
        )

    @staticmethod
    def _mux_beat_segment(
        raw_vis_mp4: Path,
        seg_mp4: Path,
        duration: float,
        vo_path: Optional[Path],
        sfx_path: Optional[Path],
        clip_audio_path: Optional[Path],
        clip_audio_volume: float,
        preset: str,
        vo_delay_seconds: float = 0.0,
    ) -> Path:
        """Mux visual MP4 with mixed 44.1kHz stereo audio (silent base + VO + SFX + ducked clip)."""
        cmd: List[str] = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(raw_vis_mp4),
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r=44100:cl=stereo:d={duration:.3f}",
        ]

        filter_parts: List[str] = ["[1:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a_base]"]
        mix_inputs: List[str] = ["[a_base]"]
        input_idx = 2

        if vo_path is not None and vo_path.is_file():
            cmd.extend(["-i", str(vo_path)])
            filter_parts.append(
                f"[{input_idx}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"adelay={round(vo_delay_seconds * 1000)}:all=1,volume=1.0[a_vo]"
            )
            mix_inputs.append("[a_vo]")
            input_idx += 1

        if sfx_path is not None and sfx_path.is_file():
            cmd.extend(["-i", str(sfx_path)])
            filter_parts.append(
                f"[{input_idx}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"volume=0.55[a_sfx]"
            )
            mix_inputs.append("[a_sfx]")
            input_idx += 1

        if clip_audio_path is not None and clip_audio_path.is_file() and clip_audio_volume > 0.0:
            cmd.extend(["-i", str(clip_audio_path)])
            filter_parts.append(
                f"[{input_idx}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"volume={clip_audio_volume:.3f}[a_clip]"
            )
            mix_inputs.append("[a_clip]")
            input_idx += 1

        if len(mix_inputs) == 1:
            filter_parts.append(f"{mix_inputs[0]}atrim=0:{duration:.3f},asetpts=PTS-STARTPTS[a_out]")
        else:
            inputs_str = "".join(mix_inputs)
            filter_parts.append(
                f"{inputs_str}amix=inputs={len(mix_inputs)}:duration=longest:normalize=0,"
                f"atrim=0:{duration:.3f},asetpts=PTS-STARTPTS[a_out]"
            )

        cmd.extend([
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "0:v",
            "-map",
            "[a_out]",
            "-t",
            f"{duration:.3f}",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "44100",
            "-ac",
            "2",
            str(seg_mp4),
        ])
        subprocess.run(cmd, check=True)
        return seg_mp4

    def compose(
        self,
        timeline: StoryTimeline,
        output_dir: Path,
        source_video_path: Optional[Path] = None,
        tts_synthesizer: Optional[VoiceOverSynthesizer] = None,
        preset: str = "veryfast",
        video_bitrate: str = "6000k",
        enable_subtitles: bool = True,
        enable_loudnorm: bool = True,
    ) -> StoryRenderResult:
        """Compose a StoryTimeline into a broadcast-ready 1080x1920 30fps MP4 with manifest."""
        if not timeline.beats:
            raise ValueError("StoryTimeline must contain at least one SceneBeat.")
        src_video = Path(source_video_path) if source_video_path is not None else None
        if src_video is not None and not src_video.is_file():
            raise ValueError(f"Local source video file not found: {src_video}")
        timeline.validate_source_footage(has_local_source_video=src_video is not None)

        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        work_dir = self.temp_dir / timeline.story_id
        work_dir.mkdir(parents=True, exist_ok=True)

        try:
            if timeline.format == StoryFormat.TUNNEL_VISION:
                resolved_src = src_video
                if resolved_src is None:
                    opening_clip = timeline.beats[0].video_clip
                    assert opening_clip is not None
                    resolved_src = self._download_clip_segment(
                        source_url=timeline.source_url or "",
                        start_time=opening_clip.start_time,
                        end_time=opening_clip.end_time,
                        work_dir=work_dir,
                    )
                return render_tunnel_vision_story(
                    timeline=timeline,
                    source_video=resolved_src,
                    work_dir=work_dir,
                    output_dir=out_dir,
                    tts_synthesizer=tts_synthesizer,
                    preset=preset,
                    enable_subtitles=enable_subtitles,
                )

            if timeline.format == StoryFormat.PODCAST_EXPLAINER:
                resolved_src = src_video
                if resolved_src is None:
                    opening_clip = timeline.beats[0].video_clip
                    assert opening_clip is not None
                    resolved_src = self._download_clip_segment(
                        source_url=timeline.source_url or "",
                        start_time=opening_clip.start_time,
                        end_time=opening_clip.end_time,
                        work_dir=work_dir,
                    )
                return render_podcast_explainer_story(
                    timeline=timeline,
                    source_video=resolved_src,
                    work_dir=work_dir,
                    output_dir=out_dir,
                    preset=preset,
                    enable_subtitles=enable_subtitles,
                    enable_loudnorm=enable_loudnorm,
                )

            # 1. Audio-driven VO synthesis & beat timing
            if timeline.format != StoryFormat.FOCUS_TRACK and (
                tts_synthesizer is not None or self._needs_audio_synthesis(timeline)
            ):
                synthesizer = tts_synthesizer or VoiceOverSynthesizer()
                synthesizer.populate_timeline_audio(timeline, work_dir / "vo")
            self._recompute_timings(timeline)

            # 2. Render each SceneBeat into a normalized intermediate MP4 segment
            segment_paths: List[Path] = []
            opening = timeline.beats[0]
            continuous_editorial = (
                timeline.format == StoryFormat.PAUSE_HOOK
                and len(timeline.beats) >= 3
                and self._can_stack_editorial(timeline.beats[1], timeline.beats[2])
            )
            for idx, beat in enumerate(timeline.beats, start=1):
                dur = float(beat.actual_duration or beat.target_duration)
                if timeline.format != StoryFormat.FOCUS_TRACK:
                    dur = max(0.5, dur)
                raw_vis_mp4 = work_dir / f"vis_{idx:02d}.mp4"
                seg_mp4 = work_dir / f"seg_{idx:02d}.mp4"
                clip_audio_path: Optional[Path] = None
                clip_audio_volume = 0.0

                if continuous_editorial and idx in (2, 3):
                    self._render_editorial_over_footage(
                        timeline, beat, opening, timeline.beats[1], dur, src_video,
                        raw_vis_mp4, idx, preset,
                    )
                elif beat.visual_kind == VisualKind.TACTICAL_2D and beat.tactical is not None:
                    TacticalBoardRenderer.render_animation_video(
                        beat.tactical,
                        duration=dur,
                        output_mp4=raw_vis_mp4,
                        fps=30,
                        preset=preset,
                    )
                elif beat.visual_kind == VisualKind.STAT_COMPARISON and beat.stat_comparison is not None:
                    self._render_stat_comparison_video(
                        beat,
                        output_mp4=raw_vis_mp4,
                        duration=dur,
                        work_dir=work_dir,
                        idx=idx,
                        preset=preset,
                    )
                elif beat.visual_kind == VisualKind.LEAGUE_TABLE and beat.league_table is not None:
                    table_png = work_dir / f"table_{idx:02d}.png"
                    StatAndTableRenderer.render_league_table(beat.league_table, table_png)
                    self._encode_image_with_motion(
                        table_png,
                        raw_vis_mp4,
                        duration=dur,
                        zoom_effect=beat.zoom_effect,
                        preset=preset,
                    )
                elif beat.visual_kind == VisualKind.VIDEO_CLIP and beat.video_clip is not None:
                    clip_audio_path = self._render_video_clip_visual(
                        beat=beat,
                        timeline=timeline,
                        raw_vis_mp4=raw_vis_mp4,
                        duration=dur,
                        source_video_path=src_video,
                        work_dir=work_dir,
                        idx=idx,
                        preset=preset,
                    )
                    clip_audio_volume = beat.video_clip.original_audio_volume
                elif beat.visual_kind == VisualKind.FREEZE_CALLOUT and beat.freeze_callout is not None:
                    self._render_freeze_callout_visual(
                        beat=beat,
                        timeline=timeline,
                        raw_vis_mp4=raw_vis_mp4,
                        duration=dur,
                        source_video_path=src_video,
                        work_dir=work_dir,
                        idx=idx,
                        preset=preset,
                    )
                else:
                    previous = timeline.beats[idx - 2] if idx > 1 else None
                    following = timeline.beats[idx] if idx < len(timeline.beats) else None
                    self._render_editorial_video(
                        beat=beat,
                        timeline=timeline,
                        raw_vis_mp4=raw_vis_mp4,
                        duration=dur,
                        preset=preset,
                        previous_card=(
                            previous.editorial_card
                            if previous is not None and self._can_stack_editorial(previous, beat)
                            else None
                        ),
                        following_card=following is not None and self._can_stack_editorial(beat, following),
                    )

                sfx_path: Optional[Path] = None
                if timeline.format != StoryFormat.FOCUS_TRACK and beat.sfx != SfxCue.NONE:
                    sfx_path = ProceduralSfxGenerator.generate_sfx(
                        beat.sfx,
                        work_dir / f"sfx_{idx:02d}.wav",
                    )

                vo_path = Path(beat.audio_path) if beat.audio_path and timeline.format != StoryFormat.FOCUS_TRACK else None
                self._mux_beat_segment(
                    raw_vis_mp4=raw_vis_mp4,
                    seg_mp4=seg_mp4,
                    duration=dur,
                    vo_path=vo_path,
                    sfx_path=sfx_path,
                    clip_audio_path=clip_audio_path,
                    clip_audio_volume=clip_audio_volume,
                    preset=preset,
                    vo_delay_seconds=(
                        round(beat.video_clip.pause_at * 30) / 30
                        if beat.visual_kind == VisualKind.VIDEO_CLIP and beat.video_clip
                        and beat.video_clip.pause_at is not None else 0.0
                    ),
                )
                segment_paths.append(seg_mp4)

            # 3. Generate ASS subtitles
            ass_path: Optional[Path] = None
            if enable_subtitles and timeline.format != StoryFormat.FOCUS_TRACK:
                ass_path = out_dir / f"{timeline.story_id}.ass"
                StorySubtitleGenerator.generate_story_ass(timeline, ass_path)

            # 4. Concatenate segments, burn ASS subtitles, apply loudnorm, and encode master MP4
            final_mp4 = out_dir / f"{timeline.story_id}.mp4"
            master_cmd: List[str] = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
            concat_inputs: List[str] = []
            for idx, seg in enumerate(segment_paths):
                master_cmd.extend(["-i", str(seg)])
                concat_inputs.append(f"[{idx}:v][{idx}:a]")

            n_seg = len(segment_paths)
            filter_steps: List[str] = [
                f"{''.join(concat_inputs)}concat=n={n_seg}:v=1:a=1[v_cat][a_cat]"
            ]

            v_out_pad = "[v_cat]"
            if enable_subtitles and ass_path is not None and ass_path.is_file():
                escaped_ass = FFmpegBuilder.escape_filter_path(ass_path)
                filter_steps.append(f"[v_cat]ass='{escaped_ass}'[v_sub]")
                v_out_pad = "[v_sub]"

            a_out_pad = "[a_cat]"
            if enable_loudnorm:
                filter_steps.append(f"{a_out_pad}loudnorm=I=-16:TP=-1.5:LRA=11[a_norm]")
                a_out_pad = "[a_norm]"
            if timeline.format == StoryFormat.FOCUS_TRACK:
                filter_steps.append(f"{a_out_pad}atrim=end={timeline.total_duration:.3f}[a_focus]")
                a_out_pad = "[a_focus]"

            master_cmd.extend([
                "-filter_complex",
                ";".join(filter_steps),
                "-map",
                v_out_pad,
                "-map",
                a_out_pad,
                "-c:v",
                "libx264",
                "-preset",
                preset,
                "-profile:v",
                "high",
                "-level",
                "4.2",
                "-pix_fmt",
                "yuv420p",
                "-b:v",
                video_bitrate,
                "-maxrate",
                "8000k",
                "-bufsize",
                "12000k",
                "-r",
                "30",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                "44100",
                "-ac",
                "2",
                "-movflags",
                "+faststart",
                str(final_mp4),
            ])
            subprocess.run(master_cmd, check=True)

            # 5. Persist script JSON and render manifest JSON
            final_dur = self._probe_duration(final_mp4) or timeline.total_duration
            file_size = final_mp4.stat().st_size

            script_path = out_dir / f"{timeline.story_id}_script.json"
            script_path.write_text(timeline.model_dump_json(indent=2), encoding="utf-8")

            manifest_path = out_dir / f"{timeline.story_id}_manifest.json"
            result = StoryRenderResult(
                story_id=timeline.story_id,
                video_path=str(final_mp4.resolve()),
                manifest_path=str(manifest_path.resolve()),
                script_path=str(script_path.resolve()),
                ass_path=str(ass_path.resolve()) if ass_path is not None else None,
                duration=round(final_dur, 2),
                file_size_bytes=file_size,
                format=timeline.format,
                social_caption=timeline.social_caption,
                token_usage=timeline.token_usage,
            )
            manifest_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
            return result
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
