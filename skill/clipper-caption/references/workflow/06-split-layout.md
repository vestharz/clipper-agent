# 06 — Layout split (webcam atas, gameplay bawah)

Set `crop: split` plus region opsional di `selection.md`:

```text
crop: split
cam: 260,320,140,10
game: 1480,1080,440,0
```

Format nilai: `x,y,lebar,tinggi` di koordinat frame sumber. `cam` dan `game` wajib — tanpanya `split_layout()` berhenti dengan `ValueError` ("crop: split butuh 'cam: x,y,lebar,tinggi'; jalankan pilih-layout.bat"), tidak ada default proporsional. Lane atas 1080x768 (40%), lane bawah 1080x1152 (60%), keduanya di-scale cover.

## Urutan kerja yang terbukti

1. **Ukur region webcam dari piksel, jangan dari perkiraan vision.** Vision memberi angka berbeda-beda untuk frame yang sama; deteksi tepi/detail berbasis cv2 memberi angka identik di beberapa frame. Jalankan `scripts/measure_webcam.py` pada 2–3 frame dari klip yang sama dan ambil nilai yang konsisten.
2. **Kotak webcam bukan wajah.** Webcam streamer sering sebagian besar dinding; crop ke seluruh kotak membuat wajah kecil dan separuh lane kosong. Skor beberapa kandidat crop dengan face detector (`--candidates`) dan pilih yang area wajahnya paling besar tanpa menyentuh tepi.
3. **Gameplay harus mulai di x = lebar webcam** (atau lebih), supaya PiP webcam tidak muncul lagi di lane bawah. Bila user bilang "di bawah masih kelihatan muka", itu tanda region gameplay menimpa area webcam.
4. **Jangan stretch.** Scale dengan `force_original_aspect_ratio=increase` lalu crop tengah; `scale` biasa membuat wajah lonjong karena rasio sumber (4:3) beda dengan lane (9:16-ish).
5. **Verifikasi hasil** di frame yang jatuh di dalam rentang cue (bukan di jeda antar-cue): wajah tidak lonjong, tidak ada PiP di lane bawah, caption terbaca. Bila user masih komplain "terlalu lebar/kosong", ulangi langkah 1–3 dengan kandidat lebih ketat, bukan menebak angka baru.

## Pola layout TikTok yang jadi acuan

Contoh klip TikTok gaming streamer: webcam ~30–40% tinggi di atas, sisa bawah gameplay, judul menyeberang seam webcam/gameplay, caption di lower-middle. Proporsi ini titik awal yang aman; sesuaikan bila user minta wajah lebih besar.

## Pitfall: vision provider tidak stabil

`vision_analyze` bisa gagal sesaat (502 Bad gateway, timeout). Tunggu ~20–30 detik lalu kirim ulang permintaan yang SAMA; jangan mengurangi pertanyaan menjadi tidak berguna. Untuk pengukuran angka (koordinat, ukuran kotak) tetap pakai pengukuran deterministik di atas — vision bagus untuk menilai "enak dilihat atau tidak", bukan untuk angka presisi.

## Pitfall: caption "hilang" di frame tertentu

Sebelum menganggap caption rusak, cocokkan detik frame dengan tabel cue (`build_subs.py --show`): jeda antar-cue memang tidak menampilkan caption. Ambil frame tambahan di dalam rentang cue untuk bukti.
