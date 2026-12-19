"""auto_frame_face: regresi logika pemilihan speaker (skor MAR, bukan luas wajah)."""
import numpy as np
import pytest

import auto_frame_face as af


def _step(t, faces):
    """faces: list of (fid, box, mar) — butuh struktur mentah {box, mar}."""
    return {"t": t, "faces": faces}


def _raw_faces(boxes_mars):
    return {"t": 0.0, "faces": [{"box": b, "mar": m} for b, m in boxes_mars]}


def test_speaker_switch_prefers_higher_mar_activity_not_biggest_face(monkeypatch):
    """Wajah kecil yang mulutnya bergerak (bicara) harus menang dari wajah besar yang diam."""
    width = 1920
    box_big = (1000.0, 200.0, 300.0, 300.0)   # area 90.000, diam
    box_small = (200.0, 200.0, 150.0, 150.0)  # area 22.500, bicara (MAR berosilasi)
    steps = []
    for i in range(24):
        t = i * 0.25
        mar_big = 0.10 + 0.001 * (i % 2)          # nyaris tak bergerak
        mar_small = 0.10 + (0.12 if i % 2 else 0.0)  # buka-tutup mulut
        faces = [{"box": box_big, "mar": mar_big},
                 {"box": box_small, "mar": mar_small}]
        # urutan acak: besar dulu, kecil belakang
        steps.append({"t": t, "faces": faces})

    # suara keras saat wajah kecil bicara (i ganjil)
    audio = [0.01 if i % 2 == 0 else 0.5 for i in range(24)]
    centers = af.speaker_centers(steps, audio, 0.25, width)
    assert centers, "centers kosong"
    # target cx harus mengarah ke wajah kecil (x ~ 275) setelah aktif
    late = [c["cx"] for c in centers[8:]]
    assert min(late) < 600, f"cx tidak mengikuti wajah kecil yang bicara: {late}"


def test_detect_steps_uses_sequential_decode(monkeypatch, tmp_path):
    """detect_steps tidak boleh seek per step (cap.set per sampling) — lambat di 60 fps."""
    import auto_frame_face as af2

    called = {"set": 0, "read": 0, "grab": 0}

    class FakeCap:
        def __init__(self):
            self.pos = 0

        def get(self, prop):
            return 60.0 if prop == FakeCv2.CAP_PROP_FPS else 0

        def set(self, prop, val):
            called["set"] += 1
            self.pos = int(val)

        def read(self):
            called["read"] += 1
            return True, np.zeros((64, 64, 3), np.uint8)

        def grab(self):
            called["grab"] += 1
            self.pos += 1
            return True

        def retrieve(self):
            return True, np.zeros((64, 64, 3), np.uint8)

        def release(self):
            pass

    class FakeCv2:
        CAP_PROP_FPS = 0
        CAP_PROP_POS_FRAMES = 1
        COLOR_BGR2RGB = 2
        VideoCapture = lambda p: FakeCap()

    monkeypatch.setattr(af2, "_load_models", lambda: (FakeCv2, None, None, None))
    monkeypatch.setattr(af2, "_detect_tiled", lambda cv2, mp, det, frame: [])
    monkeypatch.setattr(af2, "cv2", FakeCv2, raising=False)
    # detect_steps memakai cv2 dari _load_models; _mar_box dipanggil hanya jika ada box
    steps, _ = af2.detect_steps("x.mp4", 0.0, 10.0, 64, 64, detect_fps=4)
    assert len(steps) == 40, len(steps)
    assert called["set"] <= 1, f"seek per step masih terjadi: {called['set']}"


def test_detect_steps_times_are_absolute_not_double_counted(monkeypatch):
    """Klip yang mulai di tengah video: t harus absolut (start..end), bukan start + idx/fps."""
    import auto_frame_face as af2

    class FakeCap:
        def __init__(self):
            self.pos = 0

        def get(self, prop):
            return 60.0

        def set(self, prop, val):
            self.pos = int(val)

        def grab(self):
            self.pos += 1
            return True

        def retrieve(self):
            return True, np.zeros((64, 64, 3), np.uint8)

        def release(self):
            pass

    class FakeCv2:
        CAP_PROP_FPS = 0
        CAP_PROP_POS_FRAMES = 1
        VideoCapture = lambda p: FakeCap()

    monkeypatch.setattr(af2, "_load_models", lambda: (FakeCv2, None, None, None))
    monkeypatch.setattr(af2, "_detect_tiled", lambda cv2, mp, det, frame: [])

    steps, step_s = af2.detect_steps("x.mp4", 5.0, 6.0, 64, 64, detect_fps=4)

    assert len(steps) == 4, steps
    assert steps[0]["t"] == pytest.approx(5.0, abs=1 / 60)
    assert steps[-1]["t"] == pytest.approx(5.75, abs=step_s)
    assert all(5.0 <= s["t"] < 6.0 for s in steps), [s["t"] for s in steps]
