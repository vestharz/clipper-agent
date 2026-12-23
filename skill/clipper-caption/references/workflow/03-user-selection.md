# 03 — Pilihan user (CHECKPOINT)

Jangan lanjut sebelum user menjawab.

1. Tunjukkan ringkasan `candidates.md`.
2. Minta user memilih kandidat, lalu tanyakan judul hook, komentar/konteks, posisi crop, dan apakah komentar ikut ditampilkan.
   Untuk setiap kandidat, sebutkan bentuk frame yang disarankan: `crop` kalau subjek utama di tengah (talking-head), `fit` kalau frame 16:9 punya label/teks di tepi yang sayang terpotong (diagram, infografis, rekaman layar).
   Usulan AI boleh dipakai jika user menyetujuinya.
3. Tulis ke `selection.md` dengan satu blok per klip:

```
## clip01
in: 00:12:03.420
out: 00:12:41.900
title: Judul hook di layar
comment: Konteks/komentar dari user
show_comment: yes
crop: center        # center | left | right | <x piksel pusat di video sumber> | fit (letterbox) | auto | autoframe (ikut wajah/pembicara per segmen) | split (webcam atas, gameplay bawah, TikTok gaming)
lang: en
translate: none     # none | id | en
highlight: word      # word (highlight per kata) | off
cap_margin: 560      # 0-900; 560 = ±65-70% tinggi; 670 = caption lebih tinggi
```

4. Tanyakan konfirmasi sekali lagi bila ada nilai yang kamu isi sendiri.
5. Teks `title` dan `comment` adalah milik user. Jangan ubah tanpa izin.
