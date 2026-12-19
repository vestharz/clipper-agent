"""auto_crop: pilih jendela crop 9:16 terbaik dari skor aktivitas kolom."""
import subprocess
import sys

import numpy as np
import pytest

import auto_crop
from conftest import TOOLS, needs_ffmpeg, needs_libass


def test_best_window_finds_the_busy_region():
    score = np.zeros(200)
    score[140:170] = 5.0

    left = auto_crop.best_window(score, 40)

    assert 130 <= left <= 140, left  # jendela 40 kolom menyentuh area sibuk 140-170


def test_best_window_of_flat_score_stays_near_the_middle():
    left = auto_crop.best_window(np.ones(200), 40)

    assert left == 80


def test_best_center_is_the_middle_when_crop_does_not_fit(tmp_path):
    """Sumber portrait: crop 9:16 lebih lebar dari video, jadi tidak ada yang bisa digeser."""
    assert auto_crop.best_center(tmp_path / "missing.mp4", 0, 5, 600, 1080) == 300


def test_best_center_without_duration_is_the_middle(tmp_path):
    assert auto_crop.best_center(tmp_path / "missing.mp4", 5, 5, 1920, 1080) == 960


@needs_ffmpeg
def test_best_center_follows_the_moving_side(tmp_path):
    """Area bergerak hanya di kanan frame: pusat crop harus ikut ke kanan."""
    video = tmp_path / "right.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=c=black:s=1920x1080:d=2:r=30",
                    "-f", "lavfi", "-i", "testsrc2=s=640x1080:d=2:r=30",
                    "-filter_complex", "[0][1]overlay=1280:0",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(video)],
                   check=True)

    center = auto_crop.best_center(video, 0, 2, 1920, 1080)

    assert 1200 <= center <= 1920 - 304, center


@needs_ffmpeg
def test_best_center_stays_inside_the_frame(tmp_path):
    video = tmp_path / "static.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc2=s=1920x1080:d=1:r=30",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(video)],
                   check=True)

    center = auto_crop.best_center(video, 0, 1, 1920, 1080)

    assert 304 <= center <= 1920 - 304


@needs_ffmpeg
def test_gray_frames_shrink_the_width(video_project):
    frames = auto_crop.gray_frames(video_project / "source" / "video.mp4", 0, 1)

    assert frames.shape[2] == auto_crop.SCALE_W
    assert 1 <= frames.shape[0] <= 5  # fps=3 selama 1 dtk, bukan 30 fps penuh


def test_parse_selection_accepts_auto(tmp_path):
    from common import parse_selection
    path = tmp_path / "selection.md"
    path.write_text("## clip01\nin: 00:00:00.000\nout: 00:00:05.000\ncrop: auto\n", encoding="utf-8")

    assert parse_selection(path)["clip01"]["crop"] == "auto"


def test_parse_selection_accepts_autoframe(tmp_path):
    from common import parse_selection
    path = tmp_path / "selection.md"
    path.write_text("## clip01\nin: 00:00:00.000\nout: 00:00:05.000\ncrop: autoframe\n",
                    encoding="utf-8")

    assert parse_selection(path)["clip01"]["crop"] == "autoframe"


def test_crop_spec_passes_manual_specs_through(tmp_path):
    from render_clip import crop_spec
    meta = {"width": 1920, "height": 1080}

    assert crop_spec({"crop": "left", "start": 0, "end": 1}, meta, tmp_path / "x.mp4") == "left"
    assert crop_spec({"crop": "960", "start": 0, "end": 1}, meta, tmp_path / "x.mp4") == "960"


@needs_ffmpeg
def test_crop_spec_resolves_auto_to_a_pixel_center(video_project):
    from render_clip import crop_spec
    meta = {"width": 1920, "height": 1080}

    spec = crop_spec({"crop": "auto", "start": 0, "end": 2},
                     meta, video_project / "source" / "video.mp4")

    assert 304 <= int(spec) <= 1920 - 304


@pytest.mark.parametrize("width,height", [(1920, 1080), (1080, 1920)])
def test_row_weights_peak_around_forty_percent(width, height):
    weights = auto_crop.row_weights(height)

    assert weights.argmax() == pytest.approx(0.4 * height, abs=2)
    assert weights.sum() > 0


@needs_ffmpeg
def test_autoframe_plan_returns_continuous_segments(tmp_path):
    """crop: autoframe -> segmen kontinu menutup [start, end], cx dalam batas 9:16."""
    import auto_frame
    score = np.zeros(200)
    score[140:170] = 5.0
    centers = [{"t": i * 0.5, "cx": 640 if i < 2 else 1280, "score": float(score.sum()),
                "score_arr": score, "grid_w": 200, "win": 40} for i in range(4)]
    segs = auto_frame.segments_from_centers(centers, 0.0, 2.0, 1920, 1080, 608)
    assert segs[0]["start"] == 0.0 and segs[-1]["end"] == 2.0
    for a, b in zip(segs, segs[1:]):
        assert a["end"] == b["start"]
    for s in segs:
        assert 304 <= s["cx"] <= 1920 - 304


@needs_libass
def test_render_autoframe_pipeline(video_project):
    """crop: autoframe end-to-end: plan columns (mediapipe absen), render 1080x1920, verify."""
    from build_subs import build
    from conftest import write_selection
    from helpers import probe, streams
    import render_clip
    write_selection(video_project, crop="autoframe")
    build(video_project, "clip01")
    subprocess.run([sys.executable, str(TOOLS / "approve_cues.py"), str(video_project),
                    "clip01", "--i-reviewed"], check=True, capture_output=True, text=True)
    out = render_clip.render(video_project, "clip01", "x264")
    info = probe(out)
    video = streams(out)["video"]
    assert (video["width"], video["height"]) == (1080, 1920)
    assert abs(float(info["format"]["duration"]) - 3.2) < 0.25
    assert (video_project / "crop_plan" / "clip01.json").exists()
