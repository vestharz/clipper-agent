# 01 — Sumber dan transkrip

## Inputs
| Sumber | Lokasi | Alasan |
|---|---|---|
| Link dari user | chat | video sumber |
| Project | `projects/<job>/` (dibuat dengan `new-project.ps1`) | folder kerja |

## Proses
1. `.venv\Scripts\python.exe tools\fetch_video.py projects\<job> "<link>"`
   - Hasil: `source/video.mp4` dan `source/meta.json` (judul, uploader, lisensi, durasi, resolusi; field `title`/`uploader`/`license` boleh kosong bila yt-dlp tidak menyediakannya).
   - Tool menolak jalan jika video sudah ada, jadi file lama tidak tertimpa.
   - Video panjang: transcode x264 di `fetch_video.py` bisa melewati batas foreground terminal (±600 dtk) sehingga proses naik menjadi background tracked process — biarkan selesai dengan notify-on-complete; jangan menjalankan ulang fetch (tool menolak bila download sudah ada) dan jangan polling-loop. Sambil menunggu, kerjakan hanya persiapan yang tidak bergantung pada `source/meta.json`, akhiri turn dengan satu baris status, lalu lanjutkan ke transkrip saat notifikasi selesai masuk. Sejak `download_cmd` meminta H.264/AAC, normalisasi biasanya `copy` (instan); transcode hanya terjadi bila sumber tidak menyediakan H.264/AAC ≤1080p.
   - Untuk video panjang, petakan bab lebih dulu dengan `yt-dlp --js-runtimes node --no-playlist --skip-download --print "%(chapters)j" "<link>"` dan catat judul+waktu bab di brief sebagai jangkar jendela pencarian kandidat — bab hanya orientasi; waktu kandidat tetap wajib dari nomor segmen transkrip nyata.
2. Isi `project-brief.md`: link, judul, uploader/channel, lisensi, tanggal ambil, dan kredit.
3. `set HF_HUB_DISABLE_SYMLINKS=1` lalu `.venv\Scripts\python.exe tools\transcribe.py projects\<job>`
   - Tambah `--language ja` (atau kode lain) jika deteksi otomatis salah.
   - Audio panjang (puluhan menit): transkripsi + alignment WhisperX juga bisa melewati batas foreground terminal — biarkan sebagai background tracked process dengan notify-on-complete, jangan menjalankan ulang transcribe yang sedang berjalan atau yang outputnya sudah ada; verifikasi hasil dari `transcript/lang.txt` dan hitungan segmen/kata pada output proses sebelum lanjut.
   - Hasil: `transcript/words.json` (timestamp per kata), `transcript/transcript.md` (segmen bernomor), dan `transcript/lang.txt`. Bila timestamp WhisperX tidak monotonik, tool berhenti tanpa `words.json` baru dan menyimpan hasil align mentah di `transcript/raw_error.json` untuk diperiksa — jangan pakai hasil itu sebagai timing caption.
4. Laporkan bahasa yang terdeteksi. Jika bukan ID/EN, **tanyakan sekarang**: terjemahkan ke ID atau EN?

## Outputs
`source/`, `transcript/`, dan `project-brief.md` yang sudah diisi.

Sisa unduhan yang belum lengkap (tanpa `video.mp4`/`meta.json`) ditolak dengan pesan; `--retry` hanya mengosongkan `source/downloads/` tanpa menyentuh `video.mp4`/`meta.json`. Batas sumber bisa diatur: `--timeout`, `--max-size-mb`, `--max-duration`.
