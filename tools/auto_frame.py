"""Dynamic 9:16 crop plan per segmen (belajar dari YaClip: debounce/hold/min-shot).

Fase 1 (default, zero-dependency): skor aktivitas kolom FFmpeg+numpy lewat
`auto_crop` yang sudah ada. Fase 2 (`auto_frame_face.py`, opsional, butuh
mediapipe): wajah + speaker aktif (MAR + audio). `plan_clip()` mencoba Fase 2
bila model & mediapipe tersedia, lalu fallback ke Fase 1, lalu crop statis.
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

from auto_crop import best_window, column_score, gray_frames

WINDOW_SECONDS = 0.5
SAMPLE_FPS = 3.0
HOLD_SECONDS = 1.0
MIN_SHOT_SECONDS = 2.0
MIN_SEGMENT_SECONDS = 1.5
NEAR_TOLERANCE = 0.10
SWITCH_MARGIN = 0.25
SMOOTH_WINDOWS = 3
MAX_SEGMENTS_PER_MIN = 12
SCALE_W = 192

# Fase 2 (face) memakai ambang sendiri di auto_frame_face.py; file ini hanya
# memanggilnya bila tersedia.


def window_centers(video, start, end, width, height, window=WINDOW_SECONDS,
                   sample_fps=SAMPLE_FPS):
    """Satu target cx per jendela waktu dari aktivitas gerakan+detail kolom."""
    crop_w = 2 * round(height * 9 / 32)
    if crop_w > width or end <= start:
        return [], crop_w
    frames = gray_frames(video, start, end - start, width=SCALE_W, sample_fps=sample_fps)
    grid_w = frames.shape[2]
    win = max(1, round(grid_w * crop_w / width))
    if win >= grid_w or len(frames) < 2:
        return [], crop_w
    step_frames = max(1, round(window * sample_fps))
    out = []
    for i in range(0, len(frames), step_frames):
        chunk = frames[i:i + step_frames]
        if len(chunk) < 2:
            # 1 frame -> std per kolom = 0, skor semua nol, best_window jatuh ke tengah.
            chunk = frames[max(0, i - 1):i + 1]
        if len(chunk) < 2:
            continue
        score = column_score(chunk)
        left = best_window(score, win)
        cx = round((left + win / 2) * width / grid_w)
        out.append({"t": start + i / sample_fps, "cx": int(cx), "left": int(left),
                    "score": float(score[left:left + win].sum()), "score_arr": score,
                    "grid_w": grid_w, "win": win})
    return out, crop_w


def _score_for_cx(c, cx, width):
    left = int(round(cx / width * c["grid_w"]) - c["win"] / 2)
    left = max(0, min(left, c["grid_w"] - c["win"]))
    return float(c["score_arr"][left:left + c["win"]].sum())


def _smooth_centers(centers, k, width=None):
    if k <= 1 or len(centers) < 3:
        return centers
    xs = np.array([c["cx"] for c in centers], dtype=float)
    half = k // 2
    out = []
    for i, c in enumerate(centers):
        lo, hi = max(0, i - half), min(len(xs), i + half + 1)
        c2 = dict(c)
        c2["cx"] = int(round(float(np.median(xs[lo:hi]))))
        if width:
            left = int(round(c2["cx"] / width * c["grid_w"]) - c["win"] / 2)
            c2["left"] = max(0, min(left, c["grid_w"] - c["win"]))
            c2["score"] = _score_for_cx(c2, c2["cx"], width)
        out.append(c2)
    return out


def segments_from_centers(centers, start, end, width, height, crop_w, **kw):
    """Debounce/hold/min-shot/switch-margin + merge + guard, dipakai Fase 1 & 2.

    centers: list [{t, cx, score, score_arr, grid_w, win}], sudah di-smooth.
    require_switch_margin=False untuk Fase 2 (skor speaker tidak sebanding).
    Return: list [{start, end, cx}].
    """
    window = kw.get("window", WINDOW_SECONDS)
    if len(centers) > 1 and centers[1]["t"] > centers[0]["t"]:
        window = centers[1]["t"] - centers[0]["t"]  # dt nyata (step_frames/sample_fps)
    hold_s = kw.get("hold", HOLD_SECONDS)
    min_shot_s = kw.get("min_shot", MIN_SHOT_SECONDS)
    min_seg_s = kw.get("min_segment", MIN_SEGMENT_SECONDS)
    tol = kw.get("near_tolerance", NEAR_TOLERANCE) * width
    margin = kw.get("switch_margin", SWITCH_MARGIN)
    use_margin = kw.get("require_switch_margin", True)
    if not centers:
        return [{"start": round(start, 3), "end": round(end, 3), "cx": width // 2}]

    hold = max(1, round(hold_s / window))
    min_shot = max(1, round(min_shot_s / window))
    segments = []
    seg_xs = [centers[0]["cx"]]
    seg_start = start
    committed_cx = centers[0]["cx"]
    committed_steps = 1
    pending_cx = None
    pending_n = 0

    def close(seg_end):
        cx = int(round(float(np.median(seg_xs))))
        cx = max(crop_w // 2, min(cx, width - crop_w // 2))
        segments.append({"start": round(seg_start, 3), "end": round(seg_end, 3), "cx": cx})

    for c in centers[1:]:
        cx = c["cx"]
        if abs(cx - committed_cx) <= tol:
            seg_xs.append(cx)
            committed_steps += 1
            pending_cx, pending_n = None, 0
            continue
        if committed_steps < min_shot:
            seg_xs.append(committed_cx)
            committed_steps += 1
            continue
        challenger = c["score"]
        incumbent = _score_for_cx(c, committed_cx, width)
        if use_margin and incumbent > 0 and challenger < incumbent * (1 + margin):
            seg_xs.append(committed_cx)
            committed_steps += 1
            pending_cx, pending_n = None, 0
            continue
        if pending_cx is not None and abs(cx - pending_cx) <= tol:
            pending_n += 1
        else:
            pending_cx, pending_n = cx, 1
        if pending_n >= hold:
            close(c["t"])
            committed_cx = cx
            seg_xs = [cx]
            seg_start = c["t"]
            committed_steps = 1
            pending_cx, pending_n = None, 0
        else:
            seg_xs.append(committed_cx)
            committed_steps += 1
    close(end)

    def weighted_cx(a, b):
        # cx rata-rata berbobot durasi; segmen panjang mendominasi posisi crop.
        da = max(0.0, a["end"] - a["start"])
        db = max(0.0, b["end"] - b["start"])
        return int(round((a["cx"] * da + b["cx"] * db) / (da + db))) if da + db > 0 else a["cx"]

    merged = []
    for seg in segments:
        if merged and abs(seg["cx"] - merged[-1]["cx"]) <= tol:
            merged[-1]["cx"] = weighted_cx(merged[-1], seg)
            merged[-1]["end"] = seg["end"]
        else:
            merged.append(dict(seg))

    # gabung segmen yang terlalu pendek (< min_seg_s) ke tetangga terdekat
    changed = True
    while changed and len(merged) > 1:
        changed = False
        for i, seg in enumerate(merged):
            if seg["end"] - seg["start"] >= min_seg_s:
                continue
            if i == 0:
                nxt = merged[1]
                nxt["cx"] = weighted_cx(seg, nxt)
                nxt["start"] = seg["start"]
                del merged[0]
            elif i == len(merged) - 1:
                prev = merged[i - 1]
                prev["cx"] = weighted_cx(prev, seg)
                prev["end"] = seg["end"]
                del merged[i]
            else:
                prev, nxt = merged[i - 1], merged[i + 1]
                near = prev if abs(seg["cx"] - prev["cx"]) <= abs(seg["cx"] - nxt["cx"]) else nxt
                if near is prev:
                    prev["cx"] = weighted_cx(prev, seg)
                    prev["end"] = seg["end"]
                    del merged[i]
                else:
                    nxt["cx"] = weighted_cx(nxt, seg)
                    nxt["start"] = seg["start"]
                    del merged[i]
            changed = True
            break

    for seg in merged:
        seg["cx"] = int(max(crop_w // 2, min(seg["cx"], width - crop_w // 2)))
    return merged


def plan(video, start, end, width, height, **kw):
    """Fase 1: crop plan dari skor aktivitas kolom (FFmpeg+numpy, zero-dependency)."""
    window = kw.get("window", WINDOW_SECONDS)
    sample_fps = kw.get("sample_fps", SAMPLE_FPS)
    smooth = kw.get("smooth", SMOOTH_WINDOWS)
    centers, crop_w = window_centers(video, start, end, width, height,
                                     window=window, sample_fps=sample_fps)
    centers = _smooth_centers(centers, smooth, width=width)
    segs = segments_from_centers(centers, start, end, width, height, crop_w, **kw)
    max_per_min = kw.get("max_segments_per_min", MAX_SEGMENTS_PER_MIN)
    duration_min = max(1e-6, (end - start) / 60.0)
    if len(segs) > max_per_min * duration_min + 1:
        # footage terlalu ramai untuk lompatan crop -> crop tengah statis tanpa decode ulang
        return [{"start": round(start, 3), "end": round(end, 3), "cx": int(width // 2),
                 "fallback": "static-guard"}]
    return segs


def plan_clip(video, start, end, width, height, **kw):
    """Entry untuk render: coba Fase 2 (face) -> Fase 1 (kolom) -> statis center."""
    if not kw.get("no_face", False):
        try:
            from auto_frame_face import DETECT_FPS, plan_face
            segs = plan_face(video, start, end, width, height,
                             detect_fps=kw.get("detect_fps", DETECT_FPS))
            if segs:
                return segs, "face"
        except (ImportError, OSError, RuntimeError) as exc:  # mediapipe/model tidak tersedia
            print(f"autoframe: fase 2 (face) dilewati: {exc}", file=sys.stderr)
    try:
        segs = plan(video, start, end, width, height, **kw)
        return segs, ("static" if segs and segs[0].get("fallback") else "columns")
    except (ImportError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"autoframe: fase 1 (kolom) gagal: {exc}", file=sys.stderr)
        return [{"start": round(start, 3), "end": round(end, 3), "cx": width // 2}], "center"


def to_json(segments, method=None):
    data = {"segments": segments}
    if method:
        data["method"] = method
    return json.dumps(data, indent=1)


if __name__ == "__main__":
    from auto_crop import probe_width_height
    if len(sys.argv) < 2:
        sys.exit("pemakaian: auto_frame.py <video> [start] [end]")
    path = Path(sys.argv[1])
    a, b = (float(x) for x in sys.argv[2:4]) if len(sys.argv) > 3 else (0.0, 8.0)
    w, h = probe_width_height(path)
    segs, method = plan_clip(path, a, b, w, h)
    print(to_json(segs, method))
