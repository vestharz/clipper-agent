"""crop: split — webcam di atas, gameplay di bawah; webcam tidak boleh bocor ke panel game."""
import subprocess

import numpy as np
import pytest

import render_clip
from build_subs import build
from common import cover_crop, parse_selection, split_layout
from conftest import needs_libass, write_selection
from pick_layout import update_selection
from test_render import approve

META = {"width": 1920, "height": 1080, "duration": 4.0}


@pytest.mark.parametrize("box", [(0, 0, 481, 361), (481, 1, 1437, 1077), (3, 5, 333, 901), (1600, 700, 320, 380)])
def test_cover_crop_never_leaves_the_box(box):
    for height in (560, 620, 720, 1240, 1360):
        w, h, x, y = cover_crop(box, 1080, height)
        assert box[0] <= x and x + w <= box[0] + box[2] and box[1] <= y and y + h <= box[1] + box[3]
        assert abs(w / h - 1080 / height) < 0.03


@pytest.mark.parametrize("games", [1, 2])
def test_split_panels_fill_the_canvas(games):
    c = {"cam": "0,0,480,270", "game": "480,0,1440,1080", "start": 0.0, "end": 2.0, "in": "0"}
    if games == 2:
        c["game2"] = c["game"]
    layout = split_layout(c, META)
    assert sum(p["height"] for p in layout["panels"]) == 1920
    assert len(layout["panels"]) == games + 1 and all(p["height"] % 2 == 0 for p in layout["panels"])


def test_split_without_boxes_points_to_the_picker():
    with pytest.raises(ValueError, match="pilih-layout"):
        split_layout({"start": 0.0, "end": 1.0}, META)


def test_split_rejects_box_outside_video():
    with pytest.raises(ValueError, match="keluar"):
        split_layout({"cam": "1800,0,480,270", "game": "0,0,100,100", "start": 0.0, "end": 1.0}, META)


def test_picker_updates_only_its_own_block(tmp_path):
    path = tmp_path / "selection.md"
    path.write_bytes(b"intro\r\n```text\r\n## clip01\r\nin: 1\r\nout: 2\r\ncrop: center\r\ngame2: 1,1,50,50\r\n\r\n"
                     b"## clip02\r\nin: 3\r\nout: 4\r\ncrop: left\r\n```\r\n")

    update_selection(path, "clip01", {"crop": "split", "cam": "0,0,64,64", "game2": None})

    clips = parse_selection(path)
    assert clips["clip01"]["crop"] == "split" and clips["clip01"]["cam"] == "0,0,64,64"
    assert "game2" not in clips["clip01"] and clips["clip02"]["crop"] == "left"
    assert b"\r\n" in path.read_bytes()


@needs_libass
@pytest.mark.parametrize("extra", [{}, {"game2": "0,270,1920,810", "game2_in": "0.2", "label2": "DUA"}])
def test_split_render_keeps_webcam_out_of_game_panels(project, extra):
    # Sumber biru polos, "webcam" merah di pojok kiri atas.
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=c=0x0000ff:s=1920x1080:r=30,drawbox=720:0:480:270:red:fill",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "4",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(project / "source" / "video.mp4")], check=True)
    write_selection(project, crop="split", cam="720,0,480,270", game="0,270,1920,810", label="SATU", **extra)
    build(project, "clip01")
    approve(project)

    out = render_clip.render(project, "clip01", "x264")

    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", "1", "-i", str(out), "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    frame = np.frombuffer(raw, np.uint8).reshape(1920, 1080, 3).astype(int)
    red = (frame[..., 0] > 180) & (frame[..., 1] < 70) & (frame[..., 2] < 70)
    cam_h = 608  # 1080 x 270 / 480
    assert red[:cam_h - 90].mean() > 0.98, "panel atas harus berisi webcam"
    assert not red[cam_h + 4:].any(), "webcam bocor ke panel game"
