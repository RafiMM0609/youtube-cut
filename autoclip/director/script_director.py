"""AI Football Storytelling Director producing renderable multi-beat StoryTimelines."""

import json
import logging
import uuid
from typing import Any, Dict, List, Optional

from pydantic import ValidationError

from autoclip.core.config import get_settings
from autoclip.director.llm_client import HybridLLMClient
from autoclip.story.models import (
    BeatRole,
    EditorialCardSpec,
    FactPack,
    FreezeCalloutSpec,
    LeagueTableRow,
    LeagueTableSpec,
    PitchZone,
    PlayerMarker,
    PodcastBulletItem,
    PodcastChartBar,
    PodcastExplainerScene,
    PodcastExplainerSpec,
    PodcastStepItem,
    PodcastSubtitleCue,
    SceneBeat,
    SfxCue,
    StatComparisonSpec,
    StatMetricItem,
    StoryFormat,
    StoryTimeline,
    TacticalArrow,
    TacticalSceneSpec,
    TokenUsageCall,
    TokenUsageReport,
    TunnelVisionPoint,
    TunnelVisionSpec,
    VideoClipSpec,
    VisualKind,
)

logger = logging.getLogger(__name__)

_NAIVE_MULTIMODAL_BASELINE = 60000

_FILTER_SYSTEM_PROMPT = (
    "Kamu analis sepak bola Indonesia. Pilih sudut pandang paling tajam dan relevan "
    "dari FactPack untuk video pendek 9:16. Balas HANYA JSON valid: "
    '{"angle": "kalimat singkat", "selected_clip_index": 0, "key_facts": ["fakta 1", "fakta 2"]}.'
)

_WRITER_SYSTEM_PROMPT = (
    "Kamu sutradara & jurnalis sepak bola Indonesia (gaya tajam Liga 1 / Persija / PSM, "
    "bukan bahasa robot). Buat skrip StoryTimeline 4 beat (hook, context, analysis, engagement) "
    "dalam bahasa Indonesia untuk video vertikal 9:16. Balas HANYA JSON valid dengan field: "
    "title, hook_line, engagement_question, social_caption, hashtags (list), beats (list of 4). "
    "Setiap beat wajib punya: beat_id, role ('hook'|'context'|'analysis'|'engagement'), "
    "visual_kind ('tactical_2d'|'video_clip'|'freeze_callout'|'editorial_card'|'stat_comparison'|'league_table'), "
    "narration, on_screen_text, target_duration, zoom_effect ('fast_punch'|'subtle_in'|'subtle_out'|'pan_up'|'none'), "
    "sfx ('none'|'whoosh'|'whistle'|'impact'|'pop'), dan objek spec sesuai visual_kind "
    "(tactical / video_clip / freeze_callout / editorial_card / stat_comparison / league_table)."
    " Gunakan editorial_card untuk hook kecuali pada pause_hook, dan minimal satu video_clip sebagai bukti visual "
    "untuk semua format. Pilih rentang sumber yang relevan dari candidate_clips jika ada. "
    "Untuk what_if, cuplikan menunjukkan kejadian nyata yang mendasari simulasi."
    " Untuk pause_hook, tulis pertanyaan pembuka yang singkat tanpa membocorkan hasil, "
    "dan pilih satu rentang aksi utuh dengan video_clip.pause_at relatif terhadap awal klip."
)


class StoryDirector:
    """Hybrid AI / deterministic director generating multi-beat football StoryTimelines."""

    def __init__(
        self,
        provider: str = "auto",
        llm_client: Optional[HybridLLMClient] = None,
    ) -> None:
        self.llm_client = llm_client or HybridLLMClient(provider=provider)
        self.provider = self.llm_client.provider if provider == "auto" else provider

    def generate_timeline(
        self,
        fact_pack: FactPack,
        target_duration: Optional[float] = None,
        fallback_on_error: bool = True,
    ) -> StoryTimeline:
        """Generate a validated StoryTimeline from a pre-filtered FactPack."""
        target_dur = target_duration if target_duration is not None else get_settings().story_target_duration
        calls: List[TokenUsageCall] = []

        if fact_pack.format == StoryFormat.FOCUS_TRACK:
            return self._generate_focus_track(fact_pack)
        if fact_pack.format == StoryFormat.TUNNEL_VISION:
            return self._generate_tunnel_vision(fact_pack)
        if fact_pack.format == StoryFormat.PODCAST_EXPLAINER:
            return self._generate_podcast_explainer(fact_pack)

        if self.provider == "rule_based":
            timeline = self._generate_rule_based(fact_pack, target_dur)
            return self._normalize_timeline(timeline, fact_pack, calls)

        try:
            filter_notes: Optional[Dict[str, Any]] = None
            needs_filter = (
                fact_pack.estimated_input_tokens > 900
                or len(fact_pack.candidate_clips) > 1
                or len(fact_pack.top_comments) > 3
            )
            if needs_filter:
                filter_payload = {
                    "topic": fact_pack.topic,
                    "format": fact_pack.format.value,
                    "club_focus": fact_pack.club_focus,
                    "candidates": fact_pack.candidate_clips,
                    "comments": fact_pack.top_comments[:8],
                }
                filter_notes, filter_call = self.llm_client.complete_json(
                    system_prompt=_FILTER_SYSTEM_PROMPT,
                    user_prompt=json.dumps(filter_payload, ensure_ascii=False),
                    stage="filter",
                )
                calls.append(filter_call)

            writer_payload: Dict[str, Any] = {
                "target_duration_seconds": target_dur,
                "fact_pack": fact_pack.model_dump(mode="json"),
            }
            if filter_notes:
                writer_payload["editorial_angle"] = filter_notes

            raw_timeline, writer_call = self.llm_client.complete_json(
                system_prompt=_WRITER_SYSTEM_PROMPT,
                user_prompt=json.dumps(writer_payload, ensure_ascii=False),
                stage="writer",
            )
            calls.append(writer_call)

            raw_timeline.setdefault("story_id", f"story_{uuid.uuid4().hex[:8]}")
            raw_timeline["format"] = fact_pack.format.value
            raw_timeline.setdefault("club_focus", fact_pack.club_focus)
            raw_timeline.setdefault("language", fact_pack.language)
            raw_timeline.setdefault("source_url", fact_pack.source_url)

            timeline = StoryTimeline.model_validate(raw_timeline)
            return self._normalize_timeline(timeline, fact_pack, calls)

        except (Exception, ValidationError, ValueError, json.JSONDecodeError) as exc:
            if not fallback_on_error:
                raise
            logger.warning("LLM director failed (%s); falling back to rule_based", exc)
            timeline = self._generate_rule_based(fact_pack, target_dur)
            return self._normalize_timeline(timeline, fact_pack, calls)

    @staticmethod
    def _generate_focus_track(fact_pack: FactPack) -> StoryTimeline:
        """Use the scored source ranges in match order, or provide an editable placeholder."""
        ranges = sorted(
            (float(item["start_time"]), float(item["end_time"]))
            for item in fact_pack.candidate_clips
        ) or [(0.0, 8.0)]
        beats = []
        cursor = 0.0
        for idx, (start, end) in enumerate(ranges, 1):
            duration = end - start
            beats.append(SceneBeat(
                beat_id=f"moment_{idx:02d}",
                role=BeatRole.HOOK if idx == 1 else BeatRole.CONTEXT,
                visual_kind=VisualKind.VIDEO_CLIP,
                on_screen_text="",
                target_duration=duration,
                start_time=round(cursor, 2),
                end_time=round(cursor + duration, 2),
                video_clip=VideoClipSpec(start_time=start, end_time=end, original_audio_volume=1.0),
            ))
            cursor += duration
        return StoryTimeline(
            story_id=f"story_{uuid.uuid4().hex[:8]}",
            title=fact_pack.topic,
            format=StoryFormat.FOCUS_TRACK,
            source_url=fact_pack.source_url,
            club_focus=fact_pack.club_focus,
            language=fact_pack.language,
            hook_line="",
            engagement_question="",
            social_caption=fact_pack.topic,
            hashtags=["SepakBola", "Highlights"],
            beats=beats,
            total_duration=round(cursor, 2),
        )

    @staticmethod
    def _generate_tunnel_vision(fact_pack: FactPack) -> StoryTimeline:
        """Build a 2-beat Tunnel Vision skeleton with moving spotlight + Broadcast Kinetic Strip."""
        if fact_pack.candidate_clips:
            first = fact_pack.candidate_clips[0]
            start = float(first["start_time"])
            end = max(start + 12.0, float(first["end_time"]))
        else:
            start, end = 0.0, 15.0
        pause_at = 3.2
        clip_dur = round(end - start, 2)
        club = fact_pack.club_focus or "Klub"

        beats = [
            SceneBeat(
                beat_id="beat_1_hook",
                role=BeatRole.HOOK,
                visual_kind=VisualKind.VIDEO_CLIP,
                narration="Pandanganmu cuma segini. Berani tembak langsung, atau cari umpan?",
                on_screen_text="Tembak atau umpan?",
                target_duration=clip_dur,
                start_time=0.0,
                end_time=clip_dur,
                zoom_effect="none",
                sfx=SfxCue.NONE,
                video_clip=VideoClipSpec(
                    start_time=start,
                    end_time=end,
                    keep_original_audio=True,
                    original_audio_volume=1.0,
                    pause_at=pause_at,
                    tunnel_vision=TunnelVisionSpec(
                        track_kicker=f"TUNNEL VISION • SUDUT PANDANG {club.upper()}",
                        freeze_kicker="PANDANGAN TERBATAS",
                        freeze_line1="CUMA LIHAT BOLA,",
                        freeze_highlight="TEMBAK ATAU UMPAN?",
                        freeze_subline="Pilih sebelum layar dibuka!",
                        reveal_kicker="FULL REVEAL",
                        reveal_line1="TANPA RAGU,",
                        reveal_highlight="LANGSUNG TEMBAK!",
                        reveal_subline="Kamu berani ambil risiko ini?",
                        reveal_vo_delay=4.5,
                        points=[
                            TunnelVisionPoint(time=0.0, x=0.5, y=0.5),
                            TunnelVisionPoint(time=pause_at, x=0.5, y=0.5),
                        ],
                    ),
                ),
            ),
            SceneBeat(
                beat_id="beat_2_engagement",
                role=BeatRole.ENGAGEMENT,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration="Keputusan cepat di kotak penalti! Kalau jadi kamu, berani ambil risiko ini?",
                on_screen_text="Kamu berani tembak?",
                target_duration=4.5,
                start_time=clip_dur,
                end_time=round(clip_dur + 4.5, 2),
                zoom_effect="none",
                sfx=SfxCue.NONE,
                editorial_card=EditorialCardSpec(
                    kicker="FULL REVEAL",
                    headline="Kamu berani ambil risiko ini?",
                ),
            ),
        ]
        return StoryTimeline(
            story_id=f"story_{uuid.uuid4().hex[:8]}",
            title=fact_pack.topic,
            format=StoryFormat.TUNNEL_VISION,
            source_url=fact_pack.source_url,
            club_focus=fact_pack.club_focus,
            language=fact_pack.language,
            hook_line="Pandanganmu cuma segini. Tembak atau umpan?",
            engagement_question="Kalau jadi kamu, berani ambil risiko ini?",
            social_caption=f"{fact_pack.topic} #SepakBola #TunnelVision",
            hashtags=["SepakBola", "TunnelVision"],
            beats=beats,
            total_duration=round(clip_dur + 4.5, 2),
        )

    @staticmethod
    def _generate_podcast_explainer(fact_pack: FactPack) -> StoryTimeline:
        """Build a 1-beat Podcast Explainer skeleton (Editorial Paper dynamic split + original audio)."""
        if fact_pack.candidate_clips:
            first = fact_pack.candidate_clips[0]
            start = float(first["start_time"])
            end = max(start + 35.0, float(first["end_time"]))
        else:
            start, end = 0.0, 40.0
        clip_dur = round(end - start, 2)

        beats = [
            SceneBeat(
                beat_id="beat_1_hook",
                role=BeatRole.HOOK,
                visual_kind=VisualKind.VIDEO_CLIP,
                narration="",
                on_screen_text=fact_pack.topic[:50],
                target_duration=clip_dur,
                start_time=0.0,
                end_time=clip_dur,
                zoom_effect="none",
                sfx=SfxCue.NONE,
                video_clip=VideoClipSpec(
                    start_time=start,
                    end_time=end,
                    keep_original_audio=True,
                    original_audio_volume=1.0,
                    podcast_explainer=PodcastExplainerSpec(
                        theme="swiss_minimal",
                        hook_kicker="EXPLAINER PODCAST",
                        hook_lines=[fact_pack.topic[:28], "Simak Mekanismenya"],
                        hook_end=6.0,
                        scenes=[
                            PodcastExplainerScene(
                                start=6.0,
                                end=12.5,
                                kind="process_flow",
                                kicker="01 / ALUR PROSES",
                                title_lines=["Bagaimana Prosesnya", "Terjadi?"],
                                steps=[
                                    PodcastStepItem(appear_at=0.1, title="TAHAP AWAL", description="Pemicu utama yang dibahas pembicara."),
                                    PodcastStepItem(appear_at=1.8, title="PROSES INTI", description="Mekanisme utama yang terjadi.", highlight=True),
                                    PodcastStepItem(appear_at=3.6, title="HASIL AKHIR", description="Dampak yang terlihat secara langsung."),
                                ],
                            ),
                            PodcastExplainerScene(
                                start=16.0,
                                end=22.5,
                                kind="animated_chart",
                                kicker="02 / PERBANDINGAN",
                                title_lines=["Perbandingan Data", "Utama"],
                                curve_label="TREN YANG DIBAHAS",
                                curve_tag="NAIK",
                                bars_label="RINGKASAN PERBANDINGAN",
                                bars=[
                                    PodcastChartBar(label="FAKTOR A", caption="DAMPAK PERTAMA", appear_at=1.2, color="teal"),
                                    PodcastChartBar(label="FAKTOR B", caption="DAMPAK UTAMA", appear_at=2.6, color="vermilion"),
                                ],
                            ),
                            PodcastExplainerScene(
                                start=26.0,
                                end=min(clip_dur, 32.5),
                                kind="takeaway_card",
                                kicker="03 / KESIMPULAN",
                                title_lines=["Inti Penting", "Dari Pembahasan"],
                                hero_kicker="KESIMPULAN UTAMA:",
                                hero_lines=["POIN KUNCI", "YANG PERLU DIINGAT"],
                                bullets=[
                                    PodcastBulletItem(appear_at=0.5, kind="x", title="BUKAN MITOS BIASA", description="Luruskan anggapan keliru."),
                                    PodcastBulletItem(appear_at=1.6, kind="check", title="LANGKAH PRAKTIS", description="Terapkan saran utama dari pembicara."),
                                ],
                            ),
                        ],
                        subtitles=[
                            PodcastSubtitleCue(start=0.0, end=5.5, text="Isi subtitle sinkron ucapan pembicara."),
                        ],
                    ),
                ),
            ),
        ]
        return StoryTimeline(
            story_id=f"story_{uuid.uuid4().hex[:8]}",
            title=fact_pack.topic,
            format=StoryFormat.PODCAST_EXPLAINER,
            source_url=fact_pack.source_url,
            club_focus=fact_pack.club_focus,
            language=fact_pack.language,
            hook_line=fact_pack.topic,
            engagement_question="Menurutmu penjelasan ini masuk akal? Tulis di komentar!",
            social_caption=f"{fact_pack.topic} #Podcast #Edukasi",
            hashtags=["Podcast", "Edukasi"],
            beats=beats,
            total_duration=clip_dur,
        )

    def _normalize_timeline(
        self,
        timeline: StoryTimeline,
        fact_pack: FactPack,
        calls: List[TokenUsageCall],
    ) -> StoryTimeline:
        """Ensure every beat has a matching non-None visual spec, valid timings, and token report."""
        club = fact_pack.club_focus or "Timnas & Liga 1"
        current_t = 0.0

        if timeline.format == StoryFormat.PAUSE_HOOK:
            opening = timeline.beats[0]
            if opening.role != BeatRole.HOOK:
                raise ValueError("pause_hook requires a hook as the first beat.")
            opening.visual_kind = VisualKind.VIDEO_CLIP
            opening.editorial_card = None
            self._ensure_visual_spec(opening, fact_pack, club, 0)
            clip = opening.video_clip
            assert clip is not None
            if clip.pause_at is None:
                clip.pause_at = min(2.0, (clip.end_time - clip.start_time) / 2)
            if not opening.narration.strip():
                opening.narration = "Menurutmu, apa yang terjadi setelah ini?"
            clip.top_banner_text = clip.top_banner_text or opening.on_screen_text or opening.narration
            clip.original_audio_volume = 0.7

        for beat in timeline.beats:
            if beat.role == BeatRole.HOOK and timeline.format != StoryFormat.PAUSE_HOOK:
                beat.visual_kind = VisualKind.EDITORIAL_CARD
                beat.video_clip = None

        if not any(beat.visual_kind == VisualKind.VIDEO_CLIP for beat in timeline.beats):
            context = next((beat for beat in timeline.beats if beat.role == BeatRole.CONTEXT), None)
            if context is None:
                raise ValueError("A story without a video_clip must have a context beat for original footage.")
            context.visual_kind = VisualKind.VIDEO_CLIP
            context.editorial_card = None
            context.tactical = None

        for idx, beat in enumerate(timeline.beats):
            self._ensure_visual_spec(beat, fact_pack, club, idx)

            beat.start_time = round(current_t, 2)
            current_t += beat.target_duration
            beat.end_time = round(current_t, 2)

        timeline.total_duration = round(current_t, 2)
        if not timeline.source_url:
            timeline.source_url = fact_pack.source_url

        prompt_tokens = sum(c.prompt_tokens for c in calls)
        completion_tokens = sum(c.completion_tokens for c in calls)
        cached_tokens = sum(c.cached_tokens for c in calls)
        total_tokens = sum(c.total_tokens for c in calls)
        cost_usd = round(sum(c.estimated_cost_usd for c in calls), 8)
        savings = max(
            0.0,
            min(100.0, round((1.0 - (total_tokens / _NAIVE_MULTIMODAL_BASELINE)) * 100.0, 2)),
        )

        timeline.token_usage = TokenUsageReport(
            calls=calls,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_tokens=cached_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=cost_usd,
            naive_multimodal_baseline_tokens=_NAIVE_MULTIMODAL_BASELINE,
            savings_percentage=savings,
        )
        return timeline

    def _ensure_visual_spec(
        self,
        beat: SceneBeat,
        fact_pack: FactPack,
        club: str,
        idx: int,
    ) -> None:
        """Populate a fallback visual spec if the beat's matching spec field is None."""
        kind = beat.visual_kind
        if kind == VisualKind.TACTICAL_2D and beat.tactical is None:
            beat.tactical = self._default_tactical_spec(fact_pack, club)
        elif kind == VisualKind.FREEZE_CALLOUT and beat.freeze_callout is None:
            beat.freeze_callout = FreezeCalloutSpec(
                source_timestamp=self._first_clip_start(fact_pack),
                focus_x=54.0,
                focus_y=46.0,
                radius_pct=12.0,
                callout_text=beat.on_screen_text or f"Celah pertahanan {club}",
                arrow_from=[30.0, 62.0],
            )
        elif kind == VisualKind.STAT_COMPARISON and beat.stat_comparison is None:
            beat.stat_comparison = self._build_stat_comparison(fact_pack, club)
        elif kind == VisualKind.LEAGUE_TABLE and beat.league_table is None:
            beat.league_table = self._build_league_table(fact_pack, club)
        elif kind == VisualKind.EDITORIAL_CARD and beat.editorial_card is None:
            beat.editorial_card = EditorialCardSpec(
                kicker=club.upper(),
                headline=beat.on_screen_text or fact_pack.topic,
                body=beat.narration[:180] if beat.narration else fact_pack.topic,
                accent_color="#F59E0B",
            )
        elif kind == VisualKind.VIDEO_CLIP and beat.video_clip is None:
            clip_start = self._first_clip_start(fact_pack)
            clip_end = self._first_clip_end(fact_pack, clip_start + beat.target_duration)
            if clip_end <= clip_start:
                clip_end = clip_start + beat.target_duration
            beat.video_clip = VideoClipSpec(
                start_time=clip_start,
                end_time=clip_end,
                keep_original_audio=True,
                original_audio_volume=0.25 if len(beat.narration.strip()) > 20 else 0.95,
                top_banner_text=beat.on_screen_text,
            )

    @staticmethod
    def _first_clip_start(fact_pack: FactPack) -> float:
        if fact_pack.candidate_clips:
            return max(0.0, float(fact_pack.candidate_clips[0].get("start_time", 0.0)))
        return 0.0

    @staticmethod
    def _first_clip_end(fact_pack: FactPack, default_end: float) -> float:
        if fact_pack.candidate_clips:
            end = float(fact_pack.candidate_clips[0].get("end_time", default_end))
            return max(0.5, end)
        return max(0.5, default_end)

    def _generate_rule_based(self, fact_pack: FactPack, target_duration: float) -> StoryTimeline:
        """Build a complete Indonesian football StoryTimeline deterministically at 0 tokens."""
        fmt = fact_pack.format
        club = fact_pack.club_focus or "Persija Jakarta"
        topic = fact_pack.topic
        story_id = f"story_{uuid.uuid4().hex[:8]}"

        if fmt == StoryFormat.FOOTBALL_BREAKDOWN:
            beats = self._beats_football_breakdown(fact_pack, club, target_duration)
            hook_line = f"Ini dia celah fatal yang bikin {club} kebobolan!"
            question = f"Menurutmu, siapa yang paling bertanggung jawab di momen {club} ini?"
        elif fmt == StoryFormat.CONTEXT_BEHIND_CLIP:
            beats = self._beats_context_behind_clip(fact_pack, club, target_duration)
            hook_line = f"Jangan cuma lihat cuplikannya—ini cerita di balik momen {club}!"
            question = f"Setuju nggak kalau momen {club} ini jadi titik balik musim?"
        elif fmt == StoryFormat.PAUSE_HOOK:
            beats = self._beats_context_behind_clip(fact_pack, club, target_duration)
            hook_line = "Menurutmu, apa yang terjadi setelah ini?"
            beats[0].narration = hook_line
            beats[0].on_screen_text = hook_line
            beats[0].sfx = SfxCue.NONE
            beats[0].target_duration = beats[1].target_duration
            beats[1].visual_kind = VisualKind.EDITORIAL_CARD
            question = "Bagian mana yang paling menentukan menurutmu?"
        elif fmt == StoryFormat.FOOTBALL_COMPARISON:
            beats = self._beats_football_comparison(fact_pack, club, target_duration)
            hook_line = f"Angka nggak bisa bohong: duel data panas {club}!"
            question = "Kalau disuruh pilih satu buat starter tim kamu, pilih yang mana?"
        elif fmt == StoryFormat.UNTOLD_STORY:
            beats = self._beats_untold_story(fact_pack, club, target_duration)
            hook_line = f"Jarang yang tahu! Kisah di balik layar {club}."
            question = f"Momen {club} mana lagi yang layak dibongkar ceritanya?"
        else:  # StoryFormat.FOOTBALL_WHAT_IF
            beats = self._beats_football_what_if(fact_pack, club, target_duration)
            hook_line = f"Bagaimana kalau skenario ini benar-benar terjadi di klasemen?"
            question = f"Apakah {club} sanggup mengamankan target papan atas musim ini?"

        clean_club_tag = "".join(ch for ch in club if ch.isalnum()) or "Liga1"
        return StoryTimeline(
            story_id=story_id,
            title=topic,
            format=fmt,
            club_focus=fact_pack.club_focus,
            language=fact_pack.language,
            hook_line=hook_line,
            engagement_question=question,
            social_caption=f"{hook_line} {question}",
            hashtags=["SepakBolaIndonesia", "Liga1", clean_club_tag, "AnalisisBola"],
            source_url=fact_pack.source_url,
            beats=beats,
        )

    def _beats_football_breakdown(
        self, fact_pack: FactPack, club: str, target_duration: float
    ) -> List[SceneBeat]:
        scale = max(0.75, min(1.25, target_duration / 34.2))
        tactical_spec = self._default_tactical_spec(fact_pack, club)
        return [
            SceneBeat(
                beat_id="beat_1_hook",
                role=BeatRole.HOOK,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration=f"Perhatikan satu detik krusial ini—di sinilah struktur bertahan {club} pecah.",
                on_screen_text=f"CELAH FATAL {club.upper()}",
                target_duration=round(3.2 * scale, 2),
                zoom_effect="fast_punch",
                sfx=SfxCue.WHOOSH,
                editorial_card=EditorialCardSpec(
                    kicker="BEDAH TAKTIK",
                    headline=fact_pack.topic,
                    body=f"Fokus pada pergeseran garis belakang {club} di sepertiga akhir.",
                    accent_color="#E11D48",
                ),
            ),
            SceneBeat(
                beat_id="beat_2_context",
                role=BeatRole.CONTEXT,
                visual_kind=VisualKind.TACTICAL_2D,
                narration=(
                    f"Awalnya blok tengah {club} terlihat rapi, tapi pressing tinggi dari sisi sayap "
                    "memaksa bek tengah keluar dari posisinya."
                ),
                on_screen_text="PRESSING MEMANCING BEK KELUAR",
                target_duration=round(8.5 * scale, 2),
                zoom_effect="subtle_in",
                sfx=SfxCue.NONE,
                tactical=TacticalSceneSpec(
                    headline=f"FASE BUILD-UP LAWAN {club.upper()}",
                    subheadline="Blok tengah mulai tertarik ke sisi bola",
                    home_name=club[:20].upper(),
                    away_name="LAWAN",
                    ball_start=[24.0, 58.0],
                    ball_end=[36.0, 44.0],
                    players=[
                        PlayerMarker(id="h_cb", label="CB", team="home", start_x=48.0, start_y=72.0, end_x=38.0, end_y=64.0),
                        PlayerMarker(id="h_cm", label="6", team="home", start_x=44.0, start_y=52.0, end_x=35.0, end_y=48.0),
                        PlayerMarker(id="a_w", label="11", team="away", start_x=22.0, start_y=55.0, end_x=28.0, end_y=42.0),
                    ],
                    arrows=[
                        TacticalArrow(from_x=24.0, from_y=58.0, to_x=36.0, to_y=44.0, style="pass", label="Umpan pancingan"),
                    ],
                ),
            ),
            SceneBeat(
                beat_id="beat_3_analysis",
                role=BeatRole.ANALYSIS,
                visual_kind=VisualKind.TACTICAL_2D,
                narration=(
                    f"Lihat ruang half-space kanan yang terbuka lebar! Begitu bek {club} telat menutup "
                    "jalur lari, umpan terobosan langsung mengunci kiper tanpa kawalan."
                ),
                on_screen_text="HALF-SPACE TERBUKA LEBAR",
                target_duration=round(16.0 * scale, 2),
                zoom_effect="subtle_in",
                sfx=SfxCue.IMPACT,
                tactical=tactical_spec,
            ),
            SceneBeat(
                beat_id="beat_4_engagement",
                role=BeatRole.ENGAGEMENT,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration=(
                    f"Jadi menurut kamu, salah koordinasi bek atau gelandang bertahan yang telat turun?"
                ),
                on_screen_text="SALAH BEK ATAU GELANDANG?",
                target_duration=round(6.5 * scale, 2),
                zoom_effect="subtle_out",
                sfx=SfxCue.POP,
                editorial_card=EditorialCardSpec(
                    kicker="DISKUSI SUPORTER",
                    headline="Siapa yang paling bertanggung jawab?",
                    body=f"Tulis analisis singkatmu soal lini belakang {club} di kolom komentar.",
                    accent_color="#F59E0B",
                ),
            ),
        ]

    def _beats_context_behind_clip(
        self, fact_pack: FactPack, club: str, target_duration: float
    ) -> List[SceneBeat]:
        scale = max(0.75, min(1.25, target_duration / 33.2))
        snippet = (
            fact_pack.candidate_clips[0].get("snippet")
            if fact_pack.candidate_clips
            else ""
        ) or f"Detik-detik krusial {club} di lapangan."
        context_beat = SceneBeat(
            beat_id="beat_2_context",
            role=BeatRole.CONTEXT,
            visual_kind=VisualKind.VIDEO_CLIP,
            narration=(
                f"Di momen ini tensi pertandingan {club} sedang memuncak, dan keputusan sepersekian "
                "detik langsung mengubah arah laga."
            ),
            on_screen_text=fact_pack.video_title or fact_pack.topic,
            target_duration=round(9.5 * scale, 2),
            zoom_effect="none",
            sfx=SfxCue.NONE,
        )

        return [
            SceneBeat(
                beat_id="beat_1_hook",
                role=BeatRole.HOOK,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration=f"Banyak yang cuma lihat klipnya, padahal cerita di balik momen {club} ini jauh lebih gila!",
                on_screen_text="CERITA DI BALIK KLIP",
                target_duration=round(3.2 * scale, 2),
                zoom_effect="fast_punch",
                sfx=SfxCue.WHOOSH,
                editorial_card=EditorialCardSpec(
                    kicker="BEHIND THE CLIP",
                    headline=fact_pack.topic,
                    body=f"Fokus: {club}",
                    accent_color="#F59E0B",
                ),
            ),
            context_beat,
            SceneBeat(
                beat_id="beat_3_analysis",
                role=BeatRole.ANALYSIS,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration=(
                    f"Sebelum insiden itu terjadi, {club} sebenarnya sudah menekan sejak menit awal. "
                    "Tekanan tribun dan kelelahan transisi bikin situasi makin panas."
                ),
                on_screen_text="FAKTA YANG JARANG DISOROT",
                target_duration=round(14.0 * scale, 2),
                zoom_effect="pan_up",
                sfx=SfxCue.IMPACT,
                editorial_card=EditorialCardSpec(
                    kicker="LATAR BELAKANG",
                    headline="Kenapa momen ini bisa terjadi?",
                    body=fact_pack.extra_notes[:180] if fact_pack.extra_notes else snippet[:180],
                    accent_color="#E11D48",
                ),
            ),
            SceneBeat(
                beat_id="beat_4_engagement",
                role=BeatRole.ENGAGEMENT,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration="Kalau kamu ada di posisi pelatih saat itu, keputusan apa yang bakal kamu ambil?",
                on_screen_text="KEPUTUSAN KAMU?",
                target_duration=round(6.5 * scale, 2),
                zoom_effect="subtle_out",
                sfx=SfxCue.POP,
                editorial_card=EditorialCardSpec(
                    kicker="OPINI KAMU",
                    headline="Wajar atau harusnya bisa dicegah?",
                    body="Drop pendapatmu di kolom komentar!",
                    accent_color="#10B981",
                ),
            ),
        ]

    def _beats_football_comparison(
        self, fact_pack: FactPack, club: str, target_duration: float
    ) -> List[SceneBeat]:
        scale = max(0.75, min(1.25, target_duration / 33.7))
        stat_spec = self._build_stat_comparison(fact_pack, club)
        return [
            SceneBeat(
                beat_id="beat_1_hook",
                role=BeatRole.HOOK,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration=f"Siapa yang sebenarnya lebih tajam musim ini? Data {stat_spec.left_name} vs {stat_spec.right_name} bikin kaget!",
                on_screen_text="DUEL STATISTIK PANAS",
                target_duration=round(3.2 * scale, 2),
                zoom_effect="fast_punch",
                sfx=SfxCue.WHOOSH,
                editorial_card=EditorialCardSpec(
                    kicker="HEAD TO HEAD",
                    headline=f"{stat_spec.left_name} vs {stat_spec.right_name}",
                    body=fact_pack.topic,
                    accent_color="#F59E0B",
                ),
            ),
            SceneBeat(
                beat_id="beat_2_context",
                role=BeatRole.CONTEXT,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration="Sekilas keduanya terlihat punya peran mirip di Liga 1, tapi kontribusi nyatanya di lapangan sangat kontras.",
                on_screen_text="BEDA PERAN DI LAPANGAN",
                target_duration=round(8.5 * scale, 2),
                zoom_effect="subtle_in",
                sfx=SfxCue.NONE,
                editorial_card=EditorialCardSpec(
                    kicker="KONTEKS DATA",
                    headline="Bukan cuma soal gol",
                    body="Kita ukur dari xG, umpan kunci, progresi bola, dan efektivitas duel.",
                    accent_color="#2563EB",
                ),
            ),
            SceneBeat(
                beat_id="beat_3_analysis",
                role=BeatRole.ANALYSIS,
                visual_kind=VisualKind.STAT_COMPARISON,
                narration=(
                    f"Lihat perbandingannya: {stat_spec.left_name} unggul di efisiensi akhir, "
                    f"sementara {stat_spec.right_name} lebih dominan membangun serangan."
                ),
                on_screen_text="PERBANDINGAN METRIK KUNCI",
                target_duration=round(15.5 * scale, 2),
                zoom_effect="subtle_in",
                sfx=SfxCue.IMPACT,
                stat_comparison=stat_spec,
            ),
            SceneBeat(
                beat_id="beat_4_engagement",
                role=BeatRole.ENGAGEMENT,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration=f"Kalau harus pilih satu buat tim favoritmu, pilih {stat_spec.left_name} atau {stat_spec.right_name}?",
                on_screen_text="PILIH MANA?",
                target_duration=round(6.5 * scale, 2),
                zoom_effect="subtle_out",
                sfx=SfxCue.POP,
                editorial_card=EditorialCardSpec(
                    kicker="DEBAT NETIZEN",
                    headline=f"{stat_spec.left_name} atau {stat_spec.right_name}?",
                    body="Tulis pilihanmu beserta alasannya di komentar!",
                    accent_color="#E11D48",
                ),
            ),
        ]

    def _beats_untold_story(
        self, fact_pack: FactPack, club: str, target_duration: float
    ) -> List[SceneBeat]:
        scale = max(0.75, min(1.25, target_duration / 34.0))
        notes = fact_pack.extra_notes or f"Perjalanan penuh tekanan {club} yang jarang disorot kamera."
        return [
            SceneBeat(
                beat_id="beat_1_hook",
                role=BeatRole.HOOK,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration=f"Cerita ini jarang masuk berita utama, tapi justru jadi titik balik terbesar {club}.",
                on_screen_text="KISAH YANG JARANG TERUNGKAP",
                target_duration=round(3.5 * scale, 2),
                zoom_effect="fast_punch",
                sfx=SfxCue.WHOOSH,
                editorial_card=EditorialCardSpec(
                    kicker="UNTOLD STORY",
                    headline=fact_pack.topic,
                    body=f"Sorotan khusus: {club}",
                    accent_color="#F59E0B",
                ),
            ),
            SceneBeat(
                beat_id="beat_2_context",
                role=BeatRole.CONTEXT,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration=f"Semua bermula saat ruang ganti {club} berada di bawah tekanan berat jelang laga krusial.",
                on_screen_text="TEKANAN DI RUANG GANTI",
                target_duration=round(9.0 * scale, 2),
                zoom_effect="subtle_in",
                sfx=SfxCue.NONE,
                editorial_card=EditorialCardSpec(
                    kicker="AWAL MULA",
                    headline="Situasi sulit sebelum kick-off",
                    body=notes[:180],
                    accent_color="#2563EB",
                ),
            ),
            SceneBeat(
                beat_id="beat_3_analysis",
                role=BeatRole.ANALYSIS,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration=f"Keputusan berani di luar lapangan akhirnya mengubah mentalitas skuad {club} sepanjang sisa musim.",
                on_screen_text="TITIK BALIK MENTALITAS",
                target_duration=round(15.0 * scale, 2),
                zoom_effect="pan_up",
                sfx=SfxCue.IMPACT,
                editorial_card=EditorialCardSpec(
                    kicker="MOMEN PENENTU",
                    headline="Mental juara lahir dari krisis",
                    body=f"Konsistensi {club} meningkat drastis setelah perubahan pendekatan tim.",
                    accent_color="#E11D48",
                ),
            ),
            SceneBeat(
                beat_id="beat_4_engagement",
                role=BeatRole.ENGAGEMENT,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration=f"Kisah klub Liga Indonesia mana lagi yang menurutmu wajib kita bahas berikutnya?",
                on_screen_text="REQUEST KLUB BERIKUTNYA",
                target_duration=round(6.5 * scale, 2),
                zoom_effect="subtle_out",
                sfx=SfxCue.POP,
                editorial_card=EditorialCardSpec(
                    kicker="KOMUNITAS",
                    headline="Komentar kisah favoritmu!",
                    body=f"Tag teman sesama pendukung {club}.",
                    accent_color="#10B981",
                ),
            ),
        ]

    def _beats_football_what_if(
        self, fact_pack: FactPack, club: str, target_duration: float
    ) -> List[SceneBeat]:
        scale = max(0.75, min(1.25, target_duration / 33.7))
        table_spec = self._build_league_table(fact_pack, club)
        return [
            SceneBeat(
                beat_id="beat_1_hook",
                role=BeatRole.HOOK,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration=f"Gimana jadinya klasemen Liga Indonesia kalau skenario {club} ini benar-benar terjadi?",
                on_screen_text="SKENARIO KLASEMEN LIGA 1",
                target_duration=round(3.2 * scale, 2),
                zoom_effect="fast_punch",
                sfx=SfxCue.WHOOSH,
                editorial_card=EditorialCardSpec(
                    kicker="WHAT IF",
                    headline=fact_pack.topic,
                    body=f"Simulasi dampak poin untuk {club}.",
                    accent_color="#F59E0B",
                ),
            ),
            SceneBeat(
                beat_id="beat_2_context",
                role=BeatRole.CONTEXT,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration="Selisih poin di papan atas dan zona merah musim ini super tipis—satu hasil imbang saja bisa mengubah segalanya.",
                on_screen_text="SELISIH POIN SUPER TIPIS",
                target_duration=round(8.5 * scale, 2),
                zoom_effect="subtle_in",
                sfx=SfxCue.NONE,
                editorial_card=EditorialCardSpec(
                    kicker="KONDISI SAAT INI",
                    headline="Perebutan takhta & zona degradasi",
                    body="Satu kemenangan beruntun bisa langsung melesatkan posisi di tabel.",
                    accent_color="#2563EB",
                ),
            ),
            SceneBeat(
                beat_id="beat_3_analysis",
                role=BeatRole.ANALYSIS,
                visual_kind=VisualKind.LEAGUE_TABLE,
                narration=(
                    f"Dalam simulasi akhir musim ini, {club} mengunci posisi krusial sementara persaingan "
                    "zona kontinental, play-off, dan degradasi ditentukan lewat selisih gol."
                ),
                on_screen_text="SIMULASI KLASEMEN AKHIR",
                target_duration=round(15.5 * scale, 2),
                zoom_effect="subtle_in",
                sfx=SfxCue.IMPACT,
                league_table=table_spec,
            ),
            SceneBeat(
                beat_id="beat_4_engagement",
                role=BeatRole.ENGAGEMENT,
                visual_kind=VisualKind.EDITORIAL_CARD,
                narration=f"Realistis nggak skenario {club} finis di posisi segitu musim ini?",
                on_screen_text="REALISTIS ATAU HALU?",
                target_duration=round(6.5 * scale, 2),
                zoom_effect="subtle_out",
                sfx=SfxCue.POP,
                editorial_card=EditorialCardSpec(
                    kicker="PREDIKSI KAMU",
                    headline=f"Finis peringkat berapa {club} nanti?",
                    body="Tulis prediksi klasemen akhir versimu di komentar!",
                    accent_color="#E11D48",
                ),
            ),
        ]

    @staticmethod
    def _default_tactical_spec(fact_pack: FactPack, club: str) -> TacticalSceneSpec:
        return TacticalSceneSpec(
            headline=fact_pack.topic[:56],
            subheadline=f"Eksploitasi half-space di lini belakang {club}",
            home_name=club[:20].upper(),
            away_name="LAWAN",
            home_color="#E11D48",
            away_color="#2563EB",
            ball_start=[32.0, 48.0],
            ball_end=[68.0, 26.0],
            players=[
                PlayerMarker(id="h_cb1", label="CB", team="home", start_x=46.0, start_y=70.0, end_x=38.0, end_y=62.0, highlight=True),
                PlayerMarker(id="h_cb2", label="CB", team="home", start_x=60.0, start_y=72.0, end_x=58.0, end_y=70.0),
                PlayerMarker(id="h_rb", label="RB", team="home", start_x=78.0, start_y=68.0, end_x=80.0, end_y=56.0),
                PlayerMarker(id="a_cm", label="8", team="away", start_x=32.0, start_y=48.0, end_x=36.0, end_y=45.0),
                PlayerMarker(id="a_rw", label="7", team="away", start_x=72.0, start_y=50.0, end_x=68.0, end_y=26.0, highlight=True),
            ],
            arrows=[
                TacticalArrow(from_x=32.0, from_y=48.0, to_x=68.0, to_y=26.0, style="pass", label="Through pass"),
                TacticalArrow(from_x=72.0, from_y=50.0, to_x=68.0, to_y=26.0, style="danger", label="Blind-side run"),
            ],
            zones=[
                PitchZone(x1=58.0, y1=18.0, x2=78.0, y2=40.0, label="HALF-SPACE TERBUKA", color="red"),
            ],
        )

    @staticmethod
    def _build_stat_comparison(fact_pack: FactPack, club: str) -> StatComparisonSpec:
        payload = fact_pack.stats_payload or {}
        raw_metrics = payload.get("metrics")
        metrics: List[StatMetricItem] = []
        if isinstance(raw_metrics, list):
            for item in raw_metrics:
                if isinstance(item, dict) and "label" in item and "left_value" in item and "right_value" in item:
                    metrics.append(StatMetricItem.model_validate(item))

        if not metrics:
            metrics = [
                StatMetricItem(label="xG / 90", left_value=0.62, right_value=0.41, left_display="0.62", right_display="0.41"),
                StatMetricItem(label="Umpan Kunci / 90", left_value=1.8, right_value=3.1, left_display="1.8", right_display="3.1"),
                StatMetricItem(label="Progresi Bola / 90", left_value=4.2, right_value=6.7, left_display="4.2", right_display="6.7"),
                StatMetricItem(label="Duel Menang (%)", left_value=58.0, right_value=49.0, left_display="58%", right_display="49%"),
            ]

        return StatComparisonSpec(
            title=payload.get("title") or fact_pack.topic[:48],
            subtitle=payload.get("subtitle") or f"Komparasi performa kunci {club}",
            left_name=payload.get("left_name") or f"Striker {club}",
            right_name=payload.get("right_name") or "Playmaker Rival",
            left_team=payload.get("left_team") or club,
            right_team=payload.get("right_team") or "PSM Makassar",
            metrics=metrics,
        )

    @staticmethod
    def _build_league_table(fact_pack: FactPack, club: str) -> LeagueTableSpec:
        payload = fact_pack.stats_payload or {}
        raw_rows = payload.get("rows")
        rows: List[LeagueTableRow] = []
        if isinstance(raw_rows, list):
            for row in raw_rows:
                if isinstance(row, dict) and "club" in row and "points" in row:
                    rows.append(LeagueTableRow.model_validate(row))

        if not rows:
            focus_name = club if club not in ("Persib Bandung", "PSM Makassar", "Borneo FC") else "Persija Jakarta"
            rows = [
                LeagueTableRow(position=1, club="Persib Bandung", played=34, points=72, goal_diff=31, zone="champion", highlight=(club == "Persib Bandung")),
                LeagueTableRow(position=2, club=focus_name, played=34, points=69, goal_diff=25, zone="continental", highlight=True),
                LeagueTableRow(position=3, club="PSM Makassar", played=34, points=65, goal_diff=19, zone="continental", highlight=(club == "PSM Makassar")),
                LeagueTableRow(position=15, club="Barito Putera", played=34, points=34, goal_diff=-14, zone="playoff"),
                LeagueTableRow(position=16, club="PSS Sleman", played=34, points=31, goal_diff=-19, zone="relegation"),
            ]

        return LeagueTableSpec(
            title=payload.get("title") or f"Simulasi Klasemen: {club}",
            subtitle=payload.get("subtitle") or "Proyeksi akhir musim Liga 1 Indonesia",
            rows=rows,
        )
