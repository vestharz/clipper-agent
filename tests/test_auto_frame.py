"""auto_frame: debounce/min_shot memakai dt nyata, merge berbobot durasi, fallback aman."""
import numpy as np
import pytest

import auto_frame


def _centers(n, cx_fn, step=0.5, width=1920):
    return [{"t": i * step, "cx": cx_fn(i), "score": 1.0, "score_arr": np.ones(10), "grid_w": 10, "win": 4,
             "left": 2} for i in range(n)]


def test_segments_use_real_step_dt_for_hold_and_min_shot():
    """dt diambil dari jarak nyata antar-center, bukan pembulatan hold_s/window."""
    centers = _centers(24, lambda i: 500 if i < 8 else 1400, step=1 / 3.0)
    segs = auto_frame.segments_from_centers(centers, 0.0, 8.0, 1920, 1080, 608,
                                            require_switch_margin=False,
                                            hold=1.0, min_shot=1.0, min_segment=0.5)
    assert len(segs) == 2, segs
    # switch terjadi setelah hold=3 langkah pada dt=1/3: t = (7+1+2)/3 = 10/3
    assert segs[0]["end"] == pytest.approx(10 / 3.0, abs=1e-3), segs
    assert segs[1]["cx"] == 1400 and segs[-1]["end"] == 8.0


def test_short_segment_merged_into_neighbour_keeps_duration_weighted_cx():
    """Segmen pendek yang dilebur tidak boleh mentah-mentah memakai cx segmen panjang."""
    centers = _centers(20, lambda i: 400 if i < 2 else 1400)
    segs = auto_frame.segments_from_centers(centers, 0.0, 10.0, 1920, 1080, 608,
                                            require_switch_margin=False,
                                            hold=0.5, min_shot=0.5, min_segment=2.0,
                                            near_tolerance=0.05)
    assert len(segs) == 1 and segs[0]["cx"] != 1400, segs


def test_smooth_centers_keeps_score_and_left_consistent_with_new_cx():
    centers = [{"t": i * 0.5, "cx": cx, "score": 1.0, "score_arr": np.arange(10, dtype=float),
                "grid_w": 10, "win": 4, "left": 0}
               for i, cx in enumerate([100, 100, 900, 100, 100])]
    smoothed = auto_frame._smooth_centers(centers, 3, width=1920)

    for c in smoothed:
        left = max(0, min(int(round(c["cx"] / 1920 * c["grid_w"]) - c["win"] / 2), c["grid_w"] - c["win"]))
        assert c["left"] == left, c
        assert c["score"] == pytest.approx(float(np.arange(10, dtype=float)[left:left + c["win"]].sum())), c


def test_plan_clip_falls_back_when_face_phase_raises_import_error(monkeypatch, tmp_path):
    import builtins
    real_import = builtins.__import__

    def no_face(name, *a, **k):
        if name == "auto_frame_face":
            raise ImportError("mediapipe absen")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_face)
    monkeypatch.setattr(auto_frame, "plan", lambda *a, **k: [{"start": 0.0, "end": 1.0, "cx": 700}])
    segs, method = auto_frame.plan_clip(tmp_path / "x.mp4", 0.0, 1.0, 1920, 1080)
    assert method == "columns" and segs[0]["cx"] == 700


def test_plan_clip_does_not_swallow_internal_bugs(monkeypatch, tmp_path):
    """TypeError/ValueError dari bug internal Fase 2 tidak boleh disembunyikan sebagai fallback."""
    import types
    import sys

    fake = types.ModuleType("auto_frame_face")

    fake.DETECT_FPS = 4

    def boom(*a, **k):
        raise TypeError("bug internal")

    fake.plan_face = boom
    monkeypatch.setitem(sys.modules, "auto_frame_face", fake)
    with pytest.raises(TypeError):
        auto_frame.plan_clip(tmp_path / "x.mp4", 0.0, 1.0, 1920, 1080)


def test_plan_clip_static_guard_does_not_redecode(monkeypatch, tmp_path):
    """Footage terlalu ramai: guard statis pakai cx tengah tanpa decode ulang lewat best_center."""
    import auto_crop
    monkeypatch.setattr(auto_crop, "gray_frames",
                        lambda *a, **k: pytest.fail("tidak boleh decode ulang"))
    monkeypatch.setattr(auto_frame, "window_centers",
                        lambda *a, **k: (_centers(6, lambda i: 300 if i % 2 else 1400, step=0.5), 608))
    monkeypatch.setattr(auto_frame, "segments_from_centers",
                        lambda *a, **k: [{"start": 0.0, "end": 1.0, "cx": 300 + i * 10} for i in range(40)])
    segs = auto_frame.plan(tmp_path / "x.mp4", 0.0, 1.0, 1920, 1080, max_segments_per_min=1)
    assert segs[0]["fallback"] == "static-guard" and segs[0]["cx"] == 960


def test_plan_face_receives_supported_options(monkeypatch, tmp_path):
    seen = {}
    import types
    import sys
    fake = types.ModuleType("auto_frame_face")
    fake.DETECT_FPS = 4
    fake.plan_face = lambda video, start, end, width, height, **kw: seen.update(kw) or [
        {"start": 0.0, "end": 1.0, "cx": 960}]
    monkeypatch.setitem(sys.modules, "auto_frame_face", fake)
    segs, method = auto_frame.plan_clip(tmp_path / "x.mp4", 0.0, 1.0, 1920, 1080,
                                        detect_fps=2, no_face=False)
    assert method == "face" and seen.get("detect_fps") == 2
