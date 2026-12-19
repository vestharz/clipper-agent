"""Pasang model face tracking MediaPipe (auto_frame_face) ke cache/autoframe secara eksplisit.

Bukan bagian alur render: render/autoframe biasa tidak pernah mengunduh model dan
langsung fallback ke Fase 1 kalau model belum ada. Jalankan perintah ini sekali bila
mau memakai Fase 2 (wajah + speaker).
"""
import argparse
import sys

import auto_frame_face as af


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--timeout", type=float, default=af.DOWNLOAD_TIMEOUT_S,
                    help=f"timeout koneksi per model dalam detik (default {af.DOWNLOAD_TIMEOUT_S})")
    a = ap.parse_args()
    print(f"Tujuan: {af.MODELS_DIR}")
    for name, (url, sha, size) in af.FACE_MODELS.items():
        print(f"  {name}: {url} (~{size} byte, sha256 {sha[:12]}...)")
    try:
        for line in af.install_faces(timeout=a.timeout):
            print(line)
    except RuntimeError as exc:
        sys.exit(f"Gagal memasang model: {exc}")
