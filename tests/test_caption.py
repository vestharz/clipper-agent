"""Caption: highlight per kata, penanda keterbacaan, dan margin yang bisa diatur."""
import json

import pytest

from build_subs import build
from common import build_cues
from conftest import WORDS, write_selection


def read(project, clip="clip01"):
    return (project / "captions" / f"{clip}.ass").read_text(encoding="utf-8")


def test_cues_keep_word_timings_relative_to_the_clip():
    cues = build_cues(WORDS, 0.4, 3.6, lang="id")

    assert cues[0]["words"][:2] == [{"word": "dua", "start": 0.0, "end": 0.35},
                                    {"word": "tiga", "start": 0.4, "end": 0.75}]


def test_ass_highlights_each_word_at_its_own_time(project):
    build(project, "clip01")

    ass = read(project)
    assert "{\\k40}dua" in ass
    assert "{\\k40}tiga" in ass
    assert ",Cap,," in ass


def test_translation_falls_back_to_plain_caption(project):
    """Terjemahan tidak punya timing per kata: jangan tebak, matikan highlight."""
    write_selection(project, translate="id")
    (project / "captions").mkdir()
    (project / "captions" / "clip01.translate.txt").write_text("hasil satu\nhasil dua\n", encoding="utf-8")

    build(project, "clip01")

    ass = read(project)
    assert "{\\k" not in ass
    assert "{\\c&H00FFFFFF&}hasil satu" in ass
    assert "{\\c&H00FFFFFF&}hasil dua" in ass


def test_highlight_can_be_turned_off(project):
    write_selection(project, highlight="off")

    build(project, "clip01")

    ass = read(project)
    assert "{\\k" not in ass
    assert "{\\c&H00FFFFFF&}dua tiga empat lima" in ass


def test_cap_margin_moves_the_caption_off_default(project):
    write_selection(project, highlight="off", cap_margin="670")

    build(project, "clip01")

    style = [line for line in read(project).splitlines() if line.startswith("Style: Cap,")]
    assert style[0].endswith(",2,60,60,670,1"), style[0]


def test_cap_margin_is_validated(project):
    write_selection(project, cap_margin="2000")

    with pytest.raises(ValueError, match="cap_margin"):
        build(project, "clip01")


def test_show_flags_cues_that_are_short_or_dense(project, capsys):
    dense = [{"word": w, "start": i * 0.15, "end": i * 0.15 + 0.14}
             for i, w in enumerate(["abcdefghij", "klmnopqrst", "uvwxyzabcd", "efghijklmn"])]
    (project / "transcript" / "words.json").write_text(
        json.dumps({"language": "id", "words": dense}), encoding="utf-8")
    write_selection(project, **{"in": "00:00:00.000", "out": "00:00:01.000"})

    build(project, "clip01", show=True)

    printed = capsys.readouterr().out
    assert "pendek" in printed
    assert "cps" in printed


def test_show_does_not_flag_comfortable_cues(project, capsys):
    build(project, "clip01", show=True)

    printed = capsys.readouterr().out
    assert "pendek" not in printed and "cps" not in printed
