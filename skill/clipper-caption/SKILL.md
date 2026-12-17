---
name: clipper-caption
description: Use when clipping a video link into captioned 9:16 MP4s.
version: 0.1.0
author: workspace-local
license: MIT
platforms: [windows]
metadata:
  hermes:
    tags: [video, clipping, captions, whisperx, ffmpeg, translation, shorts]
---

# Clipper + caption (MVP)

Alur: discovery opsional → link → transkrip WhisperX per kata → 5 kandidat → user memilih → caption `.ass` → render MP4 9:16.
Workspace: `D:\AI\clipper-caption-Hermes`. Baca `AGENTS.md` workspace sebelum mulai.

## Aturan
- Jika user belum memberi link tapi minta "cari video" (topik/min-views/berita), jalankan `references/workflow/00-discovery.md` DULU: cari + verifikasi metadata dengan `yt-dlp --skip-download` + **unduh thumbnail kandidat dan tampilkan di chat** (`MEDIA:`), lalu TUNGGU user memilih. Tidak boleh mengunduh video yang tidak dipilih.
- Jalankan tool dengan `D:\AI\clipper-caption-Hermes\.venv\Scripts\python.exe tools\<tool>.py <project>`.
- Jika HuggingFace gagal membuat symlink di Windows (WinError 1314), set `HF_HUB_DISABLE_SYMLINKS=1`.
- Kandidat dipilih berdasarkan **nomor segmen** di `transcript/transcript.md`. Waktu harus dari segmen nyata, jangan dikarang.
- Bahasa ID/EN: caption sesuai audio. Bahasa lain: tanyakan target terjemahan (ID atau EN) sebelum `build_subs.py`.
- Terjemahan berisi teks saja. Jumlah baris harus sama dengan jumlah cue, dan `build_subs.py` menolak jika jumlahnya beda.
- Render hanya setelah user memilih klip. Hasil render tidak boleh menimpa sumber.
- Jangan memasang model atau dependency tambahan tanpa izin.
- **Mode letterbox (`crop: fit`): caption (style `Cap`, Alignment atas-tengah) dipasang relatif terhadap tepi bawah gambar — MarginV = tepi bawah video + 24px (16:9 → 1288), bukan angka tetap dari dasar layar (±9% dari bawah). Alignment atas menambatkan tepi atas blok, jadi cue satu maupun dua baris mulai tepat 24px di bawah gambar dan tidak menimpa gambar; blok dua baris berakhir di y≈1478, di atas 78% layar (1497). Komentar dan kredit (style `Note`, alignment atas-tengah) ditaruh di pita gelap atas, di antara judul dan tepi atas gambar.** `build_subs.py`/`common.py:letterbox_margins()` menghitung MarginV dari dimensi sumber (16:9 → `Cap MarginV=1288` Alignment=8, `Note MarginV=448` Alignment=8; judul tetap `Title MarginV=240` di pita atas). Bila blok dua baris tidak muat di atas 78% layar (sumber mendekati 9:16), layout crop penuh dipakai apa adanya.
- Setelah mengisi `selection.md`, selalu verifikasi baris header output `build_subs.py --show` (judul/crop/bahasa yang tercetak) cocok dengan maksud — parser-nya berbasis baris `key: value`, jadi baris penjelasan yang dimulai kata kunci (mis. diawali `Crop:`) di luar blok bisa menimpa nilai asli. Parser sekarang hanya membaca isi pagar kode bila file memakainya; jangan tambahkan baris penjelasan berkunci-satu-baris di dalam blok.
- Bila user mendelegasikan komentar ("isi kalimat sendiri"), tulis satu kalimat utuh yang relevan dengan isi klip, set `show_comment: yes` bila komentar memang mau tampil, dan tunjukkan teksnya di checkpoint cue supaya bisa dikoreksi user — jangan diam-diam menganggapnya teks milik user.
- Bila user menyatakan field tertentu (terutama komentar) akan diisi sendiri dan tidak boleh ditulis agent, biarkan field itu kosong/placeholder di `selection.md`, jangan mengarang atau menyodorkan teks final untuknya di kandidat maupun caption, dan tandai "menunggu teks user" di checkpoint — field itu milik user sampai user mengisinya.
- Teks on-screen yang diberikan user (`title`/`comment`/`credit`) dipakai verbatim: pertahankan ejaan, kapitalisasi, dan tanda baca persis seperti diberikan, termasuk bila informal atau tidak baku; jangan "memperbaiki" diam-diam — perubahan teks milik user hanya lewat revisi eksplisit darinya, dan tampilkan teks final itu apa adanya di checkpoint cue.
- Komentar dan kredit adalah field terpisah di `selection.md` (`comment:` vs `credit:`); `ass_file()` menumpuk keduanya dalam satu event `Note` (`\N`, jendela waktu yang sama dengan judul) supaya tidak saling menimpa — di mode letterbox tumpukan itu tampil di pita atas (Alignment=8, di antara judul dan gambar); pada crop penuh tetap di atas caption. Jangan membawa teks uji frame bukti (mis. label "kredit uji") ke `.ass` final; bila teks final berubah, buat ulang frame buktinya.
- Revisi dari user bukan persetujuan cue. Bila user meminta revisi atau berkata jangan approve dulu: rebuild `.ass`, tampilkan ulang `build_subs.py --show`, lalu berhenti menunggu lagi. Setiap perubahan cue/judul/komentar/kredit/crop meng-invalidasi approval lama lewat fingerprint — sebelum melapor di checkpoint, pastikan tidak ada `captions/<clip>.approved.json` yang cocok dengan versi terbaru, dan jangan menjalankan `approve_cues.py` tanpa kata setuju eksplisit untuk versi itu.
- Bila sesi terputus di tengah jalan (approve/render terlanjur jalan sebagian), jangan ulangi langkahnya secara membabi buta: periksa dulu `captions/<clip>.approved.json` dan cocokkan sha256-nya dengan fingerprint `.ass`+`selection.md` sekarang, cek apakah `output/<clip>_9x16.mp4` sudah ada, dan jalankan self-check tools. Approval lama tetap sah bila `.ass`+selection tidak berubah — perubahan tools yang tidak menyentuh `.ass` klip itu (mis. angka letterbox untuk klip crop-penuh) tidak meng-invalidasi fingerprint. Laporkan ke user mana yang sudah selesai dan mana yang belum.
- Terjemahan sebagai revisi: catat waktu `Dialogue: 0,` versi lama sebelum rebuild, tulis `captions/<clip>.translate.txt` satu baris per cue, set `translate: id|en`, jalankan ulang `build_subs.py --show`, lalu bandingkan semua waktu cue baru — harus persis sama dengan versi lama, hanya teks yang berubah. Bila gramatika target bahasa memaksa frasa berpindah melewati batas dua cue bersebelahan, ungkapkan itu di checkpoint; timing tetap tidak boleh berubah.
- Pecah cue di jeda diam panjang lewat `build_cues()` (langkah pasca-grup: pecah grup bila gap antar kata >2,0 dtk), bukan edit manual `.ass` — pengelompokan bisa menyatukan fragmen pendek melewati diam beberapa detik sehingga caption menggantung tanpa suara. Waktu per kata tidak berubah, tetapi jumlah cue bertambah: `.translate.txt` lama harus dibangun ulang agar jumlah barisnya cocok dengan susunan cue baru. Di checkpoint, tampilkan tabel timing per kata (absolut, relatif, skor) di sekitar jeda itu. Jangan melengkapi fragmen ucapan yang terpotong jeda dengan kata karangan (mis. fragmen satu kata dipertahankan apa adanya); koreksi teks hanya dari dikte user atau penilaian koherensi per cue yang diungkapkan eksplisit.
- Saat memverifikasi frame pada detik yang diminta user, cocokkan detik itu dengan tabel cue lebih dulu: detik yang jatuh di jeda antar-cue memang tidak menampilkan caption dan itu bukan kerusakan. Bila bukti caption dibutuhkan, ambil frame tambahan di dalam rentang sebuah cue dan sebutkan keduanya di laporan.
- Tools workspace berjalan di Python 3.11 (`.venv`): jangan menaruh backslash di dalam ekspresi f-string di `tools/common.py` (SyntaxError) — hitung separator seperti `"\\N"` ke variabel dulu, lalu selalu jalankan self-check `tools/common.py` sesudah patch.
- Jangan mengubah skill `clipper-caption` (versi terinstall di profil maupun versi di folder proyek/workspace) tanpa persetujuan eksplisit user. Bila kedua versi berbeda, tunjukkan diff-nya dulu (mis. `diff -u --strip-trailing-cr <versi folder proyek> <versi profil>`) dan tunggu keputusan user; samakan kedua versi hanya setelah user menerima patch-nya. Setelah patch diterima dan disalin ke kedua lokasi, verifikasi sinkronisasi dengan `diff -rq <folder proyek> <profil>` (harus tanpa perbedaan), bandingkan md5 dan ukuran kedua `SKILL.md`, dan laporkan angka itu — jangan menyatakan tersinkron hanya dari isi yang terlihat sama. Jangan mengasumsikan kedua salinan masih sinkron dari sesi sebelumnya — salinan profil bisa berubah di antara sesi; pada tugas yang menyentuh skill, baca dan diff ulang kedua salinan saat itu juga, bukan dari md5/ukuran sesi lalu.

## Verifikasi layout letterbox tanpa render klip penuh
Untuk membuktikan penempatan caption/kredit sebelum klip disetujui dirender:
1. Buat ASS uji dengan `ass_file(..., crop='fit', source_width=…, source_height=…, title_seconds=3.5)` dan satu cue sintetis dekat t=0 — ffmpeg dengan `-ss` sebelum `-i` me-reset timestamp frame ke 0, jadi cue di t=140 tidak akan muncul di frame uji.
2. Render satu frame ke `projects/<job>/review/<nama>-proof.jpg` memakai filter yang sama dengan `render_clip.py` (scale `force_original_aspect_ratio=decrease:force_divisible_by=2`, pad tengah `0x16191f`, lalu `subtitles=`), lalu inspeksi visual: caption (Alignment atas, MarginV = tepi bawah gambar + 24px) mulai 24px di bawah tepi bawah gambar untuk cue satu dan dua baris — uji keduanya dengan frame terpisah (untuk kasus dua baris pakai cue terpanjang di rentang klip, bukan kalimat contoh pendek — jumlah baris hasil wrap menentukan apakah guard 78% benar-benar aman) — dan bloknya berakhir di atas 78% layar; `Note` (komentar+kredit) di pita atas di antara judul dan gambar, judul di pita atas; semuanya tidak menimpa gambar. Jangan memakai MarginV tetap dari dasar layar untuk caption letterbox: style bottom-aligned berjangkar di tepi bawah teks, jadi caption 2 baris membentang ke atas dan baris atasnya menempel/menimpa tepi bawah gambar.
3. Hapus `.ass` uji sesudahnya, simpan JPG buktinya di `review/` dan lampirkan ke user. Frame bukti bukan render klip — checkpoint persetujuan cue tetap berlaku sebelum `render_clip.py` jalan.

## Workflow
Ikuti `references/workflow/01-source-and-transcript.md` sampai `05-render-and-review.md`.
Rubrik: `../../references/clip-scoring.md` (relatif terhadap folder skill di workspace).
