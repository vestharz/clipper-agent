# 00 — Discovery kandidat video (opsional)

Lewati step ini bila user memberi link langsung.

## Inputs
| Sumber | Lokasi |
|---|---|
| Kriteria user | chat (topik, min views, umur max, durasi max, n default 5) |
| Search backend | TinyFish / `web_search` |

## Proses
1. Tanya/ambil kriteria: `topik`, `min_views`, `max_age`, `max_duration`, `n` (default 5).
2. Cari video. Untuk tiap kandidat, **verifikasi metadata via yt-dlp TANPA unduh**:
   ```
   yt-dlp --js-runtimes node --no-playlist --skip-download \
     --print "TITLE:%(title)s|THUMB:%(thumbnail)s|CH:%(channel)s|DATE:%(upload_date)s|DUR:%(duration)s|VIEWS:%(view_count)s" "<URL>"
   ```
   Jangan percaya angka dari snippet search.
3. **Dedup**: buang video yang sudah dipakai proyek lain (cek `projects/*/discovery/discovery.md` + `source/meta.json`).
4. **Unduh thumbnail kandidat** (kecil, ~20–100 KB, bukan video) ke `discovery/thumbs/<n>_<id>.jpg` via `urllib.request.urlretrieve` di Python workspace (curl tidak ada di git-bash). Lewati kalau URL thumbnail 404.
5. Tampilkan **di chat** (bukan cuma file): per kandidat satu blok kecil — thumbnail lewat `MEDIA:<path>`, lalu judul, link, channel, durasi, upload date, views, dan satu baris kenapa cocok untuk klip.
6. Tulis arsip `discovery/discovery.md` (tabel ringkas + status `PENDING`).
7. **CHECKPOINT**: BERHENTI. Jangan unduh video otomatis. Tunggu user pilih satu (atau beberapa) link.

## Outputs
- `discovery/discovery.md` (arsip, status PENDING)
- `discovery/thumbs/` (file gambar thumbnail — boleh dihapus, bukan bagian repo)
- Link pilihan user → lanjut `01-source-and-transcript.md`

## Aturan efisiensi
- Nol unduhan video sampai user memilih.
- Thumbnail saja yang boleh diunduh saat discovery (~KB, bukan GB).
- Verifikasi viewcount lewat yt-dlp, bukan asumsi search.
