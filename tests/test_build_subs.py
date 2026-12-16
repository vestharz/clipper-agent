"""build_subs: terjemahan hanya dipakai saat selection memintanya."""
import pytest

from build_subs import build
from conftest import write_selection


def captions(project, clip="clip01"):
    return (project / "captions" / f"{clip}.ass").read_text(encoding="utf-8")


def test_translate_none_ignores_stale_file(project):
    """translate: none harus mengabaikan terjemahan lama, bukan mencampurnya ke caption."""
    (project / "captions").mkdir()
    (project / "captions" / "clip01.translate.txt").write_text("BARIS LAMA\nBARIS LAMA\n", encoding="utf-8")

    build(project, "clip01")

    ass = captions(project)
    assert "BARIS LAMA" not in ass
    assert "enam" in ass


def test_translate_requested_needs_its_file(project):
    write_selection(project, translate="id", lang="en")

    with pytest.raises(SystemExit, match="clip01.translate.txt"):
        build(project, "clip01")


def test_translate_line_count_must_match_cues(project):
    write_selection(project, translate="id")
    (project / "captions").mkdir()
    (project / "captions" / "clip01.translate.txt").write_text("satu baris saja\n", encoding="utf-8")

    with pytest.raises(SystemExit, match="baris"):
        build(project, "clip01")


def test_translation_replaces_text_only(project):
    write_selection(project, translate="id")
    (project / "captions").mkdir()
    (project / "captions" / "clip01.translate.txt").write_text(
        "translated first\ntranslated second\n", encoding="utf-8")

    build(project, "clip01")

    events = [line for line in captions(project).splitlines() if ",Cap,," in line]
    assert len(events) == 2
    assert events[0].endswith(",translated first")
    assert events[1].endswith(",translated second")
