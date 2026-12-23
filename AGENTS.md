# Workspace entry: clipper + caption (Hermes)

Kamu mengubah satu link video menjadi klip MP4 9:16 bercaption. Hasil akhirnya **file MP4 yang dirender ffmpeg**, ditaruh di `projects/<job>/output/`.

## Mulai setiap job di sini
1. Baca file ini, lalu `skill/clipper-caption/SKILL.md`.
2. Jika user minta "cari video dulu" (topik/min-views/berita terbaru), jalankan **`00-discovery.md`** dulu: cari + verifikasi metadata lewat yt-dlp **tanpa mengunduh**, tunjukkan `discovery/discovery.md`, dan **tunggu user memilih** sebelum turun ke workflow 01. Jangan unduh/transkrip video yang tidak dipilih user — boros disk dan GPU.
3. Ikuti `skill/clipper-caption/references/workflow/INDEX.md` dan baca hanya tahap yang sedang dijalankan.
4. Semua tool dijalankan memakai `.venv\Scripts\python.exe` milik workspace ini. Jangan pakai Python global.

## Alur cepat (default untuk link YouTube; menggantikan urutan workflow 01-02 di skill)
1. User menjalankan `siapkan.bat` (atau kamu: `new-project.ps1`, `fetch_video.py`, lalu `tools\draft_transcript.py projects\<job>`). Kalau `transcript/draft.md` ada, **jangan** transkrip video penuh.
2. Pilih kandidat dari `transcript/draft.md` memakai rubrik dan cek visual yang sama. Waktunya kasar; tulis itu di `candidates.md`. Kalau `draft.md` tidak ada, pakai alur biasa (`transcript.md`).
3. Sesudah user memilih, tulis `selection.md`, lalu jalankan `tools\transcribe_clips.py projects\<job>`. Tool ini mentranskrip hanya klip terpilih dan merapikan `in`/`out` ke batas kalimat. Tunjukkan `in`/`out` baru dan teksnya ke user. Jalankan lagi kalau ada klip baru.
4. Lanjut seperti biasa: `pilih-layout.bat` (kalau `split`), `build_subs.py --show`, persetujuan user, `render_clip.py` (encoder otomatis: NVENC kalau bisa).
- Nama orang atau istilah yang sering salah dengar: tulis di `projects/<job>/hotwords.txt` sebelum transkrip.

## Batas tambahan untuk discovery
- **Jangan mengunduh video otomatis.** Discovery = metadata + thumbnail saja (`yt-dlp --skip-download`). Unduhan video hanya untuk link yang dipilih user di workflow 01.
- **Thumbnail ditampilkan di chat** (`MEDIA:<path>`), bukan cuma file — user butuh gambaran visual tanpa buka link.
- **View count diverifikasi** lewat `yt-dlp --skip-download --print "%(view_count)s..."`, bukan snippet search.
- **Dedup**: jangan rekomendasikan video yang sudah dipakai di proyek lain (cek `projects/*/discovery/discovery.md` dan `source/meta.json`).
- **"Views gede" bukan jaminan klip bagus**: discovery hanya mempersempit pilihan; kelayakan klip tetap dinilai rubrik di `02-five-candidates.md`.

## Batas yang tidak boleh dilanggar
- **Checkpoint wajib:** tunjukkan 5 kandidat di `candidates.md`, lalu tunggu user memilih. Jangan render sebelum `selection.md` diisi atau disetujui user.
- **Bahasa:** caption ID/EN mengikuti audio tanpa terjemahan, kecuali user memintanya. Untuk bahasa lain, tanyakan dulu apakah diterjemahkan ke ID atau EN.
- **Checkpoint cue sebelum render (wajib):** tampilkan daftar cue (teks sumber + terjemahan) lewat `tools\build_subs.py projects\<job> <clip> --show`, tandai kata yang kemungkinan salah dengar, lalu tunggu user setuju. Setelah setuju kunci dengan `tools\approve_cues.py projects\<job> <clip> --i-reviewed`; `render_clip.py` menolak jalan bila `.ass` tidak persis hasil input sekarang atau approval tidak cocok dengan fingerprint (`selection.md`, `words.json`, `meta.json`, video, `.ass`). `--i-reviewed` hanya guard prosedural — tetap wajib persetujuan user for render, upload, publish, dan hapus konten (lihat `references/known-limitations.md`).
- **Judul hook selalu 12–15% dari atas frame** (style `Title`, `MarginV=240` di kanvas 1920). Jangan geser judul per klip tanpa izin user. Pengecualian: `crop: split`, judulnya otomatis di sambungan webcam-game dan tampil sepanjang klip.
- **Layout `split` (webcam di atas, gameplay di bawah, gaya TikTok):** wajib dipakai kalau sumbernya stream/gameplay dengan webcam. **Jangan menebak koordinat dan jangan merangkai perintah ffmpeg sendiri.** Setelah `selection.md` berisi in/out/judul, minta user menjalankan `pilih-layout.bat` (user mengotaki webcam dan game pakai mouse lalu cek preview; tool menulis `crop: split`, `cam`, `game` ke `selection.md`). Untuk dua gameplay bertumpuk, user mengisi waktu mulai game kedua (`game2_in`). Label panel opsional: `label:` dan `label2:`. Sesudah itu alur tetap: `build_subs.py --show` → persetujuan user → `render_clip.py`.
- **Timing caption hanya dari WhisperX.** Saat menerjemahkan, isi `captions/<clip>.translate.txt` dengan satu baris per cue. Jangan mengubah waktu atau jumlah cue.
- **Crop per klip:** `center`/`left`/`right`/`<x piksel pusat>` memotong penuh (talking-head), `fit` memakai letterbox agar seluruh frame sumber terlihat (diagram, infografis, video 16:9 yang labelnya penting), `autoframe` mengikuti wajah/pembicara aktif per segmen (opt-in; lihat batasan di `references/known-limitations.md`). Fase 2 wajah butuh model MediaPipe di `cache/autoframe/` yang dipasang eksplisit lewat `tools\install_faces.py` (render tidak pernah mengunduh model; tanpa model fallback ke Fase 1). Tanyakan ke user kalau ragu; usulkan `fit` untuk video bertulisan di tepi. Di mode letterbox, caption (`Cap`, Alignment atas) dipasang relatif terhadap tepi bawah gambar: MarginV = tepi bawah video + minimal 24px (bukan angka tetap dari dasar layar), sehingga blok caption mulai tepat di bawah gambar untuk cue satu maupun dua baris dan tetap berakhir di atas 78% tinggi layar; komentar & kredit di pita atas di antara judul dan gambar — jangan menimpa gambar. `build_subs.py` menghitung marginnya otomatis dari dimensi sumber; bila blok dua baris tidak muat di atas 78% layar, layout crop penuh dipakai.
- Judul hook dan komentar datang dari user lewat `selection.md`. AI boleh mengusulkan, tapi tidak boleh menimpa teks user.
- Jangan menimpa atau menghapus `source/video.mp4`. Render menulis file baru di `output/`: `<clip>_9x16.mp4`, lalu `<clip>_9x16_v2.mp4`, `_v3`, … bila sudah ada (`--overwrite` hanya atas permintaan user). Jangan menimpa output lama.
- Jangan mengunggah, memposting, atau mengirim video ke layanan apa pun. Jangan memasang dependency atau mengunduh model tambahan tanpa izin.
- Catat link sumber dan kredit di `project-brief.md`. Ingatkan user bahwa izin unggah ulang adalah tanggung jawabnya.

## Peta konteks
- Rubrik kandidat: `references/clip-scoring.md`
- Batasan yang diketahui: `references/known-limitations.md`
- Template project: `projects/_template/`
- Workflow rinci: `skill/clipper-caption/references/workflow/INDEX.md` (mulai dari `00-discovery.md` bila user minta rekomendasi video)

## Version control & update (wajib)
- Repo ini cermin dari GitHub `vestharz/clipper-agent` (branch `main`, rilis ditandai tag `vX.Y.Z`). Jangan mengembangkan fitur atau mengubah file tracked di sini tanpa izin user; perubahan upstream masuk lewat tag.
- Sebelum kerja: `git status -sb` harus bersih (tanpa perubahan lokal). Cek versi dengan `git fetch --tags -q && git describe --tags` dan bandingkan dengan `VERSION`.
- Update ke versi terbaru: `git pull --ff-only` lalu `git fetch --tags -q` (repo ini `pull.ff only`, jadi pull menolak kalau ada perubahan lokal atau HEAD tidak bisa fast-forward). Jangan pakai `git reset --hard` atau `git push --force`; kalau pull gagal, stash perubahan atau tanyakan user dulu.
- Rilis baru = tag baru di `vestharz/clipper-agent`; `VERSION` di root harus sama dengan `git describe --tags` (boleh ada sufiks `-N-g<sha>` untuk commit dokumen di atas tag).
- Skill Hermes di `skill/clipper-caption/` adalah sumber kebenaran; salinan aktif di profil hidup di `%LOCALAPPDATA%\hermes\profiles\clipper\skills\clipper-caption`. Setelah `git pull`, jalankan `$env:HERMES_HOME="$env:LOCALAPPDATA\hermes\profiles\clipper"; .\install-hermes-skill.ps1 -Update` — beda isi repo vs profil berarti drift, dan `diff -rq skill/clipper-caption $env:HERMES_HOME\skills\clipper-caption` harus kosong.
- Jangan pernah commit atau hapus: `.venv/`, `cache/` (model HuggingFace/torch, beberapa GB), `projects/*` (hasil kerja user), dan file yang sudah di-gitignore. Ketiga hal itu ada di disk tapi bukan bagian repo.
- `projects/<job>/` adalah data user: hanya tambah file baru di dalamnya, jangan menimpa `source/video.mp4` atau output yang sudah ada.

## Cache & model (wajib)
- `cache/` di root workspace adalah cache lokal mesin ini, bukan bagian repo (gitignored). Isinya: `cache/huggingface` (model WhisperX: `faster-whisper-large-v3` ±2,9 GB, `wav2vec2` alignment Jepang ±1,2 GB), `cache/torch` (±361 MB), dan `cache/uv` (wheel unduhan uv; baru muncul setelah `sync-venv.ps1` atau uv dipakai).
- `tools/common.py` menyetel `HF_HOME`, `TORCH_HOME`, `UV_CACHE_DIR` ke `cache/<nama>` lewat `os.environ.setdefault` saat diimpor (transcribe mengimpornya sebelum torch); variabel yang sudah ada di shell tidak ditimpa. Jangan mengubah cache ke lokasi global (`C:\Users\<user>\.cache`) dan jangan menambah variabel cache global.
- Jangan hapus, pindah, atau commit `cache/huggingface` dan `cache/torch`: menghapusnya memaksa unduh ulang beberapa GB. Hanya `cache/uv` yang boleh dihapus kapan saja (cuma wheel).
- Mengunduh model baru (bahasa alignment baru, model Whisper lain) butuh izin user dulu; model yang sudah ada di `cache/huggingface` dipakai ulang tanpa unduh. Model face tracking MediaPipe dipasang eksplisit dengan `tools\install_faces.py` (bukan otomatis saat render).
- Saat mengecek ukuran/isi cache cukup `du -sh cache/*`; jangan menyapu isinya saat bersih-bersih repo.
