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
    assert events[0].endswith("translated first")
    assert events[1].endswith("translated second")


def test_low_confidence_word_touching_the_next_cue_edge_is_flagged_once(project, capsys):
    """Kata yang selesai tepat di awal cue berikutnya hanya ditandai di cue pemiliknya."""
    import json
    from conftest import write_selection
    words = [{"word": w, "start": round(i * 0.4, 3), "end": round(i * 0.4 + 0.4, 3),
              "score": 0.3 if w == "tiga." else 0.9}
             for i, w in enumerate("satu dua tiga. empat lima enam.".split())]
    (project / "transcript" / "words.json").write_text(json.dumps({"language": "id", "words": words}),
                                                       encoding="utf-8")
    write_selection(project, **{"in": "00:00:00.000", "out": "00:00:02.400"})

    build(project, "clip01", show=True)

    flags = [line for line in capsys.readouterr().out.splitlines() if "dengarkan:" in line]
    assert len(flags) == 1 and "tiga." in flags[0]
