# 02 — Lima kandidat

## Inputs
| Sumber | Lokasi | Scope |
|---|---|---|
| Transkrip | `transcript/transcript.md` | seluruhnya; untuk video panjang, baca per jendela |
| Rubrik | `references/clip-scoring.md` | seluruhnya |
| Meta | `source/meta.json` | durasi |

## Proses
1. Baca transkrip bernomor. Pilih rentang segmen `[awal]–[akhir]` untuk 5 kandidat yang tidak saling tumpang tindih, dengan durasi sekitar 15–75 detik. Untuk video panjang (ratusan segmen), baca transkrip per jendela bab/guest dari brief (mis. `read_file` per potongan ±400–500 baris) lalu verifikasi rentang terpilih dalam konteks penuhnya — membaca seluruh file sekaligus berisiko memotong di tengah rentang.
2. Ambil waktu `in` dari start segmen awal dan `out` dari end segmen akhir. **Jangan mengarang waktu.** Bila segmen akhir WhisperX menggabungkan punchline dengan obrolan sesudahnya (interupsi/host mulai pertanyaan berikut), `out` tetap di akhir segmen, tetapi ungkapkan ekor itu di catatan kandidat — out yang dipotong manual di tengah segmen akan melanggar timing segmen.
3. Cek visual setiap kandidat (bukan hanya konten campuran): ambil satu frame di dalam/pada awal rentang (`ffmpeg -ss <t> -i source\video.mp4 -frames:v 1 review\<id>_<t>.jpg`; transkrip tidak menangkap aksi, ekspresi, atau siapa yang benar-benar terlihat). Untuk banyak kandidat, susun frame-frame itu menjadi satu strip kontak dengan ffmpeg (`hstack`/`vstack` dari frame-frame 480x270) lalu inspeksi visual sekali untuk semua — lebih murah dan posisi subjek antar-kandidat langsung terbandingkan.
4. Usulkan crop dari bukti frame, bukan asumsi: bila subjek utama berada di tepi kiri/kanan, berupa two-shot yang berjauhan, grup menyebar, atau ada overlay/teks penting di tepi frame, usulkan `fit` (letterbox); usulkan `center`/`left`/`right`/`auto` hanya bila subjek utama memang dekat posisi itu pada frame yang diperiksa (`auto` = skrip memilih posisi X dari skor gerakan + detail klip). Catat di kandidat bahwa cek ini dari satu frame per kandidat.
5. Nilai setiap kandidat dengan rubrik, lalu urutkan dari yang terkuat. Turunkan skor *standalone* bila identitas/konteks penentu hanya visual (nama orang tidak terucap di rentang, hanya teridentifikasi dari gambar/bab), dan tandai di catatan kandidat: kata umpatan di dalam rentang, serta nama/istilah yang kemungkinan salah dengar ASR (jangan menyatakan nama yang tidak pasti sebagai fakta dari transkrip saja). Untuk video multi-bab/multi-guest, sebarkan kandidat antar-bab/pembicara bila kualitasnya sebanding — dua rentang bersebelahan dari percakapan yang sama membuat set terasa duplikatif.
6. Tulis `candidates.md` dengan isi per kandidat: rentang segmen, `in`/`out`, durasi, skor 4×25, alasan singkat, kutipan pembuka, usulan judul hook, dan usulan crop (`center`/`left`/`right`/`fit`/`auto`) beserta alasan visualnya. Judul di sini selalu usulan; field yang dinyatakan milik user (terutama komentar) tidak diisi agent.

## Audit sebelum lanjut
- [ ] Ada 5 kandidat dan tidak ada yang tumpang tindih.
- [ ] Setiap `out` berada setelah punchline atau jawaban, bukan di tengah kalimat.
- [ ] Bukan intro, sponsor, atau ajakan subscribe.

## Outputs
`candidates.md`, lalu berhenti dan tunjukkan ke user.
