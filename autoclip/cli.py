"""Command Line Interface for AutoClip Studio with Rich terminal UI."""

import sys
import argparse
from pathlib import Path
from typing import Optional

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
from autoclip.processor.wormhole_sender import WormholeSender
from autoclip.integrations.tebar import TebarClient, TebarAPIError

console = Console()
orchestrator = PipelineOrchestrator()
settings = get_settings()


def cmd_analyze(args):
    """Analyzes YouTube URL and displays ranked highlights in terminal or JSON."""
    cfg = ClipperConfig(
        subtitle_language=args.sub_lang,
        enable_audio_analysis=not args.no_audio,
    )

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
        progress.add_task(description="Extracting signals & scoring heatmap/audio peaks...", total=None)
        job = orchestrator.analyze(args.url, config=cfg)

    if job.error or not job.metadata:
        console.print(f"[bold red]Analysis Failed:[/bold red] {job.error}")
        sys.exit(1)

    meta = job.metadata
    console.print(f"\n[bold green]✓ Video Found:[/bold green] {meta.title}")
    console.print(f"[dim]Channel:[/dim] {meta.channel} | [dim]Duration:[/dim] {int(meta.duration // 60)}m {int(meta.duration % 60)}s")
    sub_status = f"[green]YES ({meta.subtitle_language})[/green]" if meta.has_subtitles else "[yellow]NO[/yellow]"
    audio_status = (
        f"[green]YES ({len(meta.audio_analysis.samples)} samples)[/green]"
        if meta.has_audio_analysis and meta.audio_analysis
        else "[yellow]NO[/yellow]"
    )
    console.print(f"[dim]Signals:[/dim] Heatmap: {'[green]YES[/green]' if meta.has_heatmap else '[yellow]NO (Fallback)[/yellow]'} | "
                  f"Audio Excitement: {audio_status} | "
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
        enable_audio_analysis=not args.no_audio,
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

    if getattr(args, "wormhole", False) and job.rendered_clips:
        console.print("[bold cyan]🚀 Initiating Wormhole transfer for rendered clips...[/bold cyan]")
        if len(job.rendered_clips) == 1:
            target_to_send = Path(job.rendered_clips[0].file_path)
        else:
            target_to_send = Path(args.out)

        console.print(
            Panel(
                f"[bold cyan]Magic Wormhole Send[/bold cyan]\n"
                f"[dim]Transmitting:[/dim] [bold]{target_to_send}[/bold]\n"
                f"[yellow]On the receiving device, run:[/yellow] [bold green]wormhole receive <code-shown-below>[/bold green]",
                expand=False,
            )
        )
        WormholeSender.send(target_to_send, show_qr=getattr(args, "qr", False))

    if (getattr(args, "tebar", False) or settings.tebar_auto_publish) and job.rendered_clips:
        console.print("[bold cyan]🌐 Publishing rendered clips to Tebar.app...[/bold cyan]")
        tebar = TebarClient()
        if not tebar.is_configured():
            console.print("[bold red]Tebar Error:[/bold red] TEBAR_API_KEY environment variable is not set.")
            console.print("Please set your API key: [yellow]export TEBAR_API_KEY=\"tb_live_...\"[/yellow]")
        else:
            raw_targets = getattr(args, "tebar_target", None)
            targets = [t.strip() for t in raw_targets.split(",") if t.strip()] if raw_targets else None
            schedule_time = getattr(args, "tebar_schedule", None)
            is_draft = getattr(args, "tebar_draft", False)

            for clip in job.rendered_clips:
                caption = getattr(args, "tebar_caption", None)
                if not caption:
                    caption = clip.title
                    if clip.transcript:
                        caption += f"\n\n\"{clip.transcript[:120]}...\"\n\n#shorts #fyp #viral"

                console.print(f"[dim]Uploading clip to Tebar ({'Draft' if is_draft else 'Publish'}):[/dim] [bold]{clip.title}[/bold]...")
                try:
                    res = tebar.publish_clip(
                        file_path=clip.file_path,
                        caption=caption,
                        target_account_ids=targets,
                        scheduled_at=schedule_time,
                        as_draft=is_draft,
                    )
                    post_id = res.get("post", {}).get("id", "N/A")
                    status = res.get("post", {}).get("status", "queued")
                    console.print(f"  [bold green]✓ {'Draft saved' if is_draft else 'Published/Scheduled'} successfully![/bold green] Post ID: [cyan]{post_id}[/cyan] (Status: [yellow]{status}[/yellow])")
                except Exception as e:
                    console.print(f"  [bold red]✗ Failed to publish clip '{clip.title}':[/bold red] {e}")


def cmd_send(args):
    """Sends rendered video clips or output folder securely via Magic Wormhole."""
    target_path: Optional[Path] = None

    if args.path:
        target_path = Path(args.path)
    elif args.all:
        target_path = Path(args.out_dir)
    else:
        # Default: pick newest MP4 clip in output directory
        target_path = WormholeSender.get_latest_rendered_clip(args.out_dir)
        if not target_path:
            # If no single clip found, fallback to output folder
            target_path = Path(args.out_dir)

    if not target_path or not target_path.exists():
        console.print(f"[bold red]Send Failed:[/bold red] Target path does not exist: {target_path}")
        sys.exit(1)

    is_dir = target_path.is_dir()
    target_type = "Folder" if is_dir else "Clip"
    size_str = ""
    if not is_dir:
        size_mb = target_path.stat().st_size / (1024 * 1024)
        size_str = f" ({size_mb:.1f} MB)"

    console.print(
        Panel(
            f"[bold cyan]AutoClip Studio v{__version__}[/bold cyan] - Wormhole Secure Transfer\n"
            f"[dim]Sending {target_type}:[/dim] [bold]{target_path.resolve()}[/bold]{size_str}\n\n"
            f"[yellow]Instructions for receiver machine:[/yellow]\n"
            f"1. Install wormhole: [cyan]pip install magic-wormhole[/cyan] (or [cyan]brew install magic-wormhole[/cyan])\n"
            f"2. Run: [bold green]wormhole receive <code-shown-below>[/bold green]",
            expand=False,
        )
    )

    exit_code = WormholeSender.send(
        path=target_path,
        code=args.code,
        show_qr=args.qr,
    )
    if exit_code != 0 and exit_code != 130:
        sys.exit(exit_code)


def cmd_tebar(args):
    """Manages Tebar.app social media accounts, media uploads, and post publishing."""
    tebar = TebarClient()
    if not tebar.is_configured():
        console.print(
            Panel(
                "[bold red]Tebar.app API Key Missing[/bold red]\n\n"
                "Please set your Tebar API key before running Tebar commands:\n"
                "  [yellow]export TEBAR_API_KEY=\"tb_live_...\"[/yellow]  (Linux/macOS)\n"
                "  [yellow]$env:TEBAR_API_KEY=\"tb_live_...\"[/yellow]      (PowerShell)\n\n"
                "Or obtain an API key at [bold cyan]https://docs.tebar.app[/bold cyan]",
                expand=False,
            )
        )
        sys.exit(1)

    subcmd = getattr(args, "tebar_action", None)

    if not subcmd:
        console.print("[yellow]Usage: autoclip tebar {accounts,upload,post} ...[/yellow]")
        console.print("Run [bold]autoclip tebar --help[/bold] for all available options.")
        return

    if subcmd == "accounts":
        try:
            accounts = tebar.list_accounts()
        except Exception as e:
            console.print(f"[bold red]Failed to retrieve accounts:[/bold red] {e}")
            sys.exit(1)

        if not accounts:
            console.print("[yellow]No social media accounts connected in Tebar.[/yellow]")
            console.print("Connect your TikTok, Instagram, YouTube, etc. accounts on the Tebar dashboard.")
            return

        table = Table(title="Connected Social Accounts (Tebar.app)", show_header=True, header_style="bold magenta")
        table.add_column("Account ID", style="cyan", width=24)
        table.add_column("Platform", style="green", width=16)
        table.add_column("Name / Handle", style="bold")
        table.add_column("Status", style="yellow", width=12)

        for acc in accounts:
            acc_id = str(acc.get("id", "N/A"))
            platform = str(acc.get("platform", "Unknown")).upper()
            name = acc.get("username") or acc.get("name") or acc.get("display_name") or "-"
            status = str(acc.get("status", "active")).capitalize()
            table.add_row(acc_id, platform, name, status)

        console.print(table)

    elif subcmd == "upload":
        target = Path(args.file)
        if not target.exists():
            console.print(f"[bold red]File not found:[/bold red] {args.file}")
            sys.exit(1)

        size_mb = target.stat().st_size / (1024 * 1024)
        console.print(f"Uploading [bold]{target.name}[/bold] ({size_mb:.1f} MB) to Tebar media library...")
        try:
            media_id = tebar.upload_media(target)
            console.print(f"[bold green]✓ Media uploaded successfully![/bold green] Media ID: [bold cyan]{media_id}[/bold cyan]")
        except Exception as e:
            console.print(f"[bold red]Upload failed:[/bold red] {e}")
            sys.exit(1)

    elif subcmd == "post":
        clip_path = None
        if args.file:
            clip_path = Path(args.file)
        elif getattr(args, "latest", False):
            clip_path = WormholeSender.get_latest_rendered_clip(args.out_dir)

        if clip_path and not clip_path.exists():
            console.print(f"[bold red]Clip file not found:[/bold red] {clip_path}")
            sys.exit(1)

        raw_targets = getattr(args, "target", None)
        targets = [t.strip() for t in raw_targets.split(",") if t.strip()] if raw_targets else None
        caption = args.caption or (clip_path.stem.replace("_", " ").title() if clip_path else "New Highlight Clip")
        is_draft = getattr(args, "draft", False)

        console.print(
            Panel(
                f"[bold cyan]Publishing to Tebar.app[/bold cyan]\n"
                f"[dim]Clip:[/dim] [bold]{clip_path or 'No media (text only)'}[/bold]\n"
                f"[dim]Caption:[/dim] {caption}\n"
                f"[dim]Targets:[/dim] {args.target or 'All connected accounts'}\n"
                f"[dim]Mode:[/dim] {'[yellow]Draft (Creator Inbox)[/yellow]' if is_draft else '[green]Direct Publish[/green]'}\n"
                f"[dim]Schedule:[/dim] {args.schedule or 'Immediate'}",
                expand=False,
            )
        )

        try:
            if clip_path:
                res = tebar.publish_clip(
                    file_path=clip_path,
                    caption=caption,
                    target_account_ids=targets,
                    scheduled_at=args.schedule,
                    as_draft=is_draft,
                )
                post_data = res.get("post", {})
            else:
                post_data = tebar.create_post(
                    content=caption,
                    target_account_ids=targets,
                    scheduled_at=args.schedule,
                    as_draft=is_draft,
                )

            post_id = post_data.get("id", "N/A")
            status = post_data.get("status", "queued")
            console.print(f"\n[bold green]✓ Post successfully dispatched to Tebar![/bold green]")
            console.print(f"Post ID: [bold cyan]{post_id}[/bold cyan] | Status: [yellow]{status}[/yellow]")
        except Exception as e:
            console.print(f"[bold red]Post failed:[/bold red] {e}")
            sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="AutoClip Studio - Enterprise YouTube Highlight & Clipping Engine")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Analyze Command
    p_analyze = subparsers.add_parser("analyze", help="Extract signals and rank highlights without rendering")
    p_analyze.add_argument("url", help="YouTube video URL")
    p_analyze.add_argument("--sub-lang", default=settings.default_sub_lang, help=f"Preferred subtitle language code (default: '{settings.default_sub_lang}')")
    p_analyze.add_argument("--no-audio", action="store_true", help="Disable FFmpeg audio excitement analysis")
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
    p_clip.add_argument("--no-audio", action="store_true", help="Disable FFmpeg audio excitement analysis")
    p_clip.add_argument("--wormhole", action="store_true", help="Immediately send rendered clips via Magic Wormhole upon completion")
    p_clip.add_argument("--qr", action="store_true", help="Display ASCII QR code when sending via Wormhole")
    p_clip.add_argument("--tebar", action="store_true", help="Automatically publish rendered clips to connected social accounts on Tebar.app")
    p_clip.add_argument("--tebar-caption", help="Custom caption for Tebar post")
    p_clip.add_argument("--tebar-target", help="Comma-separated target account IDs on Tebar (default: all)")
    p_clip.add_argument("--tebar-schedule", help="Schedule publishing time in ISO 8601 format (e.g. 2026-11-20T10:00:00Z)")
    p_clip.add_argument("--tebar-draft", action="store_true", help="Upload to TikTok/Tebar as draft (Creator Inbox) instead of direct public publish")
    p_clip.add_argument("--json", action="store_true", help="Output raw JSON instead of terminal tables (ideal for bots/integrations)")
    p_clip.set_defaults(func=cmd_clip)

    # Send / Wormhole Command
    p_send = subparsers.add_parser(
        "send",
        aliases=["wormhole"],
        help="Send clips to another device via Magic Wormhole",
        description="Send clips to another device securely via Magic Wormhole",
    )
    p_send.add_argument("path", nargs="?", default=None, help="File or directory to send (defaults to latest clip in output)")
    p_send.add_argument("--out-dir", default=str(settings.output_dir), help=f"Output directory to search for clips (default: '{settings.output_dir}')")
    p_send.add_argument("--all", action="store_true", help="Send entire output directory instead of single latest clip")
    p_send.add_argument("--qr", action="store_true", help="Display ASCII QR code for easy scanning on mobile")
    p_send.add_argument("--code", help="Custom passphrase code")
    p_send.set_defaults(func=cmd_send)

    # Tebar Command
    p_tebar = subparsers.add_parser(
        "tebar",
        help="Distribute clips to social media via Tebar.app",
        description="Tebar.app social media management and publishing integration",
    )
    p_tebar.set_defaults(func=cmd_tebar)
    tebar_sub = p_tebar.add_subparsers(dest="tebar_action")

    p_tb_acc = tebar_sub.add_parser("accounts", help="List connected social media accounts")
    p_tb_acc.set_defaults(func=cmd_tebar)

    p_tb_up = tebar_sub.add_parser("upload", help="Upload video clip to Tebar media library")
    p_tb_up.add_argument("file", help="Path to video file (.mp4)")
    p_tb_up.set_defaults(func=cmd_tebar)

    p_tb_post = tebar_sub.add_parser("post", help="Publish or schedule clip to connected social accounts")
    p_tb_post.add_argument("file", nargs="?", default=None, help="Video clip path to post (optional if --latest is passed)")
    p_tb_post.add_argument("--latest", action="store_true", help="Automatically pick latest rendered clip from output folder")
    p_tb_post.add_argument("--out-dir", default=str(settings.output_dir), help=f"Directory to search for latest clip (default: '{settings.output_dir}')")
    p_tb_post.add_argument("--caption", "-c", help="Post caption / description")
    p_tb_post.add_argument("--target", "-t", help="Comma-separated target account IDs (default: all connected accounts)")
    p_tb_post.add_argument("--schedule", "-s", help="Schedule time in ISO 8601 format (e.g. 2026-11-20T10:00:00Z)")
    p_tb_post.add_argument("--draft", action="store_true", help="Save/upload post as draft (e.g. Creator Inbox draft on TikTok)")
    p_tb_post.set_defaults(func=cmd_tebar)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

