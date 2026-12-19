"""Pilih pusat crop 9:16 otomatis dari skor aktivitas kolom (gerakan + detail).

Frame didekode abu-abu kecil (192 px) lewat FFmpeg; tiap kolom diberi skor
gabungan gerakan antar-frame dan detail, dibobot baris di sekitar 40% tinggi
(tempat muka/aksi biasanya berada, bukan logo di bawah). Jendela selebar crop
9:16 dengan skor tertinggi menjadi posisi crop statis untuk seluruh klip.
Pelacakan dinamis sengaja tidak dipakai: benchmark 11 window menunjukkan jalur
dinamis tidak konsisten lebih baik dari jendela statis terbaik.
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

SCALE_W = 192
MOTION_WEIGHT = 0.6
FACE_ROW = 0.4
ROW_SPREAD = 0.3
PROBE_TIMEOUT_S = 60
FFMPEG_TIMEOUT_S = 600


def arg_path(video):
    """Path aman untuk argumen CLI: nama yang diawali '-' tidak boleh dibaca sebagai opsi."""
    text = str(video)
    return f"./{text}" if text.startswith("-") else text


def probe_width_height(video):
    """Dimensi tampilan video: rotasi 90/270 di metadata ("displaymatrix") ditukar."""
    done = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                           "-show_entries", "stream=width,height:stream_tags=rotate:stream_side_data=rotation",
                           "-of", "json", arg_path(video)],
                          capture_output=True, text=True, check=True, timeout=PROBE_TIMEOUT_S)
    stream = json.loads(done.stdout)["streams"][0]
    w, h = int(stream["width"]), int(stream["height"])
    rotation = stream.get("tags", {}).get("rotate")
    for side in stream.get("side_data_list", []) or []:
        if "rotation" in side:
            rotation = side["rotation"]
    try:
        if abs(int(float(rotation))) % 180 == 90:
            w, h = h, w
    except (TypeError, ValueError):
        pass
    return w, h


def gray_frames(video, start, duration, width=SCALE_W, sample_fps=3.0, size=None):
    """Frame abu-abu kecil; `size` (src_w, src_h) menghindari ffprobe ulang."""
    src_w, src_h = size or probe_width_height(video)
    src_w, src_h = max(1, int(src_w)), max(1, int(src_h))
    height = max(2, 2 * round((src_h * width / src_w) / 2))
    done = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{start:.3f}",
                           "-t", f"{duration:.3f}", "-i", arg_path(video),
                           "-vf", f"fps={sample_fps:g},scale={width}:{height},format=gray",
                           "-f", "rawvideo", "-"], capture_output=True, check=True,
                          timeout=FFMPEG_TIMEOUT_S)
    raw = np.frombuffer(done.stdout, np.uint8)
    count = len(raw) // (height * width)  # video sangat pendek bisa 0 atau 1 frame
    if not count:
        return np.zeros((1, height, width), np.float32)
    return raw[:count * height * width].reshape(count, height, width).astype(np.float32)


def row_weights(height):
    rows = np.arange(height)
    return np.exp(-0.5 * ((rows - FACE_ROW * height) / (ROW_SPREAD * height)) ** 2)


def normalize(values):
    total = values.sum()
    return values / total if total else values


def spatial_detail(frames):
    """Detail spasial per kolom: rata-rata |gradien| horizontal+vertikal tiap frame.

    Dulu dipakai frames.std(axis=0) yang sebenarnya variasi temporal antar-frame,
    bukan detail (tepi/tekstur) di dalam frame.
    """
    detail = np.zeros(frames.shape[1:], np.float64)
    for f in frames:
        f = f.astype(np.float64)
        gx = np.abs(np.diff(f, axis=1, append=f[:, -1:]))
        gy = np.abs(np.diff(f, axis=0, append=f[-1:, :]))
        detail += gx + gy
    return detail / max(1, len(frames))


def column_score(frames):
    """Skor per kolom: 0.6 gerakan + 0.4 detail spasial, dibobot baris lalu dinormalisasi."""
    rows = row_weights(frames.shape[1])
    motion = np.abs(np.diff(frames, axis=0)).sum(axis=0) if len(frames) > 1 else np.zeros(frames.shape[1:])
    detail = spatial_detail(frames)
    return (MOTION_WEIGHT * normalize((motion * rows[:, None]).sum(axis=0))
            + (1 - MOTION_WEIGHT) * normalize((detail * rows[:, None]).sum(axis=0)))


def best_window(score, win):
    """Awal jendela dengan skor tertinggi; seri mendekati maksimum diarahkan ke tengah."""
    sums = np.convolve(score, np.ones(win), mode="valid")
    best = sums.max()
    near = np.flatnonzero(sums >= best * 0.99)
    return int(near[np.argmin(np.abs(near - (len(score) - win) / 2))])


def best_center(video, start, end, width, height):
    """Pusat crop X (piksel sumber) untuk klip start-end, atau tengah bila crop tidak muat."""
    crop_w = 2 * round(height * 9 / 32)
    if crop_w > width or end <= start:
        return width // 2
    frames = gray_frames(video, start, end - start, size=(width, height))  # tanpa ffprobe ulang
    win = max(1, round(frames.shape[2] * crop_w / width))
    if win >= frames.shape[2]:
        return width // 2
    left = best_window(column_score(frames), win)
    center = round((left + win / 2) * width / frames.shape[2])
    return int(min(max(center, 0), width))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("pemakaian: auto_crop.py <video> [start] [end]")
    path = Path(sys.argv[1])
    a, b = (float(x) for x in sys.argv[2:4]) if len(sys.argv) > 3 else (0.0, 10.0)
    w, h = probe_width_height(path)
    print(best_center(path, a, b, w, h))
