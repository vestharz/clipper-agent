"""auto_frame_face: deteksi speaker tunggal, array audio/motion, tanpa audio, tiling overlap."""
import numpy as np
import pytest

import auto_frame_face as af


def _box(cx, cy=300.0, size=120.0):
    return (cx - size / 2, cy - size / 2, size, size)


def _steps(mar_fn, n=24, step=0.25, cx=800.0, cy=300.0, size=120.0):
    return [{"t": i * step, "faces": [{"box": _box(cx, cy, size), "mar": mar_fn(i)}]} for i in range(n)]


def test_pearson_truncates_mismatched_lengths():
    assert af._pearson([1, 2, 3, 4], [1, 2, 3]) == pytest.approx(1.0)
    assert af._pearson([1, 2], [1, 2, 3]) == 0.0


def test_single_moving_mouth_with_matching_audio_is_the_speaker():
    rng = np.random.default_rng(7)
    audio = list(np.round(0.05 + 0.9 * rng.random(24) ** 2, 3))
    mar = [0.1 + 0.15 * a for a in audio]
    steps = _steps(lambda i: mar[i])

    centers = af.speaker_centers(steps, audio, 0.25, 1920)

    assert centers and {c["speaker"] for c in centers} == {0}


def test_single_moving_mouth_without_matching_audio_is_rejected():
    """Mulut bergerak tapi suara tidak sinkron (mis. gerak wajah biasa) -> bukan speaker."""
    steps = _steps(lambda i: 0.1 + (0.12 if i > 12 else 0.0))
    audio = [0.5] * 24

    assert af.speaker_centers(steps, audio, 0.25, 1920) == []


def test_single_static_listener_or_voiceover_returns_no_speaker():
    """Wajah diam + suara (voice-over) atau potret statis: bukan speaker, biar fallback Fase 1."""
    still = _steps(lambda i: 0.1)
    moving_audio = [0.5] * 24
    voice_steps = _steps(lambda i: 0.1)

    assert af.speaker_centers(still, moving_audio, 0.25, 1920) == []
    silent = _steps(lambda i: 0.1 + (0.12 if i % 2 else 0.0))
    assert af.speaker_centers(voice_steps, [0.0] * 24, 0.25, 1920) == []
    assert af.speaker_centers(silent, [], 0.25, 1920) == []


def test_single_face_without_audio_still_returns_no_speaker():
    steps = _steps(lambda i: 0.1 + (0.12 if i % 2 else 0.0))
    assert af.speaker_centers(steps, [], 0.25, 1920) == []


def test_two_faces_still_ignores_a_single_listener():
    big = _box(1000, 200, 300)
    small = _box(200, 200, 150)
    steps = [{"t": i * 0.25, "faces": [{"box": big, "mar": 0.1},
                                       {"box": small, "mar": 0.1 + (0.12 if i % 2 else 0.0)}]}
             for i in range(24)]
    audio = [0.01 if i % 2 == 0 else 0.5 for i in range(24)]

    centers = af.speaker_centers(steps, audio, 0.25, 1920)

    assert centers and min(c["cx"] for c in centers[8:]) < 600


def test_audio_rms_without_audio_track_returns_empty(monkeypatch, tmp_path):
    video = tmp_path / "silent.mp4"
    video.write_bytes(b"x")

    def boom(*a, **k):
        raise af.subprocess.CalledProcessError(1, "ffmpeg")

    monkeypatch.setattr(af.subprocess, "run", boom)
    assert af.audio_rms(video, 0.0, 2.0, 0.25) == []


def test_detect_tiled_overlaps_tiles_so_centre_faces_are_not_cut():
    """Wajah di garis tengah 2x2 harus masuk setidaknya satu tile dengan margin."""
    calls = []

    class Det:
        def detect(self, image):
            calls.append(image)
            return type("R", (), {"detections": []})()

    class Mp:
        class ImageFormat:
            SRGB = 1

        @staticmethod
        def Image(**kwargs):
            return kwargs["data"]

    frame = np.zeros((100, 100, 3), np.uint8)
    cv2 = type("CV", (), {"COLOR_BGR2RGB": 1,
                          "cvtColor": staticmethod(lambda img, code: img),
                          "resize": staticmethod(lambda img, none, fx=1, fy=1: img)})
    af._detect_tiled(cv2, Mp, Det(), frame)

    # 2x2 tile dengan overlap: lebih dari 4 panggilan pada frame 100px
    assert len(calls) >= 4
    assert af.TILE_OVERLAP > 0


def test_track_drops_stale_ids_and_remembers_the_active_id():
    """ID lama yang hilang > TRACK_TTL tidak boleh menumpuk selamanya."""
    steps = [{"t": 0.0, "faces": [{"box": _box(100), "mar": 0.1}]},
             {"t": 0.25, "faces": [{"box": _box(1700), "mar": 0.1}]}]
    steps += [{"t": (i + 2) * 0.25, "faces": [{"box": _box(1700), "mar": 0.1}]} for i in range(30)]

    tracked = af.track(steps, 1920)

    last_ids = [fid for fid, _, _ in tracked[-1]["faces"]]
    assert len(last_ids) == 1 and len(set(last_ids)) == 1
    assert max(fid for s in tracked for fid, _, _ in s["faces"]) < 4
