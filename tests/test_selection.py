"""parse_selection: komentar inline, validasi nilai, dan pesan error yang jelas."""
import subprocess
import sys
from pathlib import Path

import pytest

from common import parse_selection

TOOLS = Path(__file__).resolve().parents[1] / "tools"
CORE = "## clip01\nin: 00:00:00.000\nout: 00:00:05.000\n"


def write(tmp_path, body):
    path = tmp_path / "selection.md"
    path.write_text(body, encoding="utf-8")
    return path


def test_inline_comment_after_enum_value_is_ignored(tmp_path):
    """Contoh di workflow/03 memakai komentar inline; itu tidak boleh merusak nilai."""
    path = write(tmp_path, CORE + "crop: center        # center | left | right | fit\n"
                                  "translate: none     # none | id | en\n")
    clip = parse_selection(path)["clip01"]
    assert clip["crop"] == "center"
    assert clip["translate"] == "none"


def test_hashtag_survives_in_title(tmp_path):
    """Judul milik user: hashtag bukan komentar."""
    path = write(tmp_path, CORE + "title: Trik ganti oli #shorts\n")
    assert parse_selection(path)["clip01"]["title"] == "Trik ganti oli #shorts"


def test_numeric_center_crop_still_parses(tmp_path):
    path = write(tmp_path, CORE + "crop: 960  # piksel pusat\n")
    assert parse_selection(path)["clip01"]["crop"] == "960"


def test_unknown_crop_names_allowed_values(tmp_path):
    with pytest.raises(ValueError, match="crop"):
        parse_selection(write(tmp_path, CORE + "crop: middle\n"))


def test_unknown_translate_names_allowed_values(tmp_path):
    with pytest.raises(ValueError, match="translate"):
        parse_selection(write(tmp_path, CORE + "translate: jp\n"))


def test_font_and_font_size_are_parsed(tmp_path):
    clip = parse_selection(write(tmp_path, CORE + "font: Noto Sans JP\nfont_size: 96\n"))["clip01"]
    assert clip["font"] == "Noto Sans JP"
    assert clip["font_size"] == 96


@pytest.mark.parametrize("bad", ["Arial, Bold", "Arial:1", "Arial{}", "x" * 65])
def test_font_rejects_unsafe_style_injection(tmp_path, bad):
    """Nilai font masuk ke baris Style: ASS, jadi koma/titik dua akan menambah field."""
    with pytest.raises(ValueError, match="font"):
        parse_selection(write(tmp_path, CORE + f"font: {bad}\n"))


@pytest.mark.parametrize("bad", ["besar", "0", "-5", "9999"])
def test_font_size_rejects_non_numeric_or_out_of_range(tmp_path, bad):
    with pytest.raises(ValueError, match="font_size"):
        parse_selection(write(tmp_path, CORE + f"font_size: {bad}\n"))


def test_garbage_font_size_in_a_built_ass_is_a_clean_error(project):
    """font_size divalidasi di parse_selection, jadi render_inputs tidak pernah melihat sampah."""
    from common import parse_selection
    (project / "selection.md").write_text(
        "## clip01\nin: 00:00:00.000\nout: 00:00:04.000\nfont_size: besar\n", encoding="utf-8")
    with pytest.raises(ValueError, match="font_size"):
        parse_selection(project / "selection.md")


def test_missing_out_names_the_clip(tmp_path):
    with pytest.raises(ValueError, match="clip07"):
        parse_selection(write(tmp_path, "## clip07\nin: 00:00:01.000\n"))


def test_out_before_in_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="out"):
        parse_selection(write(tmp_path, "## clip01\nin: 00:00:05.000\nout: 00:00:01.000\n"))


def test_unreadable_time_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="waktu"):
        parse_selection(write(tmp_path, "## clip01\nin: 00:00:xx\nout: 00:00:05.000\n"))


def test_validation_runs_under_optimized_python(tmp_path):
    """`python -O` membuang assert: validasi harus tetap menolak input salah."""
    path = write(tmp_path, "## clip07\nin: 00:00:01.000\n")
    code = ("import sys; sys.path.insert(0, %r); from common import parse_selection; "
            "parse_selection(%r)") % (str(TOOLS), str(path))
    done = subprocess.run([sys.executable, "-O", "-c", code], capture_output=True, text=True)
    assert done.returncode == 1, done.stderr
    assert "clip07" in done.stderr


@pytest.mark.parametrize("bad", ["../outside", "..\\outside", "/etc/passwd", "C:\\temp\\x", "C:x",
                                 "a/b", "a\\b", "", "clip 01", "clip.01", "clip;rm"])
def test_validate_clip_id_rejects_traversal_and_unsafe_names(bad):
    from common import validate_clip_id
    with pytest.raises(ValueError, match="clip_id"):
        validate_clip_id(bad)


@pytest.mark.parametrize("good", ["clip01", "clip_02-a", "A", "0"])
def test_validate_clip_id_accepts_safe_names(good):
    from common import validate_clip_id
    assert validate_clip_id(good) == good


@pytest.mark.parametrize("heading", ["../outside", "..\\outside", "/etc/passwd", "C:\\temp\\x", "a/b"])
def test_parse_selection_rejects_path_traversal_heading(tmp_path, heading):
    path = write(tmp_path, f"## {heading}\nin: 00:00:00.000\nout: 00:00:01.000\n")
    with pytest.raises(ValueError, match="clip_id"):
        parse_selection(path)


def test_safe_path_rejects_escape_from_project(tmp_path):
    from common import safe_path
    project = tmp_path / "project"
    project.mkdir()
    assert safe_path(project, "captions", "clip01.ass") == (project / "captions" / "clip01.ass").resolve()
    with pytest.raises(ValueError, match="di luar"):
        safe_path(project, "..", "outside.txt")
    with pytest.raises(ValueError, match="di luar"):
        safe_path(project, "C:/Windows/win.ini")


def test_render_rejects_meta_file_outside_the_project(project):
    import json
    import render_clip
    (project / "source" / "meta.json").write_text(json.dumps(
        {"width": 1920, "height": 1080, "duration": 4.0, "file": "../outside.mp4"}), encoding="utf-8")
    with pytest.raises(ValueError, match="di luar"):
        render_clip.render(project, "clip01", "x264")


def test_build_subs_rejects_traversal_clip_argument(project):
    from build_subs import build
    with pytest.raises(ValueError, match="clip_id"):
        build(project, "../clip01")


def test_approve_rejects_traversal_clip_argument(project):
    from approve_cues import fingerprint
    with pytest.raises(ValueError, match="clip_id"):
        fingerprint(project, "../clip01")
