"""Fase 2 fitur autoframe: deteksi wajah + speaker aktif (MediaPipe + MAR + audio).

Opsional. Butuh `mediapipe` di .venv dan 2 model (~4 MB) di cache/autoframe.
Tanpa itu `plan_face` melempar ImportError/Error dan `auto_frame.plan_clip`
otomatis fallback ke Fase 1 (kolom) lalu crop statis.

Konsep dipelajari dari YaClip (ditulis ulang):
  - BlazeFace tiling 2x2 + upscale agar wajah kecil di kerumunan terdeteksi
  - FaceLandmarker pada ROI wajah -> MAR (mulut) 13/14, 81/178, 311/402, 78/308
  - skor speaker = std(MAR) x Pearson(motion MAR, audio RMS)
  - audio RMS via FFmpeg PCM 16 kHz
"""
import subprocess

import numpy as np

from common import ROOT

DETECT_FPS = 4
HEADROOM_FACTOR = 0.18
LIP_ACTIVITY_WINDOW_S = 0.8
LIP_ACTIVITY_MIN = 0.003
COHERENCE_MIN = 0.25
AV_SYNC_WINDOW_S = 1.0
VOICE_FLOOR_FACTOR = 0.5
SPEAKER_SWITCH_MARGIN = 1.5
MAR_VERTICAL_PAIRS = ((13, 14), (81, 178), (311, 402))
MAR_WIDTH_PAIR = (78, 308)
TILES = 2
TILE_OVERLAP = 0.12   # fraksi tinggi/lebar tile; wajah di garis tengah 2x2 tidak terpotong
TILE_SCALE = 2.0
DET_CONF = 0.2
DET_URL = ("https://storage.googleapis.com/mediapipe-models/face_detector/"
           "blaze_face_short_range/float16/1/blaze_face_short_range.tflite")
LANDMARKER_URL = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/"
                  "face_landmarker/float16/1/face_landmarker.task")
MODELS_DIR = ROOT / "cache" / "autoframe"
# Pin TOFU (trust-on-first-use): SHA-256 + ukuran byte dihitung dari URL resmi Google
# Storage (bukan checksum yang diterbitkan vendor). Perlu review maintainer sebelum
# dianggap jaminan kriptografis; lihat references/known-limitations.md.
FACE_MODELS = {
    "blaze_face_short_range.tflite": (DET_URL, "b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f", 229746),
    "face_landmarker.task": (LANDMARKER_URL, "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff", 3758596),
}
DOWNLOAD_TIMEOUT_S = 60


def _sha256(path):
    import hashlib
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _download(url, dest, timeout):
    """Unduh url ke dest (file .part milik pemanggil); return jumlah byte."""
    import urllib.request
    total = 0
    with urllib.request.urlopen(url, timeout=timeout) as response, open(dest, "wb") as handle:
        while True:
            block = response.read(1 << 20)
            if not block:
                break
            handle.write(block)
            total += len(block)
    return total


def install_model(url, name, sha256=None, timeout=DOWNLOAD_TIMEOUT_S):
    """Unduh satu model ke cache/autoframe: timeout, .part, verifikasi ukuran+SHA-256, replace atomik."""
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    target = MODELS_DIR / name
    tmp = target.with_name(target.name + ".part")
    try:
        try:
            got = _download(url, tmp, timeout)
        except Exception as exc:  # jaringan/timeout/HTTP error
            raise RuntimeError(f"gagal mengunduh {name} dari {url}: {exc}") from exc
        if not tmp.exists() or got != tmp.stat().st_size or got == 0:
            raise RuntimeError(f"unduhan {name} tidak utuh ({got} byte)")
        if sha256 and _sha256(tmp) != sha256:
            raise RuntimeError(f"checksum {name} tidak cocok (diharapkan {sha256})")
        tmp.replace(target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return target


def model_path(name):
    """Path model yang sudah terpasang & terverifikasi; TIDAK pernah mengunduh."""
    url, sha, _size = FACE_MODELS[name]
    path = MODELS_DIR / name
    if not path.exists():
        raise RuntimeError(f"model {name} belum ada di {MODELS_DIR}; jalankan tools/install_faces.py")
    if _sha256(path) != sha:
        raise RuntimeError(f"checksum {name} di {MODELS_DIR} tidak cocok; hapus lalu jalankan tools/install_faces.py")
    return path


def install_faces(timeout=DOWNLOAD_TIMEOUT_S):
    """Unduh semua model face tracking dengan verifikasi; return baris laporan."""
    lines = []
    for name, (url, sha, size) in FACE_MODELS.items():
        lines.append(f"{name}: {url} -> {MODELS_DIR / name} (~{size} byte)")
        install_model(url, name, sha, timeout)
        lines.append(f"OK {name} (sha256 {sha[:12]}...)")
    return lines


def _iou(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    x1, y1 = max(ax, bx), max(ay, by)
    x2, y2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def _dedupe(boxes, thr=0.35):
    kept = []
    for b in sorted(boxes, key=lambda b: b[2] * b[3], reverse=True):
        if all(_iou(b, k) < thr for k in kept):
            kept.append(b)
    return kept


def _dist(a, b):
    return float(np.hypot(a.x - b.x, a.y - b.y))


def _mar(lms):
    mw = _dist(lms[MAR_WIDTH_PAIR[0]], lms[MAR_WIDTH_PAIR[1]])
    if mw <= 1e-6:
        return 0.0
    mv = sum(_dist(lms[a], lms[b]) for a, b in MAR_VERTICAL_PAIRS) / len(MAR_VERTICAL_PAIRS)
    return mv / mw


def _pearson(a, b):
    if len(a) < 3 or len(b) < 3:
        return 0.0
    n = min(len(a), len(b))  # audio dan motion bisa beda panjang (langkah hilang)
    a, b = np.asarray(a[:n], float), np.asarray(b[:n], float)
    if a.std() < 1e-9 or b.std() < 1e-9:
        return 0.0
    return max(0.0, float(np.corrcoef(a, b)[0, 1]))


def _load_models():
    # Cek model dulu (offline, tanpa import berat) supaya pesan "belum ada" muncul
    # bahkan saat cv2/mediapipe tidak terpasang.
    det_model, lm_model = model_path("blaze_face_short_range.tflite"), model_path("face_landmarker.task")
    import cv2  # noqa: F401  (ImportError -> fallback fase 1)
    import mediapipe as mp
    from mediapipe.tasks import python
    from mediapipe.tasks.python import vision
    det = vision.FaceDetector.create_from_options(vision.FaceDetectorOptions(
        base_options=python.BaseOptions(model_asset_path=str(det_model)),
        running_mode=vision.RunningMode.IMAGE, min_detection_confidence=DET_CONF))
    lm = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
        base_options=python.BaseOptions(model_asset_path=str(lm_model)),
        running_mode=vision.RunningMode.IMAGE, num_faces=1))
    return cv2, mp, det, lm


def _detect_tiled(cv2, mp, det, frame):
    h, w = frame.shape[:2]
    boxes = []
    ov = TILE_OVERLAP
    for gy in range(TILES):
        for gx in range(TILES):
            # Tile sedikit bertumpuk supaya wajah di garis tengah tidak terbelah.
            y0 = max(0, int(gy * h / TILES - gy * ov * h / TILES))
            x0 = max(0, int(gx * w / TILES - gx * ov * w / TILES))
            y1 = min(h, int((gy + 1) * h / TILES + (TILES - 1 - gy) * ov * h / TILES))
            x1 = min(w, int((gx + 1) * w / TILES + (TILES - 1 - gx) * ov * w / TILES))
            tile = frame[y0:y1, x0:x1]
            if tile.size == 0:
                continue
            tile = cv2.resize(tile, None, fx=TILE_SCALE, fy=TILE_SCALE)
            rgb = cv2.cvtColor(tile, cv2.COLOR_BGR2RGB)
            res = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
            for d in (res.detections or []):
                b = d.bounding_box
                boxes.append((b.origin_x / TILE_SCALE + x0,
                              b.origin_y / TILE_SCALE + y0,
                              b.width / TILE_SCALE, b.height / TILE_SCALE))
    return _dedupe(boxes)


def _mar_box(cv2, mp, lm, frame, box):
    h, w = frame.shape[:2]
    x, y, bw, bh = box
    cx, cy = x + bw / 2, y + bh / 2
    half = max(bw, bh) * 0.8
    x1, y1 = int(max(0, cx - half)), int(max(0, cy - half))
    x2, y2 = int(min(w, cx + half)), int(min(h, cy + half))
    if x2 - x1 < 16 or y2 - y1 < 16:
        return 0.0
    crop = cv2.resize(frame[y1:y2, x1:x2], (192, 192))
    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
    res = lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
    return _mar(res.face_landmarks[0]) if res.face_landmarks else 0.0


def detect_steps(video, start, end, width, height, detect_fps=DETECT_FPS):
    cv2, mp, det, lm = _load_models()
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    start_f, end_f = int(round(start * fps)), int(round(end * fps))
    interval = max(1, int(round(fps / detect_fps)))
    steps = []
    try:
        # Seek sekali di awal, lalu decode sequential (grab) — cap.set per step
        # sangat lambat di 60 fps 1080p (puluhan kali lebih lambat dari grab).
        cap.set(cv2.CAP_PROP_POS_FRAMES, start_f)
        idx = start_f
        while idx < end_f:
            if not cap.grab():
                break
            if (idx - start_f) % interval == 0:
                ret, frame = cap.retrieve()
                if not ret:
                    break
                faces = [{"box": b, "mar": _mar_box(cv2, mp, lm, frame, b)}
                         for b in _detect_tiled(cv2, mp, det, frame)]
                steps.append({"t": idx / fps, "faces": faces})  # idx absolut (start_f..end_f), jangan tambah start
            idx += 1
    finally:
        cap.release()
        for tool in (det, lm):
            try:
                tool.close()
            except Exception:
                pass
    return steps, interval / fps


def audio_rms(video, start, end, step_seconds):
    """RMS envelope per step via FFmpeg PCM f32le mono 16k."""
    if end <= start or step_seconds <= 0:
        return []
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{start:.3f}",
           "-t", f"{end - start:.3f}", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
           "-f", "f32le", "-"]
    try:
        done = subprocess.run(cmd, capture_output=True, check=True)
    except subprocess.CalledProcessError:
        return []  # video tanpa trek audio: deteksi wajah tetap jalan tanpa sinyal suara
    samples = np.frombuffer(done.stdout, np.float32)
    n = int(round(step_seconds * 16000))
    if n <= 0:
        return []
    return [float(np.sqrt(np.mean(chunk ** 2))) for chunk in
            (samples[i:i + n] for i in range(0, len(samples), n)) if len(chunk)]


def track(steps, width, max_age=12):
    """Id stabil per wajah; track yang hilang > max_age langkah dibuang agar ID tidak menumpuk."""
    tracks, out = [], []
    for st in steps:
        mapped, used = [], set()
        for i, tr in enumerate(tracks):
            tr["age"] = tr.get("age", 0) + 1
        for f in st["faces"]:
            box = f["box"]
            cx, cy = box[0] + box[2] / 2, box[1] + box[3] / 2
            fid, best = -1, 0.15 * width  # perpindahan cepat > 0.15*width = wajah baru
            for j, tr in enumerate(tracks):
                if j in used:
                    continue
                d = float(np.hypot(cx - tr["cx"], cy - tr["cy"]))
                if d < best:
                    fid, best = j, d
            if fid == -1:
                fid = len(tracks)
                tracks.append({"cx": cx, "cy": cy, "age": 0})
            else:
                used.add(fid)
                tracks[fid] = {"cx": cx, "cy": cy, "age": 0}
            mapped.append((fid, box, f["mar"]))
        out.append({"t": st["t"], "faces": mapped})
        alive = [i for i, tr in enumerate(tracks) if i in used or tr["age"] <= max_age]
        if len(alive) != len(tracks):
            remap = {old: new for new, old in enumerate(alive)}
            tracks = [tracks[i] for i in alive]
            for o in out:
                o["faces"] = [(remap[fid], b, m) for fid, b, m in o["faces"] if fid in remap]
    return out


def speaker_centers(steps, audio, step_s, width):
    """Target cx per langkah berdasarkan pembicara aktif.

    Satu wajah pun harus punya bukti bicara (variasi mulut + sinkron dengan suara);
    pendengar diam, voice-over, atau potret statis -> [] supaya plan_clip fallback Fase 1.
    """
    tracked = track(steps, width)
    n = len(tracked)
    ids = sorted({fid for s in tracked for fid, _, _ in s["faces"]})
    if not ids:
        return []
    out = []
    dummy = {"score_arr": np.ones(1), "grid_w": 1, "win": 1}

    mar_series = {fid: [None] * n for fid in ids}
    for i, s in enumerate(tracked):
        for fid, _b, mar in s["faces"]:
            mar_series[fid][i] = mar
    motion = {}
    for fid in ids:
        m, prev = [0.0] * n, None
        for i, v in enumerate(mar_series[fid]):
            if v is not None and prev is not None:
                m[i] = abs(v - prev)
            if v is not None:
                prev = v
        motion[fid] = m

    voiced = [True] * n
    has_audio = bool(audio)
    if audio:
        pos = [r for r in audio if r > 0]
        if pos:
            thr = float(np.median(pos)) * VOICE_FLOOR_FACTOR
            voiced = [i < len(audio) and audio[i] >= thr for i in range(n)]
    act_win = max(2, round(LIP_ACTIVITY_WINDOW_S / step_s))
    sync_win = max(3, round(AV_SYNC_WINDOW_S / step_s))

    def evidence(fid, i):
        lo = max(0, i - act_win + 1)
        vals = [v for v in mar_series[fid][lo:i + 1] if v is not None]
        activity = float(np.std(vals)) if len(vals) >= 2 else 0.0
        slo = max(0, i - sync_win + 1)
        coherence = (_pearson(motion[fid][slo:i + 1], audio[slo:i + 1])
                     if has_audio and i + 1 - slo >= 3 else (0.0 if has_audio else 0.0))
        return activity, coherence

    if len(ids) == 1:
        # Satu wajah bukan otomatis pembicara: butuh mulut bergerak dan — kalau ada
        # audio — cocok dengan suara. Tanpa bukti cukup -> [] (fallback Fase 1).
        if not has_audio:
            return []
        scores = []
        for i, s in enumerate(tracked):
            if not s["faces"]:
                continue
            activity, coherence = evidence(ids[0], i)
            scores.append(activity * coherence)
        moving = [i for i, s in enumerate(tracked)
                  if s["faces"] and evidence(ids[0], i)[0] >= LIP_ACTIVITY_MIN
                  and evidence(ids[0], i)[1] >= COHERENCE_MIN]
        if len(scores) < 3 or len(moving) < max(2, len(scores) // 4):
            return []
        if float(np.median(scores)) < LIP_ACTIVITY_MIN * COHERENCE_MIN:
            return []
        for i, s in enumerate(tracked):
            if not s["faces"]:
                if out:
                    out.append({**out[-1], "t": s["t"]})
                continue
            _, box, _ = s["faces"][0]
            out.append({"t": s["t"], "cx": int(box[0] + box[2] / 2),
                        "cy": int(box[1] + box[3] / 2 - box[3] * HEADROOM_FACTOR),
                        "speaker": 0, "score": 1.0, **dummy})
        return out

    active = None
    for i, s in enumerate(tracked):
        faces = {fid: b for fid, b, _ in s["faces"]}
        if not faces:
            if out:
                out.append({**out[-1], "t": s["t"]})
            continue
        ev = {fid: evidence(fid, i) for fid in faces}
        activity = {fid: ev[fid][0] for fid in faces}
        coherence = {fid: ev[fid][1] for fid in faces}
        eligible = [fid for fid in faces if activity[fid] >= LIP_ACTIVITY_MIN
                    and (not has_audio or coherence[fid] >= COHERENCE_MIN)]
        score = {fid: activity[fid] * coherence[fid] for fid in faces}
        if active is None or active not in faces:
            active = (max(eligible, key=lambda f: score[f]) if eligible
                      else max(faces, key=lambda f: faces[f][2] * faces[f][3]))
        elif voiced[i] and eligible:
            best = max(eligible, key=lambda f: score[f])
            if best != active and score[best] > score.get(active, 0.0) * SPEAKER_SWITCH_MARGIN:
                active = best
        box = faces[active]
        out.append({"t": s["t"], "cx": int(box[0] + box[2] / 2),
                    "cy": int(box[1] + box[3] / 2 - box[3] * HEADROOM_FACTOR),
                    "speaker": active, "score": float(score[active] + 1e-6), **dummy})
    return out


def plan_face(video, start, end, width, height, **kw):
    """Fase 2: crop plan wajah + speaker aktif. Return list segmen atau [] kalau tak ada wajah."""
    from auto_frame import MAX_SEGMENTS_PER_MIN, segments_from_centers
    steps, step_s = detect_steps(video, start, end, width, height,
                                 detect_fps=kw.get("detect_fps", DETECT_FPS))
    if not steps:
        return []
    audio = audio_rms(video, start, end, step_s)
    centers = speaker_centers(steps, audio, step_s, width)
    if not centers:
        return []
    kw.setdefault("require_switch_margin", False)
    kw.setdefault("window", step_s)
    crop_w = 2 * round(height * 9 / 32)
    segs = segments_from_centers(centers, start, end, width, height, crop_w, **kw)
    max_per_min = kw.get("max_segments_per_min", MAX_SEGMENTS_PER_MIN)
    duration_min = max(1e-6, (end - start) / 60.0)
    if len(segs) > max_per_min * duration_min + 1:
        # terlalu banyak lompatan untuk footage ini -> biar plan_clip fallback ke fase kolom
        return []
    return segs
