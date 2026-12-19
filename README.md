# Clipper + Caption workspace untuk Hermes

Workspace bergaya ICM: (opsional discovery) link video → transkrip WhisperX per kata → 5 kandidat → kamu memilih → MP4 9:16 dengan caption, judul hook, dan komentar yang di-burn ke video.

```
(opsional) discovery.md ─► rekomendasi video topik/min-views (metadata + thumbnail di chat, tanpa unduh video)
─► user pilih link ─►
link ─► tools/fetch_video.py ─► source/video.mp4 + meta.json
      ─► tools/transcribe.py  ─► transcript/words.json + transcript.md
      ─► (AI) candidates.md   ─► 5 kandidat + skor
      ─► (KAMU) selection.md  ─► in/out, judul, komentar, crop, bahasa
      ─► tools/build_subs.py  ─► captions/<clip>.ass (timing dari WhisperX)
      ─► tools/render_clip.py ─► output/<clip>_9x16.mp4
```

## Isi
- `AGENTS.md`: titik masuk dan batasan untuk agent.
- `skill/clipper-caption/`: skill Hermes beserta workflow 00–05.
- `references/`: rubrik kandidat dan batasan yang diketahui.
- `tools/`: script Python. `common.py` punya self-check (`python tools\common.py`).
- `projects/_template/`: template per job (discovery, brief, candidates, selection, review-log).
- `requirements.txt`: versi paket Python dikunci dari environment yang lolos benchmark.

## Setup (sekali)
Butuh `ffmpeg`/`ffprobe` dengan filter libass, `yt-dlp`, `node` untuk runtime YouTube, `uv`, dan Python 3.11.

```powershell
cd D:\AI\clipper-caption-Hermes
uv venv --python 3.11 .venv
.\sync-venv.ps1
Set-ExecutionPolicy -Scope Process Bypass
.\doctor.ps1
```

Model (`large-v3` ±2,9 GB, alignment per bahasa ±1,2 GB) dan cache torch disimpan di `D:\AI\clipper-caption-Hermes\cache`, bukan di `C:\Users\<user>\.cache`. `tools/common.py` mengisi `HF_HOME`, `TORCH_HOME`, dan `UV_CACHE_DIR` dengan nilai default itu saat diimpor (sebelum torch diimpor, variabel yang sudah ada di shell tidak ditimpa), jadi tidak ada variabel global yang berubah dan tool/probe baru ikut aman. Untuk `uv pip sync` manual, set dulu:

```powershell
$env:UV_CACHE_DIR = 'D:\AI\clipper-caption-Hermes\cache\uv'
```

Cache uv hanya berisi wheel unduhan dan boleh dihapus kapan saja; proyek lain memakai cache-nya sendiri di `%LOCALAPPDATA%\uv\cache`. Di Windows tanpa Developer Mode, set `HF_HUB_DISABLE_SYMLINKS=1` dulu.

## Memasang skill ke Hermes tanpa menimpa profil

Installer menyalin hanya folder skill ke profil Hermes yang aktif. Tanpa argumen, script berhenti dengan exit code 2 jika `skills\clipper-caption` sudah ada. Dengan `-Update`, salinan lama di-backup ke `<HERMES_HOME>\backups\clipper-caption-<waktu>` lalu folder skill diganti dari repo; config, credential, memory, dan skill lain tidak disentuh.

**Opsi A (disarankan): profil terpisah.** Jika belum ada, buat profil `clipper` sekali, lalu pasang skill dengan menunjuk direktori profil itu:

```powershell
hermes profile create clipper --description "Clip video link jadi MP4 9:16 bercaption"
$env:HERMES_HOME = Join-Path $env:LOCALAPPDATA 'hermes\profiles\clipper'
.\install-hermes-skill.ps1
Remove-Item Env:HERMES_HOME
```

`hermes profile create` menolak nama yang sudah dipakai; kalau profil `clipper` sudah ada, jangan jalankan create lagi—cukup set `HERMES_HOME` dan jalankan installer. Profil `default` dan `valorant` tidak dimodifikasi.

**Opsi B:** jalankan `.\install-hermes-skill.ps1` tanpa mengubah `HERMES_HOME` untuk memasang ke profil yang sedang aktif.

**Update skill setelah `git pull`:** jalankan `.\install-hermes-skill.ps1 -Update` dengan `HERMES_HOME` profil `clipper`. Skill repo dan skill profil dijaga identik; cukup ulangi perintah itu setiap `VERSION` berubah.

**Pemakaian:** mulai sesi Hermes baru dengan working directory `D:\AI\clipper-caption-Hermes` agar `AGENTS.md` terbaca, lalu kirim link. Skill dan workspace berjalan bersama: instalasi skill sendiri tidak menyalin project atau mengubah file profil lain.

## Alur manual
```powershell
$py = '.venv\Scripts\python.exe'
.\new-project.ps1 -Name contoh-job
# (opsional) discovery: cari video metadata-only, user pilih, beri link ke fetch
& $py tools\fetch_video.py projects\contoh-job "https://..."   # --retry/--timeout/--max-size-mb/--max-duration
$env:HF_HUB_DISABLE_SYMLINKS = '1'
& $py tools\transcribe.py projects\contoh-job
# Agent mengisi candidates.md; user memilih/mengisi selection.md
& $py tools\build_subs.py projects\contoh-job clip01 --show   # wajib: cue sumber + terjemahan + tanda ASR
# tunggu user setuju, baru:
& $py tools\approve_cues.py projects\contoh-job clip01 --i-reviewed
& $py tools\render_clip.py projects\contoh-job clip01 --encoder nvenc
# opsional, sekali saja: pasang model face tracking MediaPipe (eksplisit; render tidak mengunduh model)
& $py tools\install_faces.py
```

Video H.264/yuv420p + AAC tanpa rotasi cukup disalin ke kontainer MP4 (`copy`); format lain dinormalisasi dengan `transcode`. `fetch_video.py` meminta format H.264/AAC lebih dulu (`-S res:1080,vcodec:h264,acodec:aac`): unduhan MP4 sedikit lebih besar daripada VP9/AV1 webm, tetapi normalisasi jadi remux instan alih-alih transcode ±13 menit untuk video 42 menit. Render hanya masuk `output/` setelah FFmpeg bisa mendekode hasilnya penuh dan ffprobe mengonfirmasi resolusi, audio, dan durasi. Output tidak pernah menimpa file lama: setelah `<clip>_9x16.mp4` dipakai, render berikutnya menjadi `<clip>_9x16_v2.mp4` (`_v3`, …); `--overwrite` mengganti file lama secara eksplisit. Jika tidak ada font fallback untuk karakter caption, perbaiki font lalu render ulang.

## Tes (tanpa model atau GPU)
```powershell
uv run --no-project --python 3.11 --with-requirements requirements-test.txt ruff check .
uv run --no-project --python 3.11 --with-requirements requirements-test.txt python tools/common.py
uv run --no-project --python 3.11 --with-requirements requirements-test.txt python -m pytest -q -rs
```

Tes media memakai FFmpeg/ffprobe dengan libx264 dan libass serta fixture sintetis. GitHub Actions menjalankannya di Windows, tanpa mengunduh video atau model.

## Bahasa
- ID/EN: caption sesuai audio; terjemahan hanya jika diminta.
- Bahasa lain: agent bertanya dulu, terjemahkan ke ID atau EN.
- Terjemahan mengganti teks per cue saja. Timing berasal dari WhisperX; `build_subs.py` menolak jika jumlah baris terjemahan tak sesuai jumlah cue.

## Benchmark WhisperX
GTX 1660 6 GB, WhisperX 3.8.6, Python 3.11.9, large-v3 int8, audio EN 60 detik: berhasil; load 13,1 s, transkripsi 12,3 s, alignment 2,1 s (40,3 s untuk run awal termasuk unduh model alignment 360 MB), total warm 27,5 s; puncak 3.526 MiB terpakai dari 6.144 MiB (desktop baseline 684 MiB). Video panjang dan transkripsi audio ID belum diuji. Demo JA → ID (`projects/demo-ja-wiki`) diuji terpisah: sumber 56,83 s, 406 token karakter bertimestamp, cuplikan 11,67 s dengan lima cue terjemahan. Sekarang `build_subs.py` memecah JA otomatis dengan BudouX; diuji tanpa potongan manual di `projects/demo-ja-videowiki` (Videowiki COVID-19, 233 s, 1.122 token).

## Hak cipta dan referensi
Link, judul, lisensi, dan kredit dicatat di `project-brief.md`. Mengunggah ulang video orang lain tetap bisa kena klaim; user bertanggung jawab menentukan izin. Kode WhisperX berlisensi BSD-2; workflow mengambil ide umum dari Luna (AGPL—kode tidak disalin), ClipsAI, llm-subtrans, dan artikel clipfinder.org tentang skor viral. Struktur folder mengikuti Interpretable Context Methodology.
