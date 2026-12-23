"""Kotaki webcam & gameplay pakai mouse, lalu simpan sebagai `crop: split` di selection.md.

Pakai:  .venv\\Scripts\\python.exe tools\\pick_layout.py projects\\<job> clip01 [--game2-in 00:12:30]
Tidak merender klip dan tidak menyetujui apa pun. Hanya preview 3 frame (awal, tengah,
akhir) di review/<clip>_layout.png; selection.md berubah setelah kamu tekan ENTER.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from common import (ass_file, parse_selection, parse_time, safe_path, split_filter, split_layout,
                    update_selection, validate_clip_id)
from render_clip import esc_filter_path

CANCELLED = "Dibatalkan; selection.md tidak diubah."


def ffmpeg_frame(args, out: Path):
    import cv2
    done = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args,
                           "-frames:v", "1", str(out)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if done.returncode or not out.exists():
        sys.exit(f"FFmpeg gagal mengambil frame:\n{done.stderr.strip()}")
    return cv2.imdecode(np.fromfile(out, np.uint8), cv2.IMREAD_COLOR)  # aman untuk path non-ASCII


def select_box(frame, window: str) -> str:
    import cv2
    scale = min(1.0, 1280 / frame.shape[1], 720 / frame.shape[0])
    view = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    print(f"-> {window}  (tarik mouse, lalu ENTER; tekan C untuk batal)", flush=True)
    x, y, w, h = cv2.selectROI(window, view, showCrosshair=False)
    cv2.destroyAllWindows()
    if not w or not h:
        sys.exit(CANCELLED)
    full_h, full_w = frame.shape[:2]
    x0, y0 = round(x / scale), round(y / scale)
    x1, y1 = min(full_w, round((x + w) / scale)), min(full_h, round((y + h) / scale))
    return f"{x0},{y0},{x1 - x0},{y1 - y0}"


def preview(video: Path, meta: dict, c: dict, tmp: Path):
    """Tiga frame berdampingan, memakai filter yang sama persis dengan render."""
    layout = split_layout(c, meta)
    duration = c["end"] - c["start"]
    ass = tmp / "preview.ass"
    ass.write_text(ass_file([{"start": 0.0, "end": 1.0, "text": "contoh caption di sini"}], c["title"],
                            c["comment"], show_comment=c["show_comment"] == "yes", credit=c["credit"],
                            cap_margin=c["cap_margin"], highlight="off", title_end=1.0,
                            title_margin=layout["title_margin"], labels=layout["labels"]), encoding="utf-8")
    graph = split_filter(layout) + f";[stack]subtitles={esc_filter_path(ass)},scale=360:640[v]"
    shots = []
    for i, offset in enumerate((0.0, duration / 2, max(duration - 0.2, 0.0))):
        args = ["-ss", f"{c['start'] + offset:.3f}", "-i", str(video)]
        if layout["game2_start"] is not None:
            args += ["-ss", f"{layout['game2_start'] + offset:.3f}", "-i", str(video)]
        shots.append(ffmpeg_frame([*args, "-filter_complex", graph, "-map", "[v]"], tmp / f"shot{i}.png"))
    gap = np.full((640, 8, 3), 255, np.uint8)
    return np.hstack([shots[0], gap, shots[1], gap, shots[2]])


def ask(image) -> int:
    import cv2
    window = "Preview: ENTER = simpan, R = ulang, ESC = batal"
    cv2.imshow(window, image)
    print(f"-> {window}", flush=True)
    key = -1
    while key == -1:
        key = cv2.waitKey(100)
        if key == -1 and cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
            key = 27  # jendela ditutup lewat tombol X
    cv2.destroyAllWindows()
    return key & 0xFF


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", type=Path)
    ap.add_argument("clip", nargs="?", default="clip01")
    ap.add_argument("--game2-in", help="waktu mulai gameplay kedua di video sumber (layout 2 game)")
    a = ap.parse_args()
    try:
        import cv2  # noqa: F401
    except ImportError:
        sys.exit("OpenCV belum ada di .venv; jalankan .\\sync-venv.ps1 dulu.")
    project = a.project.resolve()
    selection = project / "selection.md"
    if not selection.exists():
        sys.exit(f"{selection} tidak ada. Cek nama job-nya.")
    clip_id = validate_clip_id(a.clip)
    clips = parse_selection(selection)
    if clip_id not in clips:
        sys.exit(f"{clip_id} tidak ada di selection.md (ada: {', '.join(clips)})")
    c = clips[clip_id]
    meta = json.loads(safe_path(project, "source", "meta.json").read_text(encoding="utf-8"))
    video = safe_path(project, meta["file"])
    half = (c["end"] - c["start"]) / 2
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        frame = ffmpeg_frame(["-ss", f"{c['start'] + half:.3f}", "-i", str(video)], tmp / "frame.png")
        while True:
            c.pop("game2", None)
            c.pop("game2_in", None)
            c["cam"] = select_box(frame, "1. Kotaki WEBCAM")
            c["game"] = select_box(frame, "2. Kotaki GAME (jangan kena webcam)")
            if a.game2_in:
                second = ffmpeg_frame(["-ss", f"{parse_time(a.game2_in) + half:.3f}", "-i", str(video)],
                                      tmp / "frame2.png")
                c["game2"] = select_box(second, "3. Kotaki GAME KEDUA")
                c["game2_in"] = a.game2_in
            image = preview(video, meta, c, tmp)
            out = safe_path(project, "review", f"{clip_id}_layout.png")
            out.parent.mkdir(exist_ok=True)
            import cv2
            cv2.imencode(".png", image)[1].tofile(out)
            key = ask(image)
            if key in (10, 13):
                break
            if key not in (ord("r"), ord("R")):
                sys.exit(CANCELLED)
    update_selection(selection, clip_id, {"crop": "split", "cam": c["cam"], "game": c["game"],
                                          "game2": c.get("game2"), "game2_in": c.get("game2_in")})
    print(f"Tersimpan di selection.md ({clip_id}). Preview: {out}")
    print("Lanjut: minta agent jalankan build_subs.py --show, setujui cue, lalu render.")


if __name__ == "__main__":
    main()
