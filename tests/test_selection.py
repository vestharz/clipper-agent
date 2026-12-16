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
