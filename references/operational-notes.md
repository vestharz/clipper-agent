# Catatan operasional (dari sesi nyata)

Pelajaran yang mahal didapat saat mengerjakan project nyata dan sudah tercermin di
`skill/clipper-caption/SKILL.md`. File ini menyimpan yang belum punya tempat di sana.

## Delegation & vision

- Provider `groq` tidak tersedia untuk delegation (`openrouter`/`nous`/`zai`/`kimi`/`minimax` saja).
  Biarkan `delegation` kosong supaya ikut provider utama.
- Vision provider (tokenportal) sering 502/503 saat analisis frame. Jangan retry berkali-kali:
  fallback ke `scripts/measure_webcam.py`, `scripts/check_render.py`, `scripts/font_preview.py`
  (OpenCV/libass deterministik), lalu lampirkan frame sebagai `MEDIA:` agar user menilai sendiri.

## Rasio sumber yang terburuk

- Sumber mendekati 9:16 membuat `letterbox_margins()` menyerah (guard 78% layar) dan layout crop
  penuh dipakai apa adanya; caption lalu bisa menimpa gambar. Itu by design, bukan bug.
- Klip `crop: fit` memang menimpa chat live di sumber stream: `MarginV` = tepi bawah gambar + 24px.
  User sudah menerima trade-off ini; jangan "memperbaikinya" tanpa diminta.

## Riwayat project yang sumbernya sudah dihapus

Sumber video dan transkrip project lama dihapus untuk hemat disk (beberapa GB per job); hanya
output final yang disisakan. Jadi jangan berasumsi `transcript/words.json` masih ada saat
membuka project lama — periksa dulu, dan render ulang butuh unduh ulang sumbernya.
