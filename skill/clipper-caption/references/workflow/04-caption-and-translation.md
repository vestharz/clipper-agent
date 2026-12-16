# 04 — Caption dan terjemahan

## Aturan bahasa
| Audio | `translate` | Tindakan |
|---|---|---|
| id / en | `none` (default) | caption mengikuti audio |
| id / en | `id` / `en` | hanya jika user meminta |
| lain (ja, ko, …) | wajib ditanyakan ke user | terjemahkan ke ID atau EN |

## Proses
1. Jalankan `.venv\Scripts\python.exe tools\build_subs.py projects\<job> clip01`.
   - Jika `translate: none`, hasilnya langsung `captions/clip01.ass`. Lanjut ke tahap 05.
   - Jika ada terjemahan, tool berhenti dan menyebut jumlah cue.
2. Untuk terjemahan, buat dulu file cue sumber tanpa terjemahan:
   ubah sementara `translate: none`, jalankan tool, lalu baca baris `Dialogue: 0,` di `.ass`. Satu baris = satu cue.
3. Tulis `captions/clip01.translate.txt` dengan **satu baris terjemahan per cue, dalam urutan yang sama**.
   - Kalimat panjang dipadatkan supaya terbaca dalam durasi cue. Jangan memindahkan teks ke cue lain.
4. Kembalikan nilai `translate`, lalu jalankan `build_subs.py` lagi. Tool menolak jika jumlah baris tidak cocok.
5. Timing tidak pernah diedit manual di `.ass`.

## Checkpoint cue (WAJIB, sebelum render)
1. Jalankan `build_subs.py projects\<job> clip01 --show`. Tabel berisi waktu, teks sumber, terjemahan, dan tanda `⚠ dengarkan` untuk kata dengan confidence WhisperX < 0,50.
2. Tampilkan tabel itu ke user (teks sumber + terjemahan berdampingan), sebutkan kata yang mencurigakan walau confidence-nya tinggi (nama diri, istilah medis, kanji salah), lalu **berhenti dan tunggu persetujuan**. Untuk klaster kata ber-flag, verifikasi skor per kata di `transcript/words.json` (tampilkan nilai ekstremnya dan penilaian koherensi semantiknya, tetapi tetap wajibkan cek-dengar user — koherensi konteks tidak menggantikan mendengarkan). Ungkapkan juga cue yang durasinya membentang melewati jeda diam panjang antar-fragmen (`build_cues` dapat mengelompokkan fragmen pendek menjadi satu cue yang tetap tampil selama jeda): sebutkan durasi cue dan letak jedanya. Bila user meminta caption hanya tampil saat ada suara, pecah lewat `build_cues()` (langkah pasca-grup: gap antar kata >2,0 dtk memecah grup) lalu rebuild dan tampilkan ulang tabelnya — jangan edit manual timing di `.ass`; sesudah pecah, verifikasi cue lain tidak berubah teks/waktunya, jumlah cue baru cocok dengan `translate.txt` bila ada, dan tampilkan tabel timing per kata di sekitar jeda itu. Fragmen ucapan yang terpotong jeda dipertahankan apa adanya; jangan menambahkan kata yang tidak terucap untuk melengkapinya.
3. Setelah user setuju: `.venv\Scripts\python.exe tools\approve_cues.py projects\<job> clip01 --i-reviewed`.
   - Persetujuan menyimpan hash `.ass` + isi `selection.md`. Mengubah cue, judul, komentar, atau crop membuatnya kedaluwarsa, dan `render_clip.py` menolak render sampai disetujui ulang.
   - Data transkrip lama belum punya `score`; tabel akan mencetak peringatan bahwa tanda otomatis tidak tersedia. Transkripsi ulang untuk mendapatkannya.
   - Jangan pernah menyetujui sendiri tanpa user. `--i-reviewed` hanya untuk diketik setelah user menjawab.

### Bahasa tanpa spasi (ja/zh)
Untuk `ja`, `build_subs.py` otomatis: token karakter WhisperX disusun ulang, dipecah dengan BudouX, dan waktu cue diambil dari token pertama/terakhir frasa. Tinjau cue JA beserta terjemahan sebelum render (contoh: `projects/demo-ja-videowiki`). `zh` masih memakai batas karakter.

## Outputs
`captions/<clip>.ass` dan, jika ada, `captions/<clip>.translate.txt`.
