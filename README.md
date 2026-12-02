# 🎬 AutoClip Studio v2.0 (Enterprise Edition) - Powered by `uv` ⚡

> **Automated Clipping & AI Football Storytelling Engine (9:16 Vertical Video Pipeline)**

Panduan untuk AI yang menjalankan repo ini: [AGENTS.md](AGENTS.md) — setup, render, review, storytelling workflow, dan pengiriman draft TikTok.

AutoClip Studio v2.0 is an enterprise-grade engine designed to automate the process of converting long-form YouTube videos into high-engagement **Shorts, TikToks, and Instagram Reels**, now expanded with a **Next-Gen AI Football Storytelling** pipeline (`autoclip story`) that combines token-frugal AI scripting, programmatic 1080×1920 visual templates, Indonesian/English TTS voice-overs, and multi-scene FFmpeg composition.

Equipped with modern Python project tooling managed entirely by **[Astral uv](https://github.com/astral-sh/uv)** for near-instant package resolution, reproducible builds, and seamless execution.

---

## 🏗️ Architecture Overview

```mermaid
flowchart TD
    A[YouTube URL] --> B[YouTubeExtractor (yt-dlp)]
    B -->|Heatmap Array| C[Signal Processing & Peak Detection]
    B -->|Timed Captions| D[Transcript Parser & Sentence Snapper]
    B -->|Viewer Comments| E[Comment Timestamp Miner]
    B -->|Chapters| F[Chapter Alignment]
    
    C --> G[ScoringEngine (Composite Weighting)]
    D --> G
    E --> G
    F --> G
    
    G --> H[Ranked Highlight Candidates]
    H --> I[VideoEditor (FFmpeg Pipeline)]
    
    I -->|Section Download| J[Fast Byte-Range Stream Slice]
    I -->|Stylized ASS| K[TikTok/Shorts Burned Subtitles]
    I -->|Filtergraph| L[16:9 to 9:16 Blurred Background]
    I -->|Audio Filter| M[EBU R128 Audio Normalization]
    
    L --> N[Rendered Production MP4 Files]
    M --> N
    K --> N
```

---

## ⚡ Core Enterprise Features

### 1. Multi-Modal Engagement Scoring Engine
* **YouTube Heatmap Curve ("Most Replayed"):** Extracts the 100-point normalized intensity curve from YouTube player metadata. Applies Gaussian/moving-average smoothing and local maxima peak detection with prominence filtering and minimum distance constraints.
* **Sentence-Snapping Algorithm:** An enterprise video clipper never cuts a speaker mid-word or mid-sentence. AutoClip analyzes word/sentence timestamps from captions, finding the preceding silence/punctuation and snapping the cut smoothly to complete thoughts.
* **Viewer Comment Timestamp Mining:** Penonton sering menandai momen emas di kolom komentar (*"14:20 ngakak banget wkwk"*). AutoClip mengekstrak timestamp dari komentar, menimbangnya dengan `log1p(like_count)`, dan memberikan dorongan skor (*boost*) ke kandidat segmen terkait.
* **Chapter Alignment:** Memberikan bonus relevansi pada pembukaan babak/topik video.

### 2. High-Speed Selective Stream Slicing
* Menggunakan fitur `yt-dlp` download range (`--download-sections`) sehingga sistem **hanya mendownload segmen 30–60 detik yang dibutuhkan**, menghemat bandwidth dan waktu pemrosesan hingga 95% dibandingkan mendownload video 4K berdurasi 2 jam secara utuh.

### 3. Studio-Quality 9:16 Video Reframing (FFmpeg)
* **`blur_background`:** Format standar industri TikTok/Shorts. Video latar diperbesar dan diberi *Gaussian box-blur* serta sedikit *darkening*, dengan video asli 16:9 ditaruh di tengah horizontal dan vertikal secara tajam.
* **`center_crop`:** Crop vertikal 1080x1920 tepat di tengah.
* **`fit`:** Letterbox bersih dengan rasio aspek terjaga.
* **Stylized Subtitles (ASS):** Otomatis men-generate subtitle *high-impact* bergaya TikTok (kuning/putih tebal dengan outline hitam dan shadow kontras tinggi).
* **Audio Mastering (EBU R128):** Normalisasi audio ke -16 LUFS broadcast standard menggunakan filter `loudnorm`.

---

## 🚀 Quick Start with `uv`

### Prerequisites
* Python 3.11+
* [FFmpeg](https://ffmpeg.org/) installed and available in system PATH.
* [uv](https://docs.astral.sh/uv/) installed.

### 1. Setup & Sync Dependencies
```bash
# Clone the repository
cd youtube-cut

# Instant environment sync with uv (takes < 1 second!)
uv sync
```

---

## ⚡ Quickstart Runner Scripts (`clip.ps1` & `clip.sh`)

Untuk kemudahan operasional harian tanpa perlu mengingat parameter panjang:

### Di Windows (PowerShell):
```powershell
# Mode interaktif (akan menanyakan URL):
.\clip.ps1

# Langsung render 1 klip terbaik:
.\clip.ps1 "https://www.youtube.com/watch?v=VIDEO_ID"

# Langsung render dan kirim via Wormhole setelah selesai:
.\clip.ps1 "https://www.youtube.com/watch?v=VIDEO_ID" -Wormhole

# Hanya kirim file klip yang sudah ada via Wormhole:
.\clip.ps1 -Send

# Hanya analisis momen tanpa render:
.\clip.ps1 "https://www.youtube.com/watch?v=VIDEO_ID" -AnalyzeOnly
```

### Di Linux / macOS / Git Bash:
```bash
# Berikan izin eksekusi sekali:
chmod +x clip.sh

# Mode interaktif (akan menanyakan URL):
./clip.sh

# Langsung render 1 klip terbaik:
./clip.sh "https://www.youtube.com/watch?v=VIDEO_ID"

# Langsung render dan kirim via Wormhole setelah selesai:
./clip.sh "https://www.youtube.com/watch?v=VIDEO_ID" -W

# Hanya kirim file klip yang sudah ada via Wormhole:
./clip.sh --send

# Hanya analisis momen tanpa render:
./clip.sh "https://www.youtube.com/watch?v=VIDEO_ID" -A
```

---

## 🖥️ Command Line Interface (CLI via `uv run`)

Jalankan perintah langsung dengan `uv run autoclip`:

### 1. Analisis Video & Deteksi Highlight (Cepat, Tanpa Render Video)
Perintah ini mengekstrak metadata, menganalisis heatmap, dan mencetak tabel kandidat klip terbaik lengkap dengan skor dan snippet kalimatnya:
```bash
uv run autoclip analyze "https://www.youtube.com/watch?v=VIDEO_ID"
```

### 2. Render Otomatis Klip Siap Upload
Perintah ini langsung memproses dan merender top $N$ klip vertikal 9:16 ke folder `./output`:
```bash
uv run autoclip clip "https://www.youtube.com/watch?v=VIDEO_ID" --top 3 --aspect 9:16 --mode blur_background
```

#### CLI Options:
* `--top <int>`: Jumlah klip terbaik yang ingin dihasilkan (default: 3).
* `--aspect {9:16, 1:1, 16:9}`: Rasio aspek video target (default: `9:16`).
* `--mode {blur_background, center_crop, fit}`: Mode reframing (default: `blur_background`).
* `--min-dur <float>`: Durasi minimum klip dalam detik (default: 25.0).
* `--max-dur <float>`: Durasi maksimum klip dalam detik (default: 60.0).
* `--sub-lang <str>`: Bahasa subtitle prioritas (default: `id`, fallback: `en`, jika keduanya tidak ada: no-subs).
* `--bitrate <str>`: Video bitrate target (default: `6000k`).
* `--preset <str>`: FFmpeg preset (default: `fast`).
* `--json`: Mengeluarkan output dalam format JSON mentah (cocok untuk integrasi Telegram Bot / Backend).
* `--no-subs`: Menonaktifkan pembakaran subtitle pada video.
* `--no-loudnorm`: Menonaktifkan normalisasi volume audio.
* `--no-audio`: Menonaktifkan analisis audio fisik FFmpeg.
* `--wormhole`: Langsung kirim hasil klip via Magic Wormhole setelah selesai render.
* `--qr`: Menampilkan kode QR di terminal agar mudah di-scan dari HP.
* `--out <path>`: Direktori tujuan file MP4 (default: `./output`).

---

## ⚽ Next-Gen: AI Football Storytelling (`autoclip story`)

AutoClip Studio v2.0 introduces `autoclip story`, a token-frugal storytelling engine tailored for **30–45 second vertical football content** (Liga Indonesia / Liga 1, Timnas, and global football analysis). Instead of sending heavy raw video frames to multimodal LLMs, it prepares a compact local `FactPack`, directs a 4-beat `StoryTimeline` JSON, synthesizes audio-driven voice-overs + procedural SFX, renders crisp 1080×1920 programmatic templates, and composes a final MP4 ready for TikTok/Reels/Shorts.

### Architecture Flow

```mermaid
flowchart LR
    A["FactPack Pre-Filter (0 tok)"] --> B["AI StoryDirector (Gemini / OpenAI / Rule-Based)"]
    B --> C["StoryTimeline JSON (4 Beats: Hook, Context, Analysis, Engagement)"]
    C --> D["VoiceOverSynthesizer + Procedural SFX"]
    C --> E["1080x1920 Programmatic Visual Templates"]
    D --> F["TimelineComposer (FFmpeg Multi-Scene)"]
    E --> F
    F --> G["Tebar.app Draft / Publish"]
```

### Story presets

| CLI `--format` | Style |
| --- | --- |
| `pause_hook` | Freeze the action for a spoken question, resume footage, and overlay stacked editorial cards. |
| `focus_track` | Reframe a match highlight for vertical video with moving zoom, optional player markers, and original match audio. |

`pause_hook` uses Ardi by default. For a local `focus_track` highlight, create a `story skeleton --format focus_track` and edit the `video_clip` source range before rendering. For YouTube, `story generate --format focus_track --url "YOUTUBE_URL"` selects a candidate range for review. Existing `jj_mix` scripts open as `focus_track`.

`focus_track` estimates framing from the pitch, visible players, and possible ball positions. The camera widens when subjects spread out or detection is uncertain. Set `video_clip.framing` to use a reviewed camera path with zoom levels from 1 to 3.15. Review that the ball and relevant players stay visible through the action.

To mark a verified player before an action, set `video_clip.player_focus` to a short cue such as `{"name":"Ayase Ueda","start":1.45,"end":2.05,"x":0.275,"y":0.55,"end_x":0.286,"end_y":0.577}`. Times are in seconds from the start of the clip. Coordinates are normalized to the source frame. Omit both end coordinates for a stationary player.

### Hybrid Token Efficiency

* **~3,000–5,800 tokens/video vs ~60,000 naive multimodal tokens** (tracked in every output's `token_usage` report against `naive_multimodal_baseline_tokens = 60000`, achieving **>90% token savings**).
* **Local Pre-Filtering (`FactPack`):** Metadata, candidate clips, and top comments are filtered locally (0 LLM tokens, capped by `AUTOCLIP_MAX_FACTPACK_TOKENS`, default `2500`) before invoking the LLM.
* **2-Stage Smart Routing:** Lightweight `filter` stage runs only when context exceeds threshold, followed by the `writer` stage outputting validated 4-beat `StoryTimeline` JSON (`hook`, `context`, `analysis`, `engagement`).
* **0-Token Offline Fallback (`rule_based`):** Generates Indonesian story scripts offline when no LLM API key is configured or when `AUTOCLIP_LLM_PROVIDER=rule_based`.

Every story preset requires at least one `video_clip` beat with relevant original footage, alongside the hook and analysis visuals. Use footage you have permission to reuse. Supply `source_url` or a local `--source-video`, and set the clip's start and end in source seconds. Generated scripts and skeletons include a clip slot. Review the timestamps before rendering. A missing or unavailable clip stops the workflow.

AutoClip shares a cream, yellow, coral and ink palette across story graphics, clip mattes, and captions. Team colors and table status colors still identify their respective categories.

### Zero-API-Key Agent Mode (Recommended)

When running AutoClip Studio from an AI coding agent (Antigravity, T3 Code, Cursor, Claude Code), **no external `GEMINI_API_KEY` or `OPENAI_API_KEY` is required**—the host AI agent acts directly as the Journalist & Story Director, paired with free Indonesian neural voice-overs (`edge-tts`: `id-ID-ArdiNeural`), procedural FFmpeg SFX, and 1080×1920 programmatic templates:

```bash
# 1. (Optional) Extract local YouTube signals into a compact FactPack (0 LLM tokens)
uv run autoclip story prepare --url "https://www.youtube.com/watch?v=VIDEO_ID" --format pause_hook --out "./output/batch_story/fact_pack.json"

# 2. Generate a 0-token 4-beat StoryTimeline skeleton, then customize narration & visual specs
uv run autoclip story skeleton --format pause_hook --club "Persija Jakarta" --out "./output/batch_story/story_script.json"

# 3. Validate & auto-normalize timings, IDs, SFX, zoom cues, and layout limits
uv run autoclip story validate "./output/batch_story/story_script.json" --source-video "./source.mp4" --fix

# 4. Render locally with free Edge-TTS into 1080x1920 MP4
uv run autoclip story render "./output/batch_story/story_script.json" --source-video "./source.mp4" --tts edge --out "./output/batch_story"
```

### Standalone CLI Usage Examples (Headless / Optional API Keys)

```bash
# 1. Generate a 4-beat StoryTimeline JSON (script + visual specs + token report)
uv run autoclip story generate --topic "Gol telat Persija vs Persib di menit 89" --format pause_hook --club "Persija Jakarta"

# 2. Render an existing reviewed _script.json locally with TTS voice-over
uv run autoclip story render ./output/story_xxx_script.json --source-video "./source.mp4" --tts auto

# 3. End-to-end story run (generate + TTS + 1080x1920 templates + FFmpeg compose)
uv run autoclip story run --topic "Reaksi pelatih PSM usai laga tandang" --format pause_hook --url "https://www.youtube.com/watch?v=VIDEO_ID" --club "PSM Makassar" --out "./output/batch_story"

# 4. End-to-end story run with TikTok draft upload via Tebar.app
uv run autoclip story run --format focus_track --url "https://www.youtube.com/watch?v=VIDEO_ID" --out "./output/batch_story" --tebar --tebar-target "ACCOUNT_ID_TIKTOK" --tebar-draft
```

### Environment Configuration Variables

Configure these in `.env` or your shell environment (never commit real API keys):

| Variable | Default | Description |
| :--- | :--- | :--- |
| `AUTOCLIP_LLM_PROVIDER` | `auto` | LLM backend: `auto`, `gemini`, `openai`, or `rule_based` (0-token offline). |
| `GEMINI_API_KEY` | `""` | Google Gemini API key for `gemini` provider. |
| `OPENAI_API_KEY` | `""` | OpenAI API key for `openai` LLM and/or OpenAI TTS. |
| `AUTOCLIP_TTS_PROVIDER` | `auto` | Voice-over backend: `auto`, `edge` (Edge TTS), `openai`, or `synthetic`. |
| `AUTOCLIP_TTS_VOICE` | `id-ID-ArdiNeural` | Default Edge TTS voice ID for Indonesian narration. |

---

### 3. Kirim File Klip ke Perangkat Lain (Magic Wormhole P2P)
Fitur bawaan untuk mentransfer video hasil render langsung ke HP, laptop, atau server lain secara aman dan terenkripsi peer-to-peer tanpa perlu flashdisk, cloud drive, atau kabel data:

```bash
# Kirim klip video MP4 terbaru yang ada di folder ./output:
uv run autoclip send

# Kirim klip dengan menampilkan QR Code di terminal (mudah di-scan di HP):
uv run autoclip send --qr

# Kirim seluruh folder output (semua klip sekaligus):
uv run autoclip send --all

# Kirim file tertentu secara spesifik:
uv run autoclip send ./output/clip_01_30s.mp4
```

#### Cara Menerima di Perangkat Tujuan:
1. Di komputer / laptop tujuan, jalankan:
   ```bash
   wormhole receive <kode-yang-muncul>
   ```
2. Atau di HP Android/iOS, gunakan aplikasi **Wormhole** / terminal lalu masukkan kode (misal: `7-guitarist-revenge`) atau scan QR code yang tampil di terminal.

### 4. Publikasi Otomatis ke Media Sosial via [Tebar.app](https://docs.tebar.app) 🌐
Integrasi resmi dengan platform manajemen & otomasi media sosial **Tebar.app** untuk mendistribusikan klip video vertikal (TikTok, Instagram Reels, YouTube Shorts, Threads, Facebook Page, X) secara instan atau terjadwal.

#### Setup API Key:
Dapatkan API Key di dashboard [Tebar.app](https://docs.tebar.app):
```bash
# Linux / macOS:
export TEBAR_API_KEY="tb_live_..."

# Windows PowerShell:
$env:TEBAR_API_KEY="tb_live_..."
```
*(Atau simpan di file `.env`: `TEBAR_API_KEY=tb_live_...`)*

#### Perintah CLI Tebar:
```bash
# 1. Cek akun sosial media yang sudah terhubung di Tebar:
uv run autoclip tebar accounts

# 2. Upload video klip ke Media Library Tebar (tanpa langsung posting):
uv run autoclip tebar upload ./output/clip_01.mp4

# 3. Publikasikan klip terbaru ke semua akun sosial media:
uv run autoclip tebar post --latest --caption "Highlight seru hari ini! 🔥 #shorts #fyp"

# 4. Jadwalkan publikasi untuk waktu tertentu (ISO 8601):
uv run autoclip tebar post ./output/clip_01.mp4 --caption "Momen epik" --schedule "2026-11-20T10:00:00Z"

# 5. Posting ke akun spesifik saja (berdasarkan Account ID dari perintah accounts):
uv run autoclip tebar post --latest --target "acc_tiktok_123,acc_reels_456"
```

#### Otomatis Posting Saat Render Klip Selesai:
Cukup tambahkan flag `--tebar` (atau `-Tebar` di PowerShell / `-T` di Bash):
```bash
# Menggunakan CLI langsung:
uv run autoclip clip "https://www.youtube.com/watch?v=VIDEO_ID" --top 1 --tebar

# Menggunakan PowerShell Runner:
.\clip.ps1 "https://www.youtube.com/watch?v=VIDEO_ID" -Tebar -TebarCaption "Momen seru! #fyp"

# Menggunakan Bash Runner:
./clip.sh "https://www.youtube.com/watch?v=VIDEO_ID" --tebar --tebar-caption "Momen seru! #fyp"
```

---

## 🤖 Integrasi ke Platform Lain (Telegram Bot, Microservices, Worker)

AutoClip dirancang sebagai pure standalone CLI & Python Engine, sehingga sangat fleksibel dan aman diintegrasikan ke berbagai platform:

### 1. Integrasi via Python Module (Direct Import)
Untuk bot Telegram (Python `python-telegram-bot` atau `aiogram`) maupun backend FastAPI/Django eksternal:
```python
from autoclip.pipeline.orchestrator import PipelineOrchestrator
from autoclip.core.models import ClipperConfig

orchestrator = PipelineOrchestrator()

# 1. Analisis Cepat (Mendapatkan daftar kandidat highlight)
job_analysis = orchestrator.analyze("https://www.youtube.com/watch?v=VIDEO_ID")
for cand in job_analysis.candidates:
    print(f"Highlight: {cand.start_time}s - {cand.end_time}s | Hook: {cand.transcript_snippet}")

# 2. Render Klip
config = ClipperConfig(top_clips_count=1, output_dir="./output")
job_render = orchestrator.run_pipeline("https://www.youtube.com/watch?v=VIDEO_ID", config=config)
clip_file = job_render.rendered_clips[0].file_path
print("File tersimpan:", clip_file)

# 3. Publikasikan ke Media Sosial via Tebar.app
from autoclip.integrations.tebar import TebarClient
tebar = TebarClient()
if tebar.is_configured():
    res = tebar.publish_clip(file_path=clip_file, caption="Highlight Momen Terpilih! 🔥")
    print("Post ID di Tebar:", res["post"]["id"])
```

### 2. Integrasi via CLI Subprocess (Node.js, Go, PHP, Bash)
Gunakan flag `--json` untuk mendapatkan response terstruktur tanpa styling terminal:
```bash
# Analisis highlight
uv run autoclip analyze "https://www.youtube.com/watch?v=VIDEO_ID" --json

# Render klip
uv run autoclip clip "https://www.youtube.com/watch?v=VIDEO_ID" --top 1 --json
```

---

## 🐳 Docker Deployment with `uv`

Jalankan AutoClip dalam container Docker:

```bash
# Build container
docker build -t autoclip .

# Jalankan klip video
docker run --rm -v ${PWD}/output:/app/output autoclip clip "https://www.youtube.com/watch?v=VIDEO_ID" --top 1
```

---

## 🧪 Running Automated Tests with `uv`

```bash
uv run pytest -v
```
Seluruh algoritma signal smoothing, peak detection, parser VTT/JSON3, sentence snapping, dan filtergraph FFmpeg telah diuji dengan test suite komprehensif.

---

## 📄 License
MIT License.
