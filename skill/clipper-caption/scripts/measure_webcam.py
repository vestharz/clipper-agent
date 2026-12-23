"""Ukur region webcam streamer dan pilih kandidat crop wajah terbaik.

Jalankan dengan venv workspace (butuh cv2 + numpy):
    .venv/Scripts/python.exe measure_webcam.py review/src_2700.jpg [frame2.jpg ...]
    .venv/Scripts/python.exe measure_webcam.py --candidates review/src_2700.jpg

Output deteksi: tepi webcam (x,y,w,h) dari tepi detail tertinggi; ambil nilai yang
sama di beberapa frame. Output --candidates: tiap kandidat crop di-scale persis
seperti lane split (cover 1080x768) lalu diskor face detector; pilih kandidat dengan
area wajah terbesar yang margin-nya aman (tidak menempel tepi).
"""
import sys
import cv2
import numpy as np


def detect_webcam(path):
    img = cv2.imread(path)
    if img is None:
        raise SystemExit(f"tidak bisa baca {path}")
    h, w = img.shape[:2]
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    blur = cv2.blur(g, (9, 9))
    sd = np.sqrt(np.maximum(cv2.blur(g * g, (9, 9)) - blur * blur, 0))
    band = sd[:h // 4, :]
    col = band.mean(axis=0)
    thr = col[:120].mean() * 0.6
    edge_x = max((x for x in range(10, w if w < 900 else 900) if col[x] > thr), default=0)
    sub = sd[:600, :max(edge_x, 50)]
    row = sub.mean(axis=1)
    thr2 = row[:120].mean() * 0.6
    edge_y = max((y for y in range(10, 600) if row[y] > thr2), default=0)
    return edge_x, edge_y


CANDIDATES = [
    ("full", None, None, None, None),
    ("face340", 340, 344, 100, 0),
    ("face300", 300, 320, 120, 10),
    ("face260", 260, 320, 140, 10),
]


def score_candidates(path, wc_w, wc_h):
    TW, TH = 1080, 768
    src = cv2.imread(path)
    front = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    prof = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_profileface.xml")
    for name, w, h, x, y in CANDIDATES:
        w = w or wc_w
        h = h or wc_h
        x = 0 if x is None else x
        y = 0 if y is None else y
        roi = src[y:y + h, x:x + w]
        if roi.size == 0:
            print(f"{name}: crop di luar frame")
            continue
        # tiru scale cover 1080x768
        scale = max(TW / roi.shape[1], TH / roi.shape[0])
        r = cv2.resize(roi, (int(roi.shape[1] * scale) + 1, int(roi.shape[0] * scale) + 1))
        r = r[:TH, :TW]
        g = cv2.equalizeHist(cv2.cvtColor(r, cv2.COLOR_BGR2GRAY))
        faces = []
        for cas in (front, prof):
            faces += [tuple(int(v) for v in f) for f in cas.detectMultiScale(g, 1.08, 5, minSize=(80, 80))]
        if not faces:
            print(f"{name}: src=({w}x{h}+{x}+{y}) face=None")
            continue
        fx, fy, fw, fh = max(faces, key=lambda f: f[2] * f[3])
        print(f"{name}: src=({w}x{h}+{x}+{y}) face={fw}x{fh} at ({fx},{fy}) "
              f"area={100 * fw * fh / (TW * TH):.1f}% "
              f"margins L{fx} T{fy} R{TW - fx - fw} B{TH - fy - fh}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    if args[0] == "--candidates":
        for p in args[1:]:
            x, y = detect_webcam(p)
            print(f"# {p}: webcam edge {x}x{y}")
            score_candidates(p, x, y)
    else:
        for p in args:
            x, y = detect_webcam(p)
            print(f"{p}: webcam_box=(x=0,y=0,w={x},h={y}) even=({x - x % 2},{y - y % 2})")
