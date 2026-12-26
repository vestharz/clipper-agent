# Selection (belum dipilih)

Isi hanya klip yang sudah disetujui user. Salin blok ini dari pagar kode, ganti contoh dengan nilai pilihan user. Waktu menggunakan jam video sumber, bukan waktu relatif klip.

```text
## clip01
in: 00:01:00.000
out: 00:01:30.000
title: Teks hook user
comment: Komentar atau konteks user
show_comment: yes
crop: center
lang: en
translate: none
highlight: word
cap_margin: 560
```

Crop: `center`, `left`, `right`, `fit`, `auto`, `autoframe`, atau koordinat X pusat (piksel sumber). `auto` memilih posisi X terbaik dari skor gerakan + detail frame klip (statis, tanpa pelacakan). `autoframe` (opt-in) mengikuti wajah/pembicara aktif per segmen; butuh mediapipe+model untuk jalur wajah, tanpa itu fallback ke Fase 1 kolom/statis. `translate`: `none`, `id`, atau `en`. `split` menumpuk webcam di atas gameplay; isinya (`cam`, `game`, opsional `game2`, `game2_in`, format `x,y,lebar,tinggi`) ditulis oleh `pilih-layout.bat`, jangan ditebak; `label`/`label2` opsional. Komentar ` # ...` boleh ditambahkan pada opsi, tetapi di `title`, `comment`, dan `credit` tanda `#` adalah bagian dari teks.

`highlight`: `word` (default) mewarnai kata satu per satu mengikuti waktu WhisperX; `pop` menambahkan animasi pop-in cepat saat cue muncul (tetap dengan highlight kata saat tidak diterjemahkan); `off` mematikan. Terjemahan selalu tampil sebagai cue biasa karena tidak punya timing per kata. `cap_margin`: jarak caption dari dasar kanvas 1920px (`0–900` supaya tidak menabrak judul) — `560` (default, ±65–70% tinggi) atau `670` sebagai opsi untuk mengangkat caption; cek sendiri overlay platform. Jika layout letterbox muat pada `crop: fit`, margin dihitung otomatis dari tepi bawah gambar.
