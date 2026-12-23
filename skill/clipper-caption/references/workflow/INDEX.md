# Workflow index

0. `00-discovery.md`: cari rekomendasi video metadata-only (tanpa unduh), user pilih.
1. `01-source-and-transcript.md`: unduh dari link, lalu WhisperX menghasilkan `words.json` dan `transcript.md`.
2. `02-five-candidates.md`: susun 5 kandidat di `candidates.md`.
3. `03-user-selection.md`: **CHECKPOINT**. User memilih klip dan mengisi judul, komentar, serta crop di `selection.md`.
4. `04-caption-and-translation.md`: buat `.ass` dari timestamp WhisperX. Terjemahan hanya mengisi teks.
5. `05-render-and-review.md`: ffmpeg crop 9:16, burn caption, lalu verifikasi.
6. `06-split-layout.md`: layout split (webcam atas + gameplay bawah) untuk stream/gameplay; ukur region `cam`/`game` dengan `scripts/measure_webcam.py`.
