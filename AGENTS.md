# Panduan AI: menjalankan AutoClip Studio

Panduan operasional untuk AI yang bekerja di repo ini. Baca `README.md` untuk
gambaran proyek; cek `uv run autoclip <command> --help` jika flag berubah.

## Pilih jalur dan pakai ulang aset

- Untuk highlight dari satu URL, langsung pakai `autoclip clip`. Jalankan
  `analyze` hanya jika user minta daftar kandidat atau perlu memilih momen manual.
  `clip` sudah melakukan analisis sendiri.
- Untuk video dengan narasi, pakai `autoclip story` dan pilih satu preset dari tabel.
  Kalau sudah ada `story_script.json`, revisi beat yang diminta, lalu
  `validate --fix` dan `render`. Pakai ulang video sumber lokal bila tersedia.
- Opening standar dan closing memakai poster dengan animasi teks berdasarkan durasi TTS.
  Opening punya bola orbit dan closing punya stiker tanda tanya. Banner cuplikan,
  papan taktik, grafik, subtitle, dan latar `clip` memakai palet bersama.
  Semua aset ini dibuat renderer. Langsung pakai template yang ada tanpa
  memanggil generator aset atau mendesain ulang layout setiap batch.
- Jika beat `context` dan `analysis` sama-sama `editorial_card` dan berurutan,
  renderer menahan kartu konteks di atas dan memasukkan kartu analisis di bawahnya.
- Untuk story baru, gunakan `skeleton` lalu edit JSON. Jalankan `prepare` hanya
  jika perlu metadata dan kandidat dari YouTube. Baca FactPack ringkas dan cek
  frame sekitar kandidat untuk memastikan klip menunjukkan peristiwa utuh.
  Hindari mengirim seluruh transkrip atau semua frame jika beberapa potongan
  sudah cukup. Untuk jalur headless tanpa panggilan LLM, pilih
  `--llm-provider rule_based` dan cek narasi serta timestamp sebelum render.
  Edge-TTS menangani suara dan tidak memanggil LLM.
- Simpan JSON script, manifest render, dan timestamp sumber dalam folder batch.
  Pakai [panduan overlay ASS](docs/manual-hook-ass.md) hanya jika user meminta
  hook teks manual untuk jalur highlight.

| Preset | Pakai saat |
| --- | --- |
| `pause_hook` | Buka dengan aksi, pause untuk pertanyaan, lalu lanjutkan footage dengan kartu konteks dan analisis bertumpuk |
| `focus_track` | Highlight vertikal dengan zoom tracking, penanda pemain opsional, dan audio asli pertandingan |
| `tunnel_vision` | Layar digelapkan kecuali senter/reticle yang mengunci penendang, freeze + Broadcast Kinetic Strip (Style A) + countdown, lalu full reveal dengan audio asli |
| `podcast_explainer` | Klip podcast 9:16 audio asli dengan transisi harmonis Full-Screen Speaker ↔ Full-Screen Animasi HTML5/SVG (`swiss_minimal` default, tersedia juga `editorial_paper`, `dark_neon`, `midnight_emerald`; dukung `custom_svg` per topik, pacing ideal 4–7s/scene + jeda Full Speaker 3–4s + masuk `+0,3–0,5s` setelah kalimat mulai) |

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

## Upload TikTok sebagai draft

Upload hanya jika diminta user. Untuk permintaan draft, pertahankan mode draft
sepanjang proses; jangan beralih ke publik ketika draft gagal.

```powershell
uv run autoclip tebar accounts
uv run autoclip tebar post "./output/BATCH_UNIK/FILE_KLIP.mp4" --target "ACCOUNT_ID_TIKTOK" --caption "English caption #Football" --draft
# Atau untuk batch story yang sudah dirender (otomatis cocokkan akun, paksa draft, poll status akhir, simpan bukti JSON):
uv run autoclip tebar draft-batch "./output/BATCH_UNIK" --account "USERNAME_TIKTOK"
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

Selain alur clipping v1.0 (`analyze`/`clip`), repo ini mendukung arsitektur **Zero-API-Key Agent-Native** untuk pipeline storytelling vertikal 9:16 (`autoclip story`) dengan 4 beat (`hook`, `context`, `analysis`, `engagement`). AI Agent (Antigravity / T3 Code / Cursor / Claude Code) bertindak langsung sebagai Jurnalis & Sutradara—tanpa memerlukan `GEMINI_API_KEY` maupun `OPENAI_API_KEY`, dan memakai `edge-tts` gratis (`id-ID-ArdiNeural`) + SFX prosedural FFmpeg + template Pillow 1080×1920.

### 1. Urutan 4 Langkah Zero-Key untuk AI Agent

```powershell
# Step A (Opsional jika ada URL YouTube): ekstrak sinyal lokal ke FactPack (0 token LLM eksternal)
uv run autoclip story prepare --url "YOUTUBE_URL" --format pause_hook --out "./output/BATCH/fact_pack.json"

# Step A2 (Helper inspeksi frame, transkrip lokal Whisper, & preview SVG cepat sebelum render penuh)
uv run autoclip story inspect "./output/BATCH/source.mp4" --overview --out "./output/BATCH/overview.jpg"
uv run autoclip story inspect "./output/BATCH/source.mp4" --start 451.8 --end 455.5 --step 0.5 --grid 10 --out "./output/BATCH/grid.jpg"
# Opsional: transkrip lokal via faster-whisper (fallback saat YouTube tanpa subtitle atau butuh word-level timing untuk podcast_explainer)
uv run autoclip story transcribe "./output/BATCH/source.mp4" --start 926.5 --end 974.5 --model small --lang id --out "./output/BATCH/transcript.json"
uv run autoclip story preview-svg "./output/BATCH/story_script.json" --out "./output/BATCH/preview_svg.jpg"

# Step B untuk pause_hook: buat skeleton 4 beat, lalu edit story_script.json
uv run autoclip story skeleton --format pause_hook --club "Persija Jakarta" --out "./output/BATCH/story_script.json"
# -> Edit story_script.json: isi narasi tajam Bahasa Indonesia (~75-95 kata total untuk ~30-38 detik),
#    fakta terverifikasi (JANGAN mengarang skor/statistik!), serta visual spec kustom.

# Step C: validasi & normalisasi otomatis (--fix mengisi story_id, beat_id, sfx, zoom, durasi VO, total_duration)
uv run autoclip story validate "./output/BATCH/story_script.json" --source-video "./source.mp4" --fix

# Step D: render lokal dengan Edge-TTS gratis (nonaktifkan auto-publish sebelum review)
$env:AUTOCLIP_TEBAR_AUTO_PUBLISH = 'false'
uv run autoclip story render "./output/BATCH/story_script.json" --source-video "./source.mp4" --tts edge --voice id-ID-ArdiNeural --out "./output/BATCH"
```

Setelah render, verifikasi hasil sebelum upload ke Tebar `--draft`:
- Jalankan `ffprobe` dan `ffmpeg -hide_banner -v error -i "VIDEO.mp4" -map 0:v -map 0:a -f null -`.
- Buat contact sheet representatif via `TacticalBoardRenderer.generate_contact_sheet(video_path, output_path)` untuk mengecek visual papan taktik, kartu editorial, dan subtitle.
- (Mode headless tanpa AI Agent tetap tersedia lewat `autoclip story generate` / `autoclip story run` yang otomatis fallback ke `rule_based` jika tidak ada API key.)

Untuk `focus_track`, pakai `story skeleton --format focus_track` lalu isi rentang
`video_clip` dari aksi yang utuh. Satu klip sudah cukup. Kosongkan narasi dan
`pause_at` agar footage bergerak terus dengan suara pertandingan. Untuk kandidat
otomatis dari YouTube, pakai `story generate --format focus_track --url "YOUTUBE_URL"`,
cek rentangnya, lalu render.
Renderer memperkirakan lokasi pemain dan bola dari footage, lalu melebar saat
aksi menyebar atau deteksi meragukan. Untuk menetapkan lintasan kamera setelah
memeriksa frame sumber, isi
`video_clip.framing` dengan titik
`{"time": 0, "x": 0.5, "y": 0.5, "zoom": 1.2}`. Waktu relatif terhadap awal
klip dan harus berurutan mulai dari nol. Koordinat dinormalisasi 0–1 (kiri atas
ke kanan bawah), dan zoom 1–3,15. Gunakan zoom lebih lebar saat pemain dan bola
berjauhan.
Untuk lingkaran dan nama sebelum aksi, isi `video_clip.player_focus` dengan
nama pemain terverifikasi, waktu dan koordinat dari frame sumber. Lihat contoh
di [README.md](README.md). Cek hasil render agar penanda mengikuti pemain tepat
sebelum aksi dan bola tetap terlihat setelah penanda hilang.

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

### 3. Aturan Fact-Grounding & Upload Draft

- **Jangan mengarang fakta**: dilarang mengarang skor pertandingan, menit gol, nama pemain, kartu merah, atau statistik klub/pemain yang tidak ada di sumber.
- Jika user menyediakan catatan riset atau data statistik terverifikasi, teruskan melalui `--notes-file` atau `--stats-file` saat menjalankan `autoclip story prepare` / `generate` / `run`.
- Semua preset story wajib punya minimal satu beat `video_clip` dari cuplikan asli yang relevan dan diizinkan. Isi `source_url` atau berikan `--source-video` lokal saat `validate` dan `render`. Cek `video_clip.start_time` dan `end_time` terhadap detik video sumber agar momennya utuh. Validasi atau render gagal jika syarat cuplikan tidak terpenuhi.
- Untuk `pause_hook`, pilih satu rentang aksi utuh pada beat `hook`. Isi `video_clip.pause_at` dalam detik relatif terhadap awal cuplikan, sebelum hasil aksi terlihat. Tulis satu pertanyaan pendek di `narration` dan teks layarnya di `video_clip.top_banner_text`. Durasi pause mengikuti suara narasi, lalu aksi dan suara asli lanjut dari titik potong.
- Saat `pause_hook` diikuti konteks dan analisis editorial, kartu tampil di atas footage yang terus berjalan mulai dari `video_clip.end_time`. Sisakan footage setelah titik itu sepanjang durasi kedua narasi.
- Untuk upload ke TikTok draft, gunakan aturan Tebar di atas (`--tebar --tebar-target "ACCOUNT_ID_TIKTOK" --tebar-draft` atau `autoclip tebar post ... --draft`). Jangan beralih ke mode publik jika draft gagal.

## Peta kode

- `autoclip/cli.py`: argumen CLI (`analyze`, `clip`, `story` [`prepare`, `skeleton`, `validate`, `generate`, `render`, `run`], `send`, `tebar`), orchestration, upload sesudah render.
- `autoclip/core/config.py`, `models.py`: konfigurasi dan model job/klip/story (`AUTOCLIP_LLM_*`, `AUTOCLIP_TTS_*`).
- `autoclip/extractors/`: yt-dlp, caption, heatmap, komentar, audio, dan transkrip lokal `faster-whisper` (`whisper_transcriber.py`).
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
