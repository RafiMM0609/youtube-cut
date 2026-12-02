"""Command Line Interface for AutoClip Studio with Rich terminal UI."""

import sys
import json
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
from autoclip.composer.frame_inspector import build_contact_sheet
from autoclip.core.config import get_settings
from autoclip.core.models import ClipperConfig, AspectRatio, RenderMode
from autoclip.director.agent_workflow import AgentStoryHelper
from autoclip.pipeline.orchestrator import PipelineOrchestrator
from autoclip.pipeline.story_orchestrator import StoryOrchestrator
from autoclip.processor.wormhole_sender import WormholeSender
from autoclip.integrations.tebar import TebarClient, TebarAPIError
from autoclip.story.models import StoryTimeline

console = Console()
orchestrator = PipelineOrchestrator()
story_orchestrator = StoryOrchestrator()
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

    elif subcmd == "draft-batch":
        try:
            results = tebar.publish_draft_batch(
                batch_dir=args.batch_dir,
                username=args.account,
                platform=args.platform,
                poll_attempts=args.poll_attempts,
                poll_interval=args.poll_interval,
                output_json=args.out,
            )
        except Exception as e:
            console.print(f"[bold red]Draft batch failed:[/bold red] {e}")
            sys.exit(1)

        if args.json:
            slim = [{k: v for k, v in item.items() if k != "response"} for item in results]
            print(json.dumps(slim, indent=2, ensure_ascii=False))
            return

        table = Table(title=f"Tebar Draft Batch (@{args.account.lstrip('@')})", show_lines=True)
        table.add_column("Story ID", style="cyan")
        table.add_column("Post ID", style="dim")
        table.add_column("Mode", style="yellow")
        table.add_column("Status", style="bold")
        for item in results:
            st = str(item.get("status", "unknown"))
            st_fmt = f"[green]{st}[/green]" if st == "published" else f"[yellow]{st}[/yellow]"
            if st == "failed":
                st_fmt = f"[red]{st}[/red]"
            table.add_row(
                str(item.get("story_id", "-")),
                str(item.get("post_id", "-")),
                ",".join(str(m) for m in item.get("post_mode", [])),
                st_fmt,
            )
        console.print(table)
        saved_to = Path(args.out) if args.out else (Path(args.batch_dir) / "tebar_draft_results.json")
        console.print(f"[dim]Evidence saved to:[/dim] [underline]{saved_to}[/underline]")


def _load_story_inputs(args) -> tuple[Optional[str], Optional[dict]]:
    """Load optional --notes-file and --stats-file inputs for story generation."""
    extra_notes: Optional[str] = None
    if getattr(args, "notes_file", None):
        notes_path = Path(args.notes_file)
        if not notes_path.is_file():
            console.print(f"[bold red]Notes file not found:[/bold red] {notes_path}")
            sys.exit(1)
        extra_notes = notes_path.read_text(encoding="utf-8")

    stats_payload: Optional[dict] = None
    if getattr(args, "stats_file", None):
        stats_path = Path(args.stats_file)
        if not stats_path.is_file():
            console.print(f"[bold red]Stats file not found:[/bold red] {stats_path}")
            sys.exit(1)
        stats_payload = json.loads(stats_path.read_text(encoding="utf-8"))

    return extra_notes, stats_payload


def _print_token_usage_table(token_usage) -> None:
    """Render a dedicated Rich table showing token usage and savings vs 60k baseline."""
    tok_table = Table(
        title="Token Usage & Savings vs 60k Naive Baseline",
        show_header=True,
        header_style="bold cyan",
    )
    tok_table.add_column("Prompt", justify="right")
    tok_table.add_column("Completion", justify="right")
    tok_table.add_column("Total Tokens", justify="right", style="bold")
    tok_table.add_column("Est. Cost USD", justify="right", style="green")
    tok_table.add_column("Savings vs 60k Naive Baseline", justify="right", style="bold green")
    tok_table.add_row(
        f"{token_usage.prompt_tokens:,}",
        f"{token_usage.completion_tokens:,}",
        f"{token_usage.total_tokens:,}",
        f"${token_usage.estimated_cost_usd:.6f}",
        f"{token_usage.savings_percentage:.2f}%",
    )
    console.print(tok_table)


def _publish_story_to_tebar(args, video_path: str, default_caption: str) -> None:
    """Publish a rendered story video to Tebar.app when --tebar is enabled."""
    if not getattr(args, "tebar", False):
        return
    console.print("[bold cyan]🌐 Publishing rendered story to Tebar.app...[/bold cyan]")
    tebar = TebarClient()
    if not tebar.is_configured():
        console.print("[bold red]Tebar Error:[/bold red] TEBAR_API_KEY environment variable is not set.")
        console.print("Please set your API key: [yellow]export TEBAR_API_KEY=\"tb_live_...\"[/yellow]")
        return

    raw_targets = getattr(args, "tebar_target", None)
    targets = [t.strip() for t in raw_targets.split(",") if t.strip()] if raw_targets else None
    schedule_time = getattr(args, "tebar_schedule", None)
    is_draft = getattr(args, "tebar_draft", False)
    caption = getattr(args, "tebar_caption", None) or default_caption

    try:
        res = tebar.publish_clip(
            file_path=video_path,
            caption=caption,
            target_account_ids=targets,
            scheduled_at=schedule_time,
            as_draft=is_draft,
        )
        post_id = res.get("post", {}).get("id", "N/A")
        status = res.get("post", {}).get("status", "queued")
        console.print(
            f"  [bold green]✓ {'Draft saved' if is_draft else 'Published/Scheduled'} successfully![/bold green] "
            f"Post ID: [cyan]{post_id}[/cyan] (Status: [yellow]{status}[/yellow])"
        )
    except Exception as e:
        console.print(f"  [bold red]✗ Failed to publish story:[/bold red] {e}")


def _slugify(text: str) -> str:
    """Create a short filesystem-safe slug for output filenames."""
    cleaned = "".join(ch.lower() if ch.isalnum() else "_" for ch in text).strip("_")
    while "__" in cleaned:
        cleaned = cleaned.replace("__", "_")
    return cleaned[:40].strip("_")


def cmd_story_inspect(args):
    """Generates a fast seek-based contact sheet (with optional coordinate grid) for a video."""
    try:
        info = build_contact_sheet(
            video_path=args.video,
            output_path=args.out,
            overview=args.overview,
            start=args.start,
            end=args.end,
            step=args.step,
            count=args.count,
            cols=args.cols,
            tile_width=args.tile_width,
            grid_step_pct=args.grid,
        )
    except Exception as e:
        console.print(f"[bold red]Inspect failed:[/bold red] {e}")
        sys.exit(1)

    if args.json:
        print(json.dumps(info, indent=2, ensure_ascii=False))
        return

    grid_label = f"{info['grid_step_pct']}%" if info["grid_step_pct"] else "off"
    console.print(
        Panel(
            f"[bold green]✓ Contact Sheet Generated[/bold green]\n"
            f"[dim]Video:[/dim] {info['video_path']} ({info['duration']}s)\n"
            f"[dim]Frames:[/dim] [cyan]{info['frame_count']}[/cyan] ({info['cols']}x{info['rows']} @ {info['tile_size'][0]}x{info['tile_size'][1]})"
            f" | [dim]Grid:[/dim] {grid_label}\n"
            f"[dim]Saved To:[/dim] [underline]{info['output_path']}[/underline]",
            expand=False,
        )
    )


def cmd_story_preview_svg(args):
    """Capture 1 peak snapshot per podcast_explainer scene into a fast visual review sheet."""
    from autoclip.composer.podcast_explainer import render_podcast_preview_sheet
    from autoclip.story.models import StoryTimeline

    script_path = Path(args.script_json)
    if not script_path.is_file():
        console.print(f"[bold red]File not found:[/bold red] {script_path}")
        sys.exit(1)

    try:
        timeline = StoryTimeline.model_validate_json(script_path.read_text(encoding="utf-8"))
        out_path = Path(args.out) if args.out else script_path.parent / "preview_svg.jpg"
        info = render_podcast_preview_sheet(
            timeline,
            out_path,
            sample_offset=args.offset,
            tile_width=args.tile_width,
        )
    except Exception as e:
        console.print(f"[bold red]Preview SVG failed:[/bold red] {e}")
        sys.exit(1)

    if args.json:
        print(json.dumps(info, indent=2, ensure_ascii=False))
        return

    console.print(
        Panel(
            f"[bold green]✓ SVG Scene Preview Generated[/bold green]\n"
            f"[dim]Scenes:[/dim] [cyan]{info['scene_count']}[/cyan] ({info['cols']}x{info['rows']} @ {info['tile_size'][0]}x{info['tile_size'][1]})"
            f" | [dim]Theme:[/dim] {info['theme']} | [dim]Engine:[/dim] {info['engine']}\n"
            f"[dim]Saved To:[/dim] [underline]{info['output_path']}[/underline]",
            expand=False,
        )
    )


def cmd_story_transcribe(args):
    """Transcribe a local audio/video clip slice using local faster-whisper (word-level timestamps)."""
    from autoclip.extractors.whisper_transcriber import transcribe_media

    media_path = Path(args.media)
    if not media_path.is_file():
        console.print(f"[bold red]Media file not found:[/bold red] {media_path}")
        sys.exit(1)

    out_json = Path(args.out) if args.out else media_path.parent / f"{media_path.stem}_transcript.json"
    out_srt = Path(args.srt) if args.srt else None

    try:
        info = transcribe_media(
            media_path,
            start=args.start,
            end=args.end,
            model_size=args.model,
            language=args.lang,
            device=args.device,
            compute_type=args.compute_type,
            word_timestamps=not args.no_words,
            out_json=out_json,
            out_srt=out_srt,
        )
    except Exception as e:
        console.print(f"[bold red]Transcribe failed:[/bold red] {e}")
        sys.exit(1)

    if args.json:
        print(json.dumps(info, indent=2, ensure_ascii=False))
        return

    srt_line = f"\n[dim]SRT:[/dim] [underline]{info['out_srt']}[/underline]" if info.get("out_srt") else ""
    console.print(
        Panel(
            f"[bold green]✓ Local Whisper Transcript Ready[/bold green]\n"
            f"[dim]Model:[/dim] [cyan]{info['model']}[/cyan] ({info['device']}/{info['compute_type']})"
            f" | [dim]Lang:[/dim] {info['language']} ({info['language_probability']:.0%})"
            f" | [dim]Segments:[/dim] [cyan]{info['segment_count']}[/cyan]\n"
            f"[dim]JSON:[/dim] [underline]{info['out_json']}[/underline]{srt_line}",
            expand=False,
        )
    )


def cmd_story_prepare(args):
    """Extracts local YouTube signals into a token-budgeted FactPack JSON (0 LLM calls)."""
    if not args.topic and not args.url:
        console.print("[bold red]Error:[/bold red] Either --topic or --url must be provided.")
        sys.exit(1)

    extra_notes, stats_payload = _load_story_inputs(args)
    fact_pack = AgentStoryHelper.prepare_fact_pack(
        topic=args.topic or "",
        story_format=args.format,
        video_url=args.url,
        club_focus=args.club,
        extra_notes=extra_notes,
        stats_payload=stats_payload,
        sub_lang=args.sub_lang,
    )

    out_arg = Path(args.out)
    if out_arg.suffix.lower() == ".json":
        out_path = out_arg
    else:
        slug = _slugify(fact_pack.topic)
        filename = f"{slug}_fact_pack.json" if slug else "fact_pack.json"
        out_path = out_arg / filename

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(fact_pack.model_dump_json(indent=2), encoding="utf-8")

    if args.json:
        print(fact_pack.model_dump_json(indent=2))
        return

    console.print(
        Panel(
            f"[bold green]✓ FactPack Prepared (0 LLM tokens)[/bold green]\n"
            f"[dim]Topic:[/dim] [bold]{fact_pack.topic}[/bold]\n"
            f"[dim]Format:[/dim] {fact_pack.format.value} | [dim]Club:[/dim] {fact_pack.club_focus or '-'}\n"
            f"[dim]Candidates:[/dim] [cyan]{len(fact_pack.candidate_clips)}[/cyan] | "
            f"[dim]Comments:[/dim] [cyan]{len(fact_pack.top_comments)}[/cyan] | "
            f"[dim]Chapters:[/dim] [cyan]{len(fact_pack.chapters)}[/cyan]\n"
            f"[dim]Est. Input Tokens:[/dim] [bold yellow]{fact_pack.estimated_input_tokens}[/bold yellow]\n"
            f"[dim]Saved To:[/dim] [underline]{out_path}[/underline]",
            expand=False,
        )
    )


def cmd_story_skeleton(args):
    """Generates a 0-token StoryTimeline JSON skeleton ready for AI agent customization."""
    timeline = AgentStoryHelper.build_skeleton(
        story_format=args.format,
        topic=args.topic,
        club_focus=args.club,
        source_url=args.url,
        target_duration=args.target_dur,
    )

    out_arg = Path(args.out)
    out_path = (
        out_arg
        if out_arg.suffix.lower() == ".json"
        else (out_arg / f"{timeline.story_id}_skeleton.json")
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(timeline.model_dump_json(indent=2), encoding="utf-8")

    if args.json:
        print(timeline.model_dump_json(indent=2))
        return

    console.print(
        Panel(
            f"[bold green]✓ Story Skeleton Generated (0 LLM tokens)[/bold green]\n"
            f"[dim]Story ID:[/dim] [cyan]{timeline.story_id}[/cyan]\n"
            f"[dim]Format:[/dim] {timeline.format.value} | [dim]Club:[/dim] {timeline.club_focus or '-'}\n"
            f"[dim]Beats:[/dim] {len(timeline.beats)} | [dim]Est. Duration:[/dim] {timeline.total_duration:.1f}s\n"
            f"[dim]Saved To:[/dim] [underline]{out_path}[/underline]",
            expand=False,
        )
    )


def cmd_story_validate(args):
    """Validates and optionally normalizes (--fix) an agent-authored StoryTimeline JSON."""
    script_path = Path(args.script_json)
    if not script_path.is_file():
        if args.json:
            print(json.dumps({"valid": False, "error": f"Script JSON not found: {script_path}"}, indent=2))
        else:
            console.print(f"[bold red]Script JSON not found:[/bold red] {script_path}")
        sys.exit(1)

    try:
        source_video = getattr(args, "source_video", None)
        if source_video and not Path(source_video).is_file():
            raise ValueError(f"Local source video file not found: {source_video}")
        timeline, warnings = AgentStoryHelper.validate_and_normalize(
            script_path,
            has_local_source_video=bool(source_video),
        )
    except Exception as exc:
        if args.json:
            print(json.dumps({"valid": False, "error": str(exc)}, indent=2))
        else:
            console.print(f"[bold red]✗ Validation Failed:[/bold red] {exc}")
        sys.exit(1)

    if args.fix:
        script_path.write_text(timeline.model_dump_json(indent=2), encoding="utf-8")

    if args.json:
        print(
            json.dumps(
                {
                    "valid": True,
                    "fixed": bool(args.fix),
                    "warnings": warnings,
                    "timeline": timeline.model_dump(mode="json"),
                },
                indent=2,
            )
        )
        return

    status_label = "[bold green]✓ Valid StoryTimeline[/bold green]"
    if args.fix:
        status_label += " [cyan](normalized & saved via --fix)[/cyan]"

    console.print(
        Panel(
            f"{status_label}\n"
            f"[dim]Story ID:[/dim] [cyan]{timeline.story_id}[/cyan] | "
            f"[dim]Format:[/dim] {timeline.format.value} | "
            f"[dim]Total Duration:[/dim] {timeline.total_duration:.1f}s",
            expand=False,
        )
    )

    beat_table = Table(title="Beat Validation & VO Estimate", show_header=True, header_style="bold magenta")
    beat_table.add_column("Beat ID", style="cyan")
    beat_table.add_column("Role", width=12)
    beat_table.add_column("Visual", style="green", width=16)
    beat_table.add_column("Words", justify="right", width=7)
    beat_table.add_column("Est. VO", justify="right", width=9)
    beat_table.add_column("Target Dur", justify="right", width=10)

    for beat in timeline.beats:
        words = len(beat.narration.split())
        est_vo = AgentStoryHelper.estimate_vo_seconds(beat.narration)
        beat_table.add_row(
            beat.beat_id,
            beat.role.value,
            beat.visual_kind.value,
            str(words),
            f"{est_vo:.1f}s",
            f"{beat.target_duration:.1f}s",
        )
    console.print(beat_table)

    if warnings:
        console.print(f"\n[bold yellow]⚠ Layout & Broadcast Warnings ({len(warnings)}):[/bold yellow]")
        for w in warnings:
            console.print(f"  • [yellow]{w}[/yellow]")
    else:
        console.print("\n[green]✓ No layout or broadcast warnings.[/green]")


def cmd_story_generate(args):
    """Generates a StoryTimeline script JSON from topic/URL and optional notes/stats."""
    if not args.topic and not args.url:
        console.print("[bold red]Error:[/bold red] Either --topic or --url must be provided.")
        sys.exit(1)

    extra_notes, stats_payload = _load_story_inputs(args)

    if args.json:
        timeline = story_orchestrator.generate_script(
            topic=args.topic or "",
            story_format=args.format,
            video_url=args.url,
            club_focus=args.club,
            extra_notes=extra_notes,
            stats_payload=stats_payload,
            llm_provider=args.llm_provider,
            target_duration=args.target_dur,
            sub_lang=args.sub_lang,
        )
        out_arg = Path(args.out)
        script_path = out_arg if out_arg.suffix.lower() == ".json" else (out_arg / f"{timeline.story_id}_script.json")
        script_path.parent.mkdir(parents=True, exist_ok=True)
        script_path.write_text(timeline.model_dump_json(indent=2), encoding="utf-8")
        print(timeline.model_dump_json(indent=2))
        return

    console.print(Panel(f"[bold cyan]AutoClip Studio v{__version__}[/bold cyan] - AI Football Story Director", expand=False))

    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), transient=True) as progress:
        progress.add_task(description="Generating StoryTimeline script...", total=None)
        timeline = story_orchestrator.generate_script(
            topic=args.topic or "",
            story_format=args.format,
            video_url=args.url,
            club_focus=args.club,
            extra_notes=extra_notes,
            stats_payload=stats_payload,
            llm_provider=args.llm_provider,
            target_duration=args.target_dur,
            sub_lang=args.sub_lang,
        )

    out_arg = Path(args.out)
    script_path = out_arg if out_arg.suffix.lower() == ".json" else (out_arg / f"{timeline.story_id}_script.json")
    script_path.parent.mkdir(parents=True, exist_ok=True)
    script_path.write_text(timeline.model_dump_json(indent=2), encoding="utf-8")

    console.print(
        Panel(
            f"[bold green]✓ Story Script Generated[/bold green]\n"
            f"[dim]Story ID:[/dim] [cyan]{timeline.story_id}[/cyan]\n"
            f"[dim]Title:[/dim] [bold]{timeline.title}[/bold]\n"
            f"[dim]Format:[/dim] {timeline.format.value} | [dim]Club:[/dim] {timeline.club_focus or '-'} | "
            f"[dim]Est. Duration:[/dim] {timeline.total_duration:.1f}s\n"
            f"[dim]Saved To:[/dim] [underline]{script_path}[/underline]",
            expand=False,
        )
    )

    beat_table = Table(title="Story Beats (4-Beat Narrative Arc)", show_header=True, header_style="bold magenta")
    beat_table.add_column("Role", style="cyan", width=12)
    beat_table.add_column("Visual", style="green", width=16)
    beat_table.add_column("Target Dur", justify="right", width=10)
    beat_table.add_column("SFX", width=10)
    beat_table.add_column("On-Screen Text", style="bold")
    beat_table.add_column("VO Narration", style="italic")

    for beat in timeline.beats:
        beat_table.add_row(
            beat.role.value,
            beat.visual_kind.value,
            f"{beat.target_duration:.1f}s",
            beat.sfx.value,
            beat.on_screen_text,
            beat.narration or "(source audio)",
        )
    console.print(beat_table)
    _print_token_usage_table(timeline.token_usage)


def cmd_story_render(args):
    """Renders a saved StoryTimeline JSON file into a 1080x1920 broadcast MP4."""
    script_path = Path(args.script_json)
    if not script_path.is_file():
        console.print(f"[bold red]Script JSON not found:[/bold red] {script_path}")
        sys.exit(1)

    timeline = StoryTimeline.model_validate_json(script_path.read_text(encoding="utf-8"))

    if args.json:
        result = story_orchestrator.render_story(
            timeline=timeline,
            output_dir=args.out,
            source_video_path=args.source_video,
            tts_provider=args.tts,
            voice_id=args.voice,
            preset=args.preset,
            video_bitrate=args.bitrate,
            enable_subtitles=not args.no_subs,
            enable_loudnorm=not args.no_loudnorm,
        )
        print(result.model_dump_json(indent=2))
        return

    console.print(Panel(f"[bold cyan]AutoClip Studio v{__version__}[/bold cyan] - Story Video Renderer", expand=False))
    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), transient=True) as progress:
        progress.add_task(description=f"Synthesizing VO & composing {timeline.story_id}...", total=None)
        result = story_orchestrator.render_story(
            timeline=timeline,
            output_dir=args.out,
            source_video_path=args.source_video,
            tts_provider=args.tts,
            voice_id=args.voice,
            preset=args.preset,
            video_bitrate=args.bitrate,
            enable_subtitles=not args.no_subs,
            enable_loudnorm=not args.no_loudnorm,
        )

    mb = result.file_size_bytes / (1024 * 1024)
    console.print(
        f"\n[bold green]✓ Story Rendered Successfully![/bold green] "
        f"({result.duration:.1f}s | {mb:.2f} MB)\n"
        f"  Video: [underline]{result.video_path}[/underline]\n"
        f"  Manifest: [underline]{result.manifest_path}[/underline]"
    )
    _publish_story_to_tebar(args, result.video_path, result.social_caption)


def cmd_story_run(args):
    """Generates a StoryTimeline and renders it end-to-end into a 9:16 MP4."""
    if not args.topic and not args.url:
        console.print("[bold red]Error:[/bold red] Either --topic or --url must be provided.")
        sys.exit(1)

    extra_notes, stats_payload = _load_story_inputs(args)

    if args.json:
        result = story_orchestrator.run_story(
            topic=args.topic or "",
            story_format=args.format,
            output_dir=args.out,
            video_url=args.url,
            source_video_path=args.source_video,
            club_focus=args.club,
            extra_notes=extra_notes,
            stats_payload=stats_payload,
            llm_provider=args.llm_provider,
            tts_provider=args.tts,
            voice_id=args.voice,
            target_duration=args.target_dur,
            sub_lang=args.sub_lang,
            preset=args.preset,
            video_bitrate=args.bitrate,
            enable_subtitles=not args.no_subs,
            enable_loudnorm=not args.no_loudnorm,
        )
        print(result.model_dump_json(indent=2))
        return

    console.print(Panel(f"[bold cyan]AutoClip Studio v{__version__}[/bold cyan] - AI Football Storytelling Pipeline", expand=False))
    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), transient=True) as progress:
        progress.add_task(description="Directing script, synthesizing VO, & composing 9:16 video...", total=None)
        result = story_orchestrator.run_story(
            topic=args.topic or "",
            story_format=args.format,
            output_dir=args.out,
            video_url=args.url,
            source_video_path=args.source_video,
            club_focus=args.club,
            extra_notes=extra_notes,
            stats_payload=stats_payload,
            llm_provider=args.llm_provider,
            tts_provider=args.tts,
            voice_id=args.voice,
            target_duration=args.target_dur,
            sub_lang=args.sub_lang,
            preset=args.preset,
            video_bitrate=args.bitrate,
            enable_subtitles=not args.no_subs,
            enable_loudnorm=not args.no_loudnorm,
        )

    mb = result.file_size_bytes / (1024 * 1024)
    console.print(
        f"\n[bold green]✓ Story Pipeline Completed![/bold green] "
        f"({result.duration:.1f}s | {mb:.2f} MB)\n"
        f"  Story ID: [cyan]{result.story_id}[/cyan] ({result.format.value})\n"
        f"  Video: [underline]{result.video_path}[/underline]\n"
        f"  Script: [underline]{result.script_path}[/underline]\n"
        f"  Manifest: [underline]{result.manifest_path}[/underline]"
    )
    _print_token_usage_table(result.token_usage)
    _publish_story_to_tebar(args, result.video_path, result.social_caption)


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

    p_tb_draft_batch = tebar_sub.add_parser(
        "draft-batch",
        help="Upload all rendered *_manifest.json clips in a batch directory as strict drafts and poll final status",
    )
    p_tb_draft_batch.add_argument("batch_dir", help="Batch directory containing rendered *_manifest.json files")
    p_tb_draft_batch.add_argument("--account", "-a", required=True, help="Target active account username (e.g. anton.fergie)")
    p_tb_draft_batch.add_argument("--platform", default="tiktok", help="Target platform (default: tiktok)")
    p_tb_draft_batch.add_argument("--poll-attempts", type=int, default=6, help="Status poll attempts for 'publishing' posts (default: 6)")
    p_tb_draft_batch.add_argument("--poll-interval", type=float, default=4.0, help="Seconds between status polls (default: 4.0)")
    p_tb_draft_batch.add_argument("--out", help="Optional output JSON path (default: <batch_dir>/tebar_draft_results.json)")
    p_tb_draft_batch.add_argument("--json", action="store_true", help="Output raw JSON summary")
    p_tb_draft_batch.set_defaults(func=cmd_tebar)

    # Story Command (Next-Gen AI Football Storytelling)
    story_format_choices = ["pause_hook", "focus_track", "tunnel_vision", "podcast_explainer"]
    preset_choices = ["ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow"]

    def _add_story_generate_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--topic", help="Football story topic/headline (optional if --url is provided)")
        p.add_argument("--format", choices=story_format_choices, default="pause_hook", help="Storytelling format (default: pause_hook)")
        p.add_argument("--url", help="Optional YouTube URL for Context Behind the Clip / signal pre-filtering")
        p.add_argument("--club", help="Optional club focus (e.g. 'Persija Jakarta', 'PSM Makassar')")
        p.add_argument("--notes-file", help="Optional path to .txt/.md match notes")
        p.add_argument("--stats-file", help="Optional path to .json stats payload")
        p.add_argument("--llm-provider", choices=["auto", "gemini", "openai", "rule_based"], default=settings.llm_provider, help="LLM director provider")
        p.add_argument("--target-dur", type=float, default=settings.story_target_duration, help=f"Target duration in seconds (default: {settings.story_target_duration})")
        p.add_argument("--sub-lang", default=settings.default_sub_lang, help=f"Preferred subtitle/story language (default: '{settings.default_sub_lang}')")

    def _add_story_render_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--source-video", help="Optional local MP4 source video for VIDEO_CLIP / FREEZE_CALLOUT beats")
        p.add_argument("--tts", choices=["auto", "edge", "openai", "synthetic"], default=settings.tts_provider, help="TTS voice-over provider")
        p.add_argument("--voice", default=settings.tts_voice_id, help=f"TTS voice ID (default: '{settings.tts_voice_id}')")
        p.add_argument("--out", default=str(settings.output_dir), help="Output directory")
        p.add_argument("--preset", default="veryfast", choices=preset_choices, help="FFmpeg encoding preset (default: veryfast)")
        p.add_argument("--bitrate", default=settings.video_bitrate, help=f"Target video bitrate (default: {settings.video_bitrate})")
        p.add_argument("--no-subs", action="store_true", help="Disable burned ASS subtitles")
        p.add_argument("--no-loudnorm", action="store_true", help="Disable audio loudness normalization")
        p.add_argument("--tebar", action="store_true", help="Automatically publish rendered story to connected social accounts on Tebar.app")
        p.add_argument("--tebar-caption", help="Custom caption for Tebar post")
        p.add_argument("--tebar-target", help="Comma-separated target account IDs on Tebar (default: all)")
        p.add_argument("--tebar-schedule", help="Schedule publishing time in ISO 8601 format")
        p.add_argument("--tebar-draft", action="store_true", help="Upload to TikTok/Tebar as draft (Creator Inbox)")

    p_story = subparsers.add_parser(
        "story",
        help="AI Football Storytelling script director & multi-scene composer",
        description="Next-Gen AI Football Storytelling pipeline",
    )
    story_sub = p_story.add_subparsers(dest="story_action", required=True)

    p_story_prepare = story_sub.add_parser(
        "prepare",
        help="Extract YouTube signals into a token-budgeted FactPack JSON (0 LLM calls)",
    )
    p_story_prepare.add_argument("--topic", help="Football story topic/headline (optional if --url is provided)")
    p_story_prepare.add_argument("--format", choices=story_format_choices, default="pause_hook", help="Storytelling format (default: pause_hook)")
    p_story_prepare.add_argument("--url", help="Optional YouTube URL for signal extraction")
    p_story_prepare.add_argument("--club", help="Optional club focus (e.g. 'Persija Jakarta')")
    p_story_prepare.add_argument("--notes-file", help="Optional path to .txt/.md match notes")
    p_story_prepare.add_argument("--stats-file", help="Optional path to .json stats payload")
    p_story_prepare.add_argument("--sub-lang", default=settings.default_sub_lang, help=f"Preferred subtitle language (default: '{settings.default_sub_lang}')")
    p_story_prepare.add_argument("--out", default=str(settings.output_dir), help="Output .json path or directory")
    p_story_prepare.add_argument("--json", action="store_true", help="Output raw FactPack JSON")
    p_story_prepare.set_defaults(func=cmd_story_prepare)

    p_story_inspect = story_sub.add_parser(
        "inspect",
        help="Generate a fast seek-based contact sheet (with optional coordinate grid) for a local video",
    )
    p_story_inspect.add_argument("video", help="Path to local video file (e.g. source.mp4)")
    p_story_inspect.add_argument("--overview", action="store_true", help="Sample evenly across the whole video")
    p_story_inspect.add_argument("--start", type=float, default=0.0, help="Start time in seconds (default: 0.0)")
    p_story_inspect.add_argument("--end", type=float, default=None, help="End time in seconds (default: start + 6.0)")
    p_story_inspect.add_argument("--step", type=float, default=0.5, help="Interval between frames in seconds (default: 0.5)")
    p_story_inspect.add_argument("--count", type=int, default=None, help="Optional fixed number of frames to extract")
    p_story_inspect.add_argument("--cols", type=int, default=None, help="Optional contact sheet column count")
    p_story_inspect.add_argument("--tile-width", type=int, default=480, help="Width of each tile in pixels (default: 480)")
    p_story_inspect.add_argument("--grid", type=int, choices=[0, 5, 10, 20], default=0, help="Draw percentage coordinate grid (0, 5, 10, or 20)")
    p_story_inspect.add_argument("--out", required=True, help="Output JPEG path for the contact sheet")
    p_story_inspect.add_argument("--json", action="store_true", help="Output raw metadata JSON")
    p_story_inspect.set_defaults(func=cmd_story_inspect)

    p_story_preview_svg = story_sub.add_parser(
        "preview-svg",
        help="Capture 1 peak snapshot per podcast_explainer scene into a fast contact sheet before full MP4 render",
    )
    p_story_preview_svg.add_argument("script_json", help="Path to podcast_explainer StoryTimeline JSON")
    p_story_preview_svg.add_argument("--out", default=None, help="Output JPEG path (default: preview_svg.jpg next to script)")
    p_story_preview_svg.add_argument("--offset", type=float, default=2.5, help="Seconds into each scene to capture (default: 2.5)")
    p_story_preview_svg.add_argument("--tile-width", type=int, default=360, help="Tile width in pixels (default: 360)")
    p_story_preview_svg.add_argument("--json", action="store_true", help="Output raw metadata JSON")
    p_story_preview_svg.set_defaults(func=cmd_story_preview_svg)

    p_story_transcribe = story_sub.add_parser(
        "transcribe",
        help="Transcribe a local video/audio slice with faster-whisper for exact animation & subtitle timing",
    )
    p_story_transcribe.add_argument("media", help="Path to local video or audio file (e.g. source.mp4)")
    p_story_transcribe.add_argument("--start", type=float, default=None, help="Optional slice start in seconds")
    p_story_transcribe.add_argument("--end", type=float, default=None, help="Optional slice end in seconds")
    p_story_transcribe.add_argument(
        "--model",
        default="small",
        help="Whisper model size: tiny, base, small (default), medium, large-v3",
    )
    p_story_transcribe.add_argument("--lang", default=None, help="Optional language code (e.g. id, en); auto-detect if omitted")
    p_story_transcribe.add_argument("--device", default="cpu", help="Compute device: cpu (default) or cuda")
    p_story_transcribe.add_argument("--compute-type", default="int8", help="Quantization type (default: int8)")
    p_story_transcribe.add_argument("--no-words", action="store_true", help="Disable word-level timestamps")
    p_story_transcribe.add_argument("--out", default=None, help="Output transcript JSON path")
    p_story_transcribe.add_argument("--srt", default=None, help="Optional output SRT subtitle path")
    p_story_transcribe.add_argument("--json", action="store_true", help="Print raw transcript JSON to stdout")
    p_story_transcribe.set_defaults(func=cmd_story_transcribe)

    p_story_skeleton = story_sub.add_parser(
        "skeleton",
        help="Generate a 0-token StoryTimeline JSON skeleton for AI agent editing",
    )
    p_story_skeleton.add_argument("--format", choices=story_format_choices, default="pause_hook", help="Storytelling format (default: pause_hook)")
    p_story_skeleton.add_argument("--topic", default="Analisis Taktik Liga Indonesia", help="Story topic/headline")
    p_story_skeleton.add_argument("--club", help="Optional club focus (e.g. 'Persija Jakarta')")
    p_story_skeleton.add_argument("--url", help="Optional source YouTube URL")
    p_story_skeleton.add_argument("--target-dur", type=float, default=35.0, help="Target duration in seconds (default: 35.0)")
    p_story_skeleton.add_argument("--out", default=str(settings.output_dir), help="Output .json path or directory")
    p_story_skeleton.add_argument("--json", action="store_true", help="Output raw StoryTimeline JSON")
    p_story_skeleton.set_defaults(func=cmd_story_skeleton)

    p_story_validate = story_sub.add_parser(
        "validate",
        help="Validate and optionally normalize (--fix) an agent-authored StoryTimeline JSON",
    )
    p_story_validate.add_argument("script_json", help="Path to StoryTimeline JSON file")
    p_story_validate.add_argument("--source-video", help="Optional local MP4 source video so VIDEO_CLIP beats validate without source_url")
    p_story_validate.add_argument("--fix", action="store_true", help="Write normalized StoryTimeline JSON back to script_json")
    p_story_validate.add_argument("--json", action="store_true", help="Output raw validation JSON")
    p_story_validate.set_defaults(func=cmd_story_validate)

    p_story_gen = story_sub.add_parser("generate", help="Generate a StoryTimeline JSON script")
    _add_story_generate_args(p_story_gen)
    p_story_gen.add_argument("--out", default=str(settings.output_dir), help="Output JSON path or directory")
    p_story_gen.add_argument("--json", action="store_true", help="Output raw StoryTimeline JSON")
    p_story_gen.set_defaults(func=cmd_story_generate)

    p_story_render = story_sub.add_parser("render", help="Render a saved StoryTimeline JSON script into MP4")
    p_story_render.add_argument("script_json", help="Path to StoryTimeline JSON file")
    _add_story_render_args(p_story_render)
    p_story_render.add_argument("--json", action="store_true", help="Output raw StoryRenderResult JSON")
    p_story_render.set_defaults(func=cmd_story_render)

    p_story_run = story_sub.add_parser("run", help="Generate and render an AI Football Story end-to-end")
    _add_story_generate_args(p_story_run)
    _add_story_render_args(p_story_run)
    p_story_run.add_argument("--json", action="store_true", help="Output raw StoryRenderResult JSON")
    p_story_run.set_defaults(func=cmd_story_run)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

