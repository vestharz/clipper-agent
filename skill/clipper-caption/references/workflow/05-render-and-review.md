# 05 — Render dan review

## Proses
0. Pastikan cue sudah disetujui (`captions\clip01.approved.json` cocok). Tanpa itu `render_clip.py` berhenti dengan pesan; ulangi checkpoint di tahap 04, jangan mengakalinya.
1. Jalankan `.venv\Scripts\python.exe tools\render_clip.py projects\<job> clip01`.
   Tambah `--encoder nvenc` untuk render lebih cepat di GPU NVIDIA. Default x264.
2. Verifikasi:
   - `ffprobe -v error -show_streams -of json output\clip01_9x16.mp4`: 1080x1920, video H.264, ada audio AAC, durasi = out − in (±0.1 detik).
   - Ambil frame di awal, tengah, dan akhir:
     `ffmpeg -ss <t> -i output\clip01_9x16.mp4 -frames:v 1 review\clip01_<t>.jpg`
     Cek judul (harus mulai 12–15% dari atas), caption, dan bentuk frame: `crop=…` di log berarti potong penuh, `letterbox` berarti ada pita gelap atas-bawah dengan frame utuh.
   - Cek sync di dua titik: bandingkan waktu cue di `.ass` dengan `words.json` dikurangi `in`.
3. Tulis ke `review-log.md`: klip, path, hasil cek, dan catatan.
4. Kirim file ke user dengan `MEDIA:<path absolut>`. Jelaskan bahwa yang dicek adalah frame dan metadata, bukan playback penuh.

## Revisi
Ubah `selection.md` (crop, judul, in/out), lalu jalankan ulang `build_subs.py` dan `render_clip.py`. Render ulang TIDAK menimpa file lama: output berikutnya bernama `output/<clip>_9x16_v2.mp4`, `_v3`, …; `--overwrite` hanya dipakai bila user meminta mengganti file lama.
