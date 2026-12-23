"""Verifikasi MP4 hasil render tanpa vision (ganti vision_analyze yang sering 503).

Pakai:
    .venv/Scripts/python.exe check_render.py output/clip01_9x16.mp4 [--cam-h 720] [--frames 5,20,50]

Yang dicek:
  * resolusi 1080x1920, ada video H.264 + audio AAC, durasi > 0
  * panel webcam (0..cam_h) dan panel gameplay (cam_h..1080) tidak hitam/kosong
    (mean & std piksel wajar; panel hitam rata memberi std ~0)
  * tidak ada bar hitam di tepi kiri/kanan (kolom tepi hampir seragam)

Untuk layout crop penuh (bukan split), jalankan tanpa --cam-h: hanya cek
resolusi/kodek/durasi dan bar tepi.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def probe(path):
    done = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        sys.exit(f"ffprobe gagal: {done.stderr.strip()}")
    return json.loads(done.stdout)


def grab(path, t, out: Path):
    import cv2
    import numpy as np
    done = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                           "-ss", str(t), "-i", str(path), "-frames:v", "1", str(out)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode or not out.exists():
        sys.exit(f"ambil frame t={t} gagal: {done.stderr.strip()}")
    return cv2.imdecode(np.fromfile(out, np.uint8), cv2.IMREAD_COLOR)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video", type=Path)
    ap.add_argument("--cam-h", type=int, default=0, help="tinggi panel webcam dalam px kanvas (0 = bukan split)")
    ap.add_argument("--frames", default="", help="detik dipisah koma; kosong = sebar otomatis di durasi")
    a = ap.parse_args()
    info = probe(a.video)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), {})
    au = next((s for s in info["streams"] if s["codec_type"] == "audio"), {})
    problems = []
    if (v.get("width"), v.get("height")) != (1080, 1920):
        problems.append(f"resolusi {v.get('width')}x{v.get('height')} != 1080x1920")
    if v.get("codec_name") != "h264":
        problems.append(f"video codec {v.get('codec_name')} != h264")
    if au.get("codec_name") != "aac":
        problems.append(f"audio codec {au.get('codec_name')} != aac")
    duration = float(info["format"].get("duration") or 0)
    if duration <= 0:
        problems.append("durasi tidak terbaca")
    print(f"{a.video.name}: {v.get('width')}x{v.get('height')} {v.get('codec_name')}+{au.get('codec_name')} {duration:.2f}s")

    if a.frames:
        times = [float(x) for x in a.frames.split(",")]
    else:
        times = [duration * f for f in (0.1, 0.5, 0.85)]
    with tempfile.TemporaryDirectory() as td:
        for t in times:
            img = grab(a.video, t, Path(td) / f"f{t}.jpg")
            h, w = img.shape[:2]
            panels = [("cam", (0, a.cam_h)), ("game", (a.cam_h, h))] if a.cam_h else [("full", (0, h))]
            for name, (y0, y1) in panels:
                roi = img[y0:y1]
                if roi.size and roi.std() < 3:
                    problems.append(f"t={t:.0f}s panel {name} rata (std {roi.std():.1f}) — mungkin hitam/kosong")
            for side, edge in (("kiri", img[:, :30]), ("kanan", img[:, -30:])):
                if edge.size and edge.std() < 3:
                    problems.append(f"t={t:.0f}s bar hitam {side} (std {edge.std():.1f})")
            if a.cam_h:
                print(f"  t={t:.0f}s cam_mean={img[0:a.cam_h].mean():.0f} game_mean={img[a.cam_h:h].mean():.0f}")
            else:
                print(f"  t={t:.0f}s mean={img.mean():.0f}")
    if problems:
        print("MASALAH:")
        for p in problems:
            print("  -", p)
        sys.exit(1)
    print("OK: layout & teknis lolos")


if __name__ == "__main__":
    main()
