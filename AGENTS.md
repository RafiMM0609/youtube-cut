# Panduan AI: menjalankan AutoClip Studio

Panduan operasional untuk AI yang bekerja di repo ini. Baca `README.md` untuk
gambaran proyek; cek `uv run autoclip <command> --help` jika flag berubah.

## Setup dan konfigurasi

- Jalankan dari root repo. Lingkungan saat panduan dibuat: Windows PowerShell.
- Butuh Python >=3.11, `uv`, `ffmpeg`, dan `ffprobe` di PATH.
- Jalankan `uv sync`. Untuk pengembangan/test: `uv sync --group dev`.
- Konfigurasi dibaca dari environment dan `.env` melalui `python-dotenv`.
- Simpan `TEBAR_API_KEY` di `.env`; jangan cetak, commit, atau salin ke panduan,
  log, caption, maupun prompt. Pertahankan isi konfigurasi lain saat mengeditnya.
- `.env`, `output/*`, dan `temp/*` diabaikan Git. Jangan mengandalkan file di
  `output` sebagai bagian repo yang akan tersedia di mesin lain.
- Baca `git status --short` sebelum mengedit. Pertahankan perubahan yang sudah ada.

## Alur standar: analisis, render, cek, baru upload

Contoh ini menggunakan PowerShell. Ganti URL dan folder batch untuk tugas baru.

```powershell
uv run autoclip analyze "YOUTUBE_URL" --sub-lang en

# Render lokal dahulu; nonaktifkan auto-publish dari konfigurasi untuk proses ini.
$env:AUTOCLIP_TEBAR_AUTO_PUBLISH = 'false'
uv run autoclip clip "YOUTUBE_URL" --top 5 --aspect 9:16 --mode blur_background --min-dur 20 --max-dur 40 --sub-lang en --preset veryfast --out "./output/BATCH_UNIK"
```

- Gunakan folder unik per batch agar hasil lama tidak tertimpa/tercampur.
- Durasi 20–40 detik adalah titik awal untuk highlight singkat, bukan jaminan
  performa TikTok. Utamakan rangkaian aksi yang lengkap, konteks, dan akhir alami.
- Sistem memberi peringkat menggunakan heatmap, audio, subtitle, komentar,
  dan chapter bila tersedia. `--top 5` meminta lima kandidat; cek jumlah hasil
  sebenarnya. Jangan mengaku menghasilkan lima jika hanya ada tiga.
- `analyze` saat ini memakai jumlah/durasi default config; flag jumlah dan durasi
  di atas berlaku pada `clip`. Untuk analisis khusus gunakan Python API.
- `--no-audio` mematikan analisis excitement audio, bukan suara video hasil.
- `--no-subs` mematikan subtitle; `--no-loudnorm` mematikan normalisasi audio.
- `--json` menjalankan pipeline dan mengembalikan job, lalu keluar sebelum blok
  upload CLI. Jangan gabungkan dengan `--tebar` dan menganggap upload ikut jalan.

## Bahasa, commentary, dan teks atas

- `--sub-lang en` memilih bahasa subtitle. Ini **tidak** menerjemahkan suara,
  membuat voice-over, atau menjamin track audio Inggris terpilih.
- Untuk permintaan commentary Inggris, periksa bahasa/track audio sumber.
  Jika sumber sudah berbahasa Inggris, pertahankan audio tersebut. Jika tidak,
  pekerjaan dubbing/voice-over perlu ditangani terpisah dan dijelaskan ke user.
- Subtitle berasal dari caption YouTube (manual atau otomatis) jika tersedia;
  nama pemain dan istilah dari caption otomatis bisa salah.
- CLI standar tidak otomatis menulis teks hook di bagian atas video.
  Pada batch sebelumnya, AI membaca transkrip dan menulis hook, kemudian script
  menambahkannya sebagai event ASS dan FFmpeg membakarnya ke video.
- Jika AI menulis hook atau memilih momen lewat review, jelaskan asalnya.
  Jangan menyebut langkah tersebut sebagai hasil script tanpa AI.
- Untuk workflow tanpa AI, gunakan scoring bawaan dan caption sumber; hook bisa
  dihilangkan atau diambil secara deterministik dari caption. Jangan mengarang
  fakta, nama, skor, atau kejadian yang tidak didukung sumber.
- Hemat konteks dengan membaca metadata/transkrip relevan dan contact sheet
  secukupnya. Tidak perlu meninjau setiap frame. Jangan klaim sudah mendengarkan
  atau menonton penuh bila pemeriksaan hanya lewat teks dan gambar diam.

## Contoh siap pakai: teks hook di atas video dengan event ASS

ASS (Advanced SubStation Alpha) adalah file teks berisi style dan jadwal tampil
teks. Satu baris `Dialogue` dalam bagian `[Events]` berarti satu event: kapan
teks mulai, kapan hilang, dan bagaimana posisinya. FFmpeg menggunakan libass
untuk membakar teks itu menjadi bagian dari gambar video.

Contoh event untuk video 1080×1920:

```text
Dialogue: 1,0:00:00.00,0:00:05.00,TikTokDefault,,0,0,0,,{\an8\pos(540,390)\fs54\c&HFFFFFF&}A DIVING HEADER MAKES IT THREE!
```

- `1`: layer; lebih tinggi dari subtitle biasa yang memakai layer `0`.
- `0:00:00.00` dan `0:00:05.00`: tampil dari detik 0 sampai 5 pada klip hasil,
  bukan timestamp video sumber. Format waktunya jam:menit:detik.sentidetik.
- `TikTokDefault`: style yang didefinisikan oleh `SubtitleStyler` repo ini.
  Baris event saja belum menjadi file ASS lengkap; perlu header/style juga.
- `\an8`: jangkar tengah atas; `\pos(540,390)`: posisi jangkar pada kanvas
  1080×1920. Koordinat dihitung dari kiri atas.
- `\fs54`: ukuran font 54 dalam koordinat ASS; `\c&HFFFFFF&`: warna putih.
- Teks sesudah `}` adalah isi hook. Style repo menyediakan huruf tebal dan
  outline hitam. Atur font, posisi, atau pecah baris jika hook terlalu panjang.
- Durasi hook bisa 3–5 detik atau sepanjang klip, sesuai kebutuhan. Ini overlay
  visual, bukan komentar TikTok atau suara commentary.

Simpan contoh berikut sebagai `render_hook.py` di root repo. Sesuaikan sumber,
rentang waktu, hook, dan folder tujuan sebelum menjalankannya. Input harus video
sumber lokal yang belum diberi overlay, agar subtitle/hook tidak terbakar ganda.

```python
from pathlib import Path
import subprocess

from autoclip.core.models import AspectRatio, ClipperConfig, RenderMode
from autoclip.processor.ffmpeg_builder import FFmpegBuilder
from autoclip.processor.subtitle_styler import SubtitleStyler

source = Path("output/BATCH_UNIK/source.mp4")
out_dir = Path("output/BATCH_UNIK/hooked")
start, end = 166.2, 193.4  # Detik pada video sumber, ganti untuk tiap klip.
hook = "A DIVING HEADER MAKES IT THREE!"
assert source.is_file(), f"Video sumber belum ada: {source}"
assert 0 <= start < end
out_dir.mkdir(parents=True, exist_ok=True)
ass_path = out_dir / "clip_01.ass"
video_path = out_dir / "clip_01.mp4"
assert not video_path.exists(), "Gunakan nama baru agar hasil lama tidak tertimpa"

# Isi dengan list SubtitleSegment bertimestamp sumber jika ingin subtitle bawah.
# List kosong tetap membuat header dan style ASS yang dibutuhkan hook.
subtitles = []
SubtitleStyler.generate_ass(subtitles, start, end, ass_path)

hook_duration = min(5.0, end - start)  # Ganti dengan end-start untuk tampil penuh.
stop = SubtitleStyler._format_time(hook_duration)
# Perlakukan hook sebagai teks biasa, bukan kode tag ASS.
safe_hook = " ".join(hook.split()).replace("\\", "/")
safe_hook = safe_hook.replace("{", "(").replace("}", ")")
tags = r"{\an8\pos(540,390)\fs54\c&HFFFFFF&}"
event = f"Dialogue: 1,0:00:00.00,{stop},TikTokDefault,,0,0,0,,{tags}{safe_hook}\n"
with ass_path.open("a", encoding="utf-8") as f:
    f.write(event)

config = ClipperConfig(
    target_aspect_ratio=AspectRatio.VERTICAL_9_16,
    render_mode=RenderMode.BLUR_BACKGROUND,
    enable_subtitles=True,  # Wajib agar builder menerapkan ASS, termasuk hook.
    ffmpeg_preset="veryfast",
    output_dir=str(out_dir),
)
cmd = FFmpegBuilder.build_command(
    input_video=source,
    output_video=video_path,
    config=config,
    start_time=start,
    duration=end - start,
    ass_subtitle_path=ass_path,
)
subprocess.run(cmd, check=True)
print(video_path.resolve())
```

Jalankan dari root repo:

```powershell
uv run python render_hook.py
```

Contoh ini hanya merender lokal, tanpa upload dan tanpa panggilan layanan AI.
Isi `hook` sudah ditentukan sebelum render: bisa ditulis user, AI, atau diambil
dari subtitle. ASS/FFmpeg hanya mengatur tampilannya. Pertahankan file ASS untuk
revisi; perubahan teks membutuhkan render ulang dari sumber.

## Upload TikTok sebagai draft

Upload hanya jika diminta user. Untuk permintaan draft, pertahankan mode draft
sepanjang proses; jangan beralih ke publik ketika draft gagal.

```powershell
uv run autoclip tebar accounts
uv run autoclip tebar post "./output/BATCH_UNIK/FILE_KLIP.mp4" --target "ACCOUNT_ID_TIKTOK" --caption "English caption #Football" --draft
```

1. Cocokkan akun aktif, platform `tiktok`, dan username yang diminta user.
   Ambil UUID lengkap melalui `TebarClient().list_accounts()` jika tabel CLI
   memotong ID. Jangan hardcode ID akun dari percakapan lama.
2. Berikan target eksplisit. Target kosong berarti semua akun terhubung.
3. Untuk batch, upload setiap file yang sudah diperiksa dengan `--draft`.
   Gunakan daftar file batch, bukan `--latest` dari folder campuran.
4. Simpan daftar file, media ID, post ID, request tanpa secret, dan respons API
   di folder batch. Cek hasil sebelum retry; jangan kirim ulang klip yang sukses.
5. Periksa target respons: akun tepat dan `options.post_mode == "draft"`.
   Cek hasil akhir melalui `GET /posts/{id}`. `publishing` berarti masih diproses;
   `failed` harus dilaporkan bersama error, bukan dianggap berhasil.
6. Pada kiriman draft TikTok yang berhasil sebelumnya, Tebar mengembalikan
   status `published` dengan `post_mode: draft` dan tanpa permalink. Status umum
   itu saja tidak membedakan draft dengan posting publik; periksa mode target.
7. Draft TikTok dikirim ke Inbox/notifikasi aplikasi TikTok untuk diselesaikan
   pemilik akun. Jangan menjanjikan otomatis muncul di folder draft lokal HP.

Alternatif satu perintah (melewati kesempatan review lokal sebelum upload):

```powershell
uv run autoclip clip "YOUTUBE_URL" --top 5 --aspect 9:16 --mode blur_background --min-dur 20 --max-dur 40 --sub-lang en --out "./output/BATCH_UNIK" --tebar --tebar-target "ACCOUNT_ID_TIKTOK" --tebar-draft
```

`--tebar-draft` sendiri tidak mengaktifkan upload; gunakan bersama `--tebar`.
`tebar upload FILE` hanya menyimpan media di Tebar, belum mengirim draft TikTok.
`tebar post` tanpa `--draft` adalah jalur publikasi, bukan default draft.

## Python API untuk otomasi yang menyimpan bukti

```python
from autoclip.integrations.tebar import TebarClient

client = TebarClient()
matches = [a for a in client.list_accounts()
           if a.get("platform") == "tiktok"
           and a.get("username") == "USERNAME_YANG_DIMINTA"
           and a.get("status") == "active"]
assert len(matches) == 1, "Akun target harus cocok tepat satu"
result = client.publish_clip(
    file_path="output/BATCH_UNIK/FILE_KLIP.mp4",
    caption="English caption",
    target_account_ids=[matches[0]["id"]],
    as_draft=True,
)
# Simpan result secara lokal sebelum melakukan langkah berikutnya.
post = result["post"]
assert all(t["options"].get("post_mode") == "draft" for t in post["targets"])
status = client._request("GET", f"/posts/{post['id']}")
```

- `_request` adalah helper internal yang ada saat ini; periksa implementasinya
  sebelum dipakai jika client berubah.
- `target_options` kustom mengalahkan `as_draft` untuk akun terkait: jika dipakai,
  sertakan `post_mode: draft` secara eksplisit pada options akun TikTok.
- `publish_clip` mengunggah media setiap kali dipanggil. Untuk retry yang aman,
  simpan media ID, lalu gunakan `create_post(..., as_draft=True,
  idempotency_key=KUNCI_STABIL)` dengan body yang sama. Jangan mengulang seluruh
  upload hanya karena respons post terputus; cek status/idempotency dahulu.
- CLI batch dapat menangkap error upload per file lalu lanjut; exit code sukses
  saja tidak membuktikan seluruh batch terkirim.

## Pemeriksaan hasil dan troubleshooting

```powershell
ffprobe -v error -show_streams -show_format -of json "FILE_KLIP.mp4"
ffmpeg -hide_banner -v error -i "FILE_KLIP.mp4" -map 0:v -map 0:a -f null -
```

- Periksa video 1080×1920 untuk 9:16, audio tersedia, durasi sesuai, file tidak
  kosong, dan decode tanpa error. Lihat frame representatif tiap klip untuk
  mengecek blur, foreground, subtitle, serta teks yang terpotong.
- Untuk klip custom dari satu sumber pendek, download sumber sekali lalu gunakan
  `FFmpegBuilder.build_command` dengan start/duration pilihan; ini menghindari
  download sumber berulang. Simpan manifest rentang waktu dan caption.
- Jika caption tidak tersedia, laporkan tanpa subtitle; jangan mengaku ada.
- Jika yt-dlp gagal, baca error. Periksa versi, runtime JavaScript yang didukung,
  dan format tersedia. Jangan melewati autentikasi atau mengasumsikan cookies ada.
- Verifikasi skema Tebar sebelum mengubah payload:
  https://api.tebar.app/v1/openapi.json
  Panduan draft TikTok: https://docs.tebar.app/tiktok/
- Untuk perubahan kode, jalankan tes yang relevan dengan `uv run pytest PATH_TEST`.
  Perubahan dokumentasi cukup dicek terhadap CLI/source dan `git diff --check`.
- Saat menyerahkan hasil, sebutkan jumlah klip aktual, durasi, format, asal
  commentary/hook, akun target, mode draft, status akhir/pending, dan lokasi file.
  Jangan menyatakan sukses final jika yang ada baru request diterima.

## Workflow Next-Gen Tanpa API Key (AI Agent sebagai Sutradara & Jurnalis)

Selain alur clipping v1.0 (`analyze`/`clip`), repo ini mendukung arsitektur **Zero-API-Key Agent-Native** untuk pipeline storytelling vertikal 9:16 (`autoclip story`) dengan 4 beat (`hook`, `context`, `analysis`, `engagement`). AI Agent (Antigravity / T3 Code / Cursor / Claude Code) bertindak langsung sebagai Jurnalis & Sutradara—tanpa memerlukan `GEMINI_API_KEY` maupun `OPENAI_API_KEY`, dan memakai `edge-tts` gratis (`id-ID-ArdiNeural` / `id-ID-GadisNeural`) + SFX prosedural FFmpeg + template Pillow 1080×1920.

### 1. Urutan 4 Langkah Zero-Key untuk AI Agent

```powershell
# Step A (Opsional jika ada URL YouTube): ekstrak sinyal lokal ke FactPack (0 token LLM eksternal)
uv run autoclip story prepare --url "YOUTUBE_URL" --format context --out "./output/BATCH/fact_pack.json"

# Step B: buat skeleton StoryTimeline 4 beat (0 token), lalu AI Agent mengedit story_script.json
uv run autoclip story skeleton --format breakdown --club "Persija Jakarta" --out "./output/BATCH/story_script.json"
# -> Edit story_script.json: isi narasi tajam Bahasa Indonesia (~75-95 kata total untuk ~30-38 detik),
#    fakta terverifikasi (JANGAN mengarang skor/statistik!), serta visual spec kustom.

# Step C: validasi & normalisasi otomatis (--fix mengisi story_id, beat_id, sfx, zoom, durasi VO, total_duration)
uv run autoclip story validate "./output/BATCH/story_script.json" --fix

# Step D: render lokal dengan Edge-TTS gratis (nonaktifkan auto-publish sebelum review)
$env:AUTOCLIP_TEBAR_AUTO_PUBLISH = 'false'
uv run autoclip story render "./output/BATCH/story_script.json" --tts edge --out "./output/BATCH"
```

Setelah render, verifikasi hasil sebelum upload ke Tebar `--draft`:
- Jalankan `ffprobe` dan `ffmpeg -hide_banner -v error -i "VIDEO.mp4" -map 0:v -map 0:a -f null -`.
- Buat contact sheet representatif via `TacticalBoardRenderer.generate_contact_sheet(video_path, output_path)` untuk mengecek visual papan taktik, kartu editorial, dan subtitle.
- (Mode headless tanpa AI Agent tetap tersedia lewat `autoclip story generate` / `autoclip story run` yang otomatis fallback ke `rule_based` jika tidak ada API key.)

### 2. Peta Koordinat Papan Taktik 2D (`0–100`) & Safe-Zone

Gunakan panduan ini saat menulis `tactical` (`TacticalSceneSpec`) di `story_script.json` tanpa perlu membaca source code:

- **Sumbu `x` (horizontal, kiri ke kanan):** `0` sayap kiri → `50` tengah → `100` sayap kanan.
  - Half-space kiri: `22–38` | Half-space kanan: `62–78`.
- **Sumbu `y` (vertikal, atas ke bawah):** `0` gawang atas (lawan/serangan) → `18` kotak penalti atas → `50` garis tengah → `82` kotak penalti bawah → `100` gawang bawah (sendiri/bertahan).
- **Batas teks aman (9:16 1080×1920):**
  - `PlayerMarker.label`: maks **3–4 karakter** (`"CB"`, `"LB"`, `"6"`, `"9"`) agar tidak meluber dari lingkaran jersey.
  - `on_screen_text`: maks **~50 karakter** (warning di >60 karakter).
  - `editorial_card.headline`: maks **~85 karakter** (warning di >95 karakter); `tactical.headline`: maks **~60 karakter** (warning di >65 karakter).
- **Pilihan suara gratis Edge-TTS Bahasa Indonesia:**
  - `id-ID-ArdiNeural` (pria tegas, default)
  - `id-ID-GadisNeural` (wanita jurnalis)

### 3. Aturan Fact-Grounding & Upload Draft

- **Jangan mengarang fakta**: dilarang mengarang skor pertandingan, menit gol, nama pemain, kartu merah, atau statistik klub/pemain yang tidak ada di sumber.
- Jika user menyediakan catatan riset atau data statistik terverifikasi, teruskan melalui `--notes-file` atau `--stats-file` saat menjalankan `autoclip story prepare` / `generate` / `run`.
- Untuk format `context` (`context_behind_clip`), pastikan klip sumber berlisensi/diizinkan dan `source_url` valid (atau berikan `--source-video` lokal saat `validate` / `render`); jika keduanya kosong, `validate` otomatis menurunkan `video_clip` menjadi `editorial_card`.
- Untuk upload ke TikTok draft, gunakan aturan Tebar di atas (`--tebar --tebar-target "ACCOUNT_ID_TIKTOK" --tebar-draft` atau `autoclip tebar post ... --draft`). Jangan beralih ke mode publik jika draft gagal.

## Peta kode

- `autoclip/cli.py`: argumen CLI (`analyze`, `clip`, `story` [`prepare`, `skeleton`, `validate`, `generate`, `render`, `run`], `send`, `tebar`), orchestration, upload sesudah render.
- `autoclip/core/config.py`, `models.py`: konfigurasi dan model job/klip/story (`AUTOCLIP_LLM_*`, `AUTOCLIP_TTS_*`).
- `autoclip/extractors/`: yt-dlp, caption, heatmap, komentar, audio.
- `autoclip/engine/`: scoring, pemilihan kandidat, deduplikasi.
- `autoclip/pipeline/orchestrator.py`: analisis dan batch render klip v1.0.
- `autoclip/pipeline/story_orchestrator.py`: orchestrator pipeline AI Football Storytelling (`story generate`, `story render`, `story run`).
- `autoclip/story/`: schema `StoryTimeline`, `FactPack`, `SceneBeat`, `StoryFormat`, dan `TokenUsageReport`.
- `autoclip/director/`: `AgentStoryHelper` (`agent_workflow.py`), `FactPack` pre-filter (`context_packager.py`), LLM client (`llm_client.py`), dan `StoryDirector` (`script_director.py`).
- `autoclip/templates/`: renderer kanvas 1080×1920 (`tactical_board.py`, `stat_comparison.py`, `context_card.py`, `palette.py`).
- `autoclip/tts/`: `VoiceOverSynthesizer` (`synthesizer.py`) dan procedural SFX (`sfx_generator.py`).
- `autoclip/composer/`: komposer multi-scene FFmpeg & subtitle cerita (`story_subtitles.py`).
- `autoclip/processor/`: download segmen, filter FFmpeg, ASS subtitle.
- `autoclip/integrations/tebar.py`: akun, upload media, post dan draft.
- `tests/`: pengujian algoritma, director, template, TTS/SFX, dan integrasi menggunakan mocks.
