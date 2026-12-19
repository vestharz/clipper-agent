"""D5: validasi show_comment, durasi, crop_box/ass_file tanpa assert, autoframe plan kosong."""
import json

import pytest

from common import ass_file, crop_box, parse_fps, parse_selection
from conftest import write_selection

CORE = "## clip01\nin: 00:00:00.000\nout: 00:00:05.000\n"


@pytest.mark.parametrize("raw, expected", [
    ("yes", "yes"), ("YES", "yes"), ("true", "yes"), ("Ya", "yes"), ("y", "yes"), ("1", "yes"), ("on", "yes"),
    ("no", "no"), ("FALSE", "no"), ("tidak", "no"), ("n", "no"), ("0", "no"), ("off", "no"),
])
def test_show_comment_is_validated_and_normalized(tmp_path, raw, expected):
    path = tmp_path / "selection.md"
    path.write_text(CORE + f"show_comment: {raw}\n", encoding="utf-8")
    assert parse_selection(path)["clip01"]["show_comment"] == expected


def test_show_comment_rejects_unknown_values(tmp_path):
    path = tmp_path / "selection.md"
    path.write_text(CORE + "show_comment: mungkin\n", encoding="utf-8")
    with pytest.raises(ValueError, match="show_comment"):
        parse_selection(path)


def test_crop_box_and_ass_file_raise_value_error_instead_of_assert(monkeypatch):
    """Validasi harus tetap jalan di python -O (tanpa assert)."""
    with pytest.raises(ValueError):
        crop_box(0, 1080, "center")
    with pytest.raises(ValueError):
        ass_file([])


def test_parse_fps_handles_bad_values():
    assert parse_fps("30000/1001") == pytest.approx(29.97, abs=0.01)
    assert parse_fps("25") == 25.0
    assert parse_fps("0/0") == 0.0
    assert parse_fps("") == 0.0
    assert parse_fps("abc") == 0.0
    assert parse_fps(None) == 0.0


def test_build_subs_rejects_zero_meta_dimensions(project):
    from build_subs import build
    (project / "source" / "meta.json").write_text(json.dumps(
        {"width": 0, "height": 1080, "duration": 4.0, "file": "source/video.mp4"}), encoding="utf-8")
    with pytest.raises(ValueError, match="width"):
        build(project, "clip01")


def test_build_subs_rejects_clip_beyond_source_duration(project):
    from build_subs import build
    write_selection(project, **{"out": "00:00:09.000"})
    with pytest.raises(ValueError, match="durasi"):
        build(project, "clip01")


def test_cues_never_have_non_positive_duration():
    from common import build_cues
    words = [{"word": "satu", "start": 0.0, "end": 0.2}, {"word": "dua", "start": 0.2, "end": 0.2},
             {"word": "tiga", "start": 0.2, "end": 0.4}]
    cues = build_cues(words, 0.0, 0.4, lang="id", min_words=1)
    assert cues and all(c["end"] > c["start"] for c in cues), cues


def test_autoframe_plan_with_empty_plan_falls_back_to_static_center(project, monkeypatch):
    import render_clip
    meta = {"width": 1920, "height": 1080, "duration": 4.0, "file": "source/video.mp4"}
    (project / "source" / "video.mp4").write_bytes(b"x")
    monkeypatch.setattr("auto_frame.plan_clip", lambda *a, **k: ([], "center"))
    monkeypatch.setattr(render_clip, "best_center", lambda *a, **k: 777)
    segs, method, _out = render_clip.autoframe_plan(
        {"start": 0.4, "end": 3.6, "crop": "autoframe"}, meta, project / "source" / "video.mp4",
        project, "clip01")
    assert len(segs) == 1 and segs[0]["cx"] == 777 and segs[0]["start"] == 0.4 and segs[0]["end"] == 3.6
    assert segs[0].get("fallback") == "static-guard"


def test_autoframe_filter_drops_empty_segments():
    import render_clip
    from pathlib import Path
    segs = [{"start": 0.4, "end": 0.4, "cx": 960}, {"start": 0.4, "end": 2.0, "cx": 500},
            {"start": 2.0, "end": 3.6, "cx": 1200}, {"start": 3.6, "end": 3.6, "cx": 1200}]
    fc = render_clip.autoframe_filter(segs, 0.4, 3.6, 1920, 1080, 608, 1080, Path("c.ass"))
    assert "split=2" in fc and "concat=n=2" in fc
