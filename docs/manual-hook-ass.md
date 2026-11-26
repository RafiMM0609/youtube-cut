# Contoh siap pakai: teks hook di atas video dengan event ASS

ASS (Advanced SubStation Alpha) adalah file teks berisi style dan jadwal tampil
teks. Satu baris `Dialogue` dalam bagian `[Events]` berarti satu event: kapan
teks mulai, kapan hilang, dan bagaimana posisinya. FFmpeg menggunakan libass
untuk membakar teks itu menjadi bagian dari gambar video.

Contoh event untuk video 1080×1920:

```text
Dialogue: 1,0:00:00.00,0:00:05.00,TikTokDefault,,0,0,0,,{\an8\pos(540,390)\fs54\c&H58DFFF&}A DIVING HEADER MAKES IT THREE!
```

- `1`: layer; lebih tinggi dari subtitle biasa yang memakai layer `0`.
- `0:00:00.00` dan `0:00:05.00`: tampil dari detik 0 sampai 5 pada klip hasil,
  bukan timestamp video sumber. Format waktunya jam:menit:detik.sentidetik.
- `TikTokDefault`: style yang didefinisikan oleh `SubtitleStyler` repo ini.
  Baris event saja belum menjadi file ASS lengkap; perlu header/style juga.
- `\an8`: jangkar tengah atas; `\pos(540,390)`: posisi jangkar pada kanvas
  1080×1920. Koordinat dihitung dari kiri atas.
- `\fs54`: ukuran font 54 dalam koordinat ASS; `\c&H58DFFF&`: kuning dari palet AutoClip.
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
tags = r"{\an8\pos(540,390)\fs54\c&H58DFFF&}"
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
