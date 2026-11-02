"""Command Line Interface for AutoClip Studio with Rich terminal UI."""

import sys
import argparse

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn

from autoclip import __version__
from autoclip.core.config import get_settings
from autoclip.core.models import ClipperConfig, AspectRatio, RenderMode
from autoclip.pipeline.orchestrator import PipelineOrchestrator

console = Console()
orchestrator = PipelineOrchestrator()
settings = get_settings()


def cmd_analyze(args):
    """Analyzes YouTube URL and displays ranked highlights in terminal or JSON."""
    cfg = ClipperConfig(subtitle_language=args.sub_lang)

    if args.json:
        job = orchestrator.analyze(args.url, config=cfg)
        print(job.model_dump_json(indent=2))
        if job.error:
            sys.exit(1)
        return

    console.print(Panel(f"[bold cyan]AutoClip Studio v{__version__}[/bold cyan] - Video Signal Analysis", expand=False))

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        transient=True,
    ) as progress:
        progress.add_task(description="Extracting signals & scoring heatmap peaks...", total=None)
        job = orchestrator.analyze(args.url, config=cfg)

    if job.error or not job.metadata:
        console.print(f"[bold red]Analysis Failed:[/bold red] {job.error}")
        sys.exit(1)

    meta = job.metadata
    console.print(f"\n[bold green]✓ Video Found:[/bold green] {meta.title}")
    console.print(f"[dim]Channel:[/dim] {meta.channel} | [dim]Duration:[/dim] {int(meta.duration // 60)}m {int(meta.duration % 60)}s")
    sub_status = f"[green]YES ({meta.subtitle_language})[/green]" if meta.has_subtitles else "[yellow]NO[/yellow]"
    console.print(f"[dim]Signals:[/dim] Heatmap: {'[green]YES[/green]' if meta.has_heatmap else '[yellow]NO (Fallback)[/yellow]'} | "
                  f"Subtitles: {sub_status} | "
                  f"Chapters: [cyan]{len(meta.chapters)}[/cyan] | "
                  f"Comments Analyzed: [cyan]{len(meta.comments_with_timestamps)}[/cyan]")

    # Table of Highlights
    table = Table(title="\n🎯 Ranked Highlight Candidates (Ready to Clip)", show_header=True, header_style="bold magenta")
    table.add_column("#", style="dim", width=4)
    table.add_column("Time Window", style="cyan", width=16)
    table.add_column("Duration", justify="right", width=10)
    table.add_column("Score", justify="right", width=8)
    table.add_column("Tier", justify="center", width=8)
    table.add_column("Transcript Hook Snippet", style="italic")

    for i, cand in enumerate(job.candidates, start=1):
        time_str = f"{int(cand.start_time//60):02d}:{int(cand.start_time%60):02d} - {int(cand.end_time//60):02d}:{int(cand.end_time%60):02d}"
        tier_color = "green" if cand.confidence_tier == "HIGH" else "yellow"
        table.add_row(
            str(i),
            time_str,
            f"{cand.duration:.1f}s",
            f"{cand.composite_score:.2f}",
            f"[{tier_color}]{cand.confidence_tier}[/{tier_color}]",
            cand.transcript_snippet or "(No dialogue transcript)",
        )

    console.print(table)
    console.print(f"\n[dim]To render these into vertical shorts, run:[/dim]")
    console.print(f"[bold]autoclip clip \"{args.url}\" --top {len(job.candidates)}[/bold]\n")


def cmd_clip(args):
    """Runs end-to-end clipping and renders vertical video clips."""
    config = ClipperConfig(
        target_aspect_ratio=AspectRatio(args.aspect),
        render_mode=RenderMode(args.mode),
        top_clips_count=args.top,
        min_clip_duration=args.min_dur,
        max_clip_duration=args.max_dur,
        enable_subtitles=not args.no_subs,
        subtitle_language=args.sub_lang,
        enable_loudnorm=not args.no_loudnorm,
        output_dir=args.out,
        video_bitrate=args.bitrate,
        ffmpeg_preset=args.preset,
    )

    if args.json:
        job = orchestrator.run_pipeline(video_url=args.url, config=config)
        print(job.model_dump_json(indent=2))
        if job.error:
            sys.exit(1)
        return

    console.print(Panel(f"[bold cyan]AutoClip Studio v{__version__}[/bold cyan] - Batch Video Clipper", expand=False))

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
    ) as progress:
        task = progress.add_task(description="Starting pipeline...", total=None)

        def on_progress(p: float, msg: str):
            progress.update(task, description=f"[{int(p*100)}%] {msg}")

        job = orchestrator.run_pipeline(
            video_url=args.url,
            config=config,
            progress_callback=on_progress,
        )

    if job.error:
        console.print(f"\n[bold red]Pipeline Error:[/bold red] {job.error}")
        sys.exit(1)

    console.print(f"\n[bold green]✓ Pipeline Completed Successfully![/bold green]")
    console.print(f"Generated [bold cyan]{len(job.rendered_clips)}[/bold cyan] ready-to-upload clips in [bold]{args.out}[/bold]:\n")

    for i, clip in enumerate(job.rendered_clips, start=1):
        mb = clip.file_size_bytes / (1024 * 1024)
        console.print(f"  {i}. [bold cyan]{clip.title}[/bold cyan] ({clip.duration:.1f}s | {mb:.1f} MB)")
        console.print(f"     Path: [underline]{clip.file_path}[/underline]")
        if clip.transcript:
            console.print(f"     Hook: [dim italic]\"{clip.transcript[:100]}...\"[/dim italic]")
        console.print()


def main():
    parser = argparse.ArgumentParser(description="AutoClip Studio - Enterprise YouTube Highlight & Clipping Engine")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Analyze Command
    p_analyze = subparsers.add_parser("analyze", help="Extract signals and rank highlights without rendering")
    p_analyze.add_argument("url", help="YouTube video URL")
    p_analyze.add_argument("--sub-lang", default=settings.default_sub_lang, help=f"Preferred subtitle language code (default: '{settings.default_sub_lang}')")
    p_analyze.add_argument("--json", action="store_true", help="Output raw JSON instead of terminal tables (ideal for bots/integrations)")
    p_analyze.set_defaults(func=cmd_analyze)

    # Clip Command
    p_clip = subparsers.add_parser("clip", help="Render vertical video clips from YouTube video")
    p_clip.add_argument("url", help="YouTube video URL")
    p_clip.add_argument("--top", type=int, default=settings.default_top_clips, help=f"Number of clips to generate (default: {settings.default_top_clips})")
    p_clip.add_argument("--aspect", choices=["9:16", "1:1", "16:9"], default=settings.default_aspect_ratio, help="Target aspect ratio")
    p_clip.add_argument("--mode", choices=["blur_background", "center_crop", "fit"], default=settings.default_render_mode, help="Reframing mode")
    p_clip.add_argument("--min-dur", type=float, default=settings.default_min_duration, help="Min clip duration (seconds)")
    p_clip.add_argument("--max-dur", type=float, default=settings.default_max_duration, help="Max clip duration (seconds)")
    p_clip.add_argument("--out", default=str(settings.output_dir), help="Output directory")
    p_clip.add_argument("--sub-lang", default=settings.default_sub_lang, help=f"Preferred subtitle language code (default: '{settings.default_sub_lang}')")
    p_clip.add_argument("--bitrate", default=settings.video_bitrate, help=f"Target video bitrate (default: {settings.video_bitrate})")
    p_clip.add_argument("--preset", default=settings.ffmpeg_preset, choices=["ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow"], help=f"FFmpeg encoding preset (default: {settings.ffmpeg_preset})")
    p_clip.add_argument("--no-subs", action="store_true", help="Disable burned stylized subtitles")
    p_clip.add_argument("--no-loudnorm", action="store_true", help="Disable audio loudness normalization")
    p_clip.add_argument("--json", action="store_true", help="Output raw JSON instead of terminal tables (ideal for bots/integrations)")
    p_clip.set_defaults(func=cmd_clip)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

