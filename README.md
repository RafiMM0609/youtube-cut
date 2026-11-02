# 🎬 AutoClip Studio (Enterprise Edition) - Powered by `uv` ⚡

> **Automated Multi-Signal YouTube Highlight Detection & 9:16 Vertical Video Clipper**

AutoClip Studio is an enterprise-grade engine designed to automate the process of converting long-form YouTube videos into high-engagement **Shorts, TikToks, and Instagram Reels**. 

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
* `--out <path>`: Direktori tujuan file MP4 (default: `./output`).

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
print("File tersimpan:", job_render.rendered_clips[0].file_path)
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
