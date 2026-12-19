"""Caption: highlight per kata, penanda keterbacaan, dan margin yang bisa diatur."""
import json
import re

import pytest

from build_subs import build
from common import build_cues
from conftest import WORDS, write_selection


def read(project, clip="clip01"):
    return (project / "captions" / f"{clip}.ass").read_text(encoding="utf-8")


def plain(line):
    """Isi caption tanpa tag ASS — yang seharusnya sama dengan teks yang disetujui."""
    return re.sub(r"\{[^}]*\}", "", line.split(",", 9)[9])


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


def test_chinese_caption_matches_the_approved_text(project):
    """Bahasa tanpa spasi: tag \\k tidak boleh mengubah teks yang disetujui."""
    words = [{"word": w, "start": i * 0.4, "end": i * 0.4 + 0.35, "score": 0.9}
             for i, w in enumerate("我们要学习中文")]
    (project / "transcript" / "words.json").write_text(json.dumps({"language": "zh", "words": words}),
                                                       encoding="utf-8")
    write_selection(project, lang="zh", **{"out": "00:00:03.600"})

    cues = build_cues(words, 0.4, 3.6, lang="zh")
    build(project, "clip01")

    captions = [line for line in read(project).splitlines() if ",Cap,," in line]
    assert len(captions) == len(cues)
    assert cues[0]["text"] == "".join(w["word"] for w in cues[0]["words"])
    assert [plain(line) for line in captions] == [cue["text"] for cue in cues]


def test_japanese_cues_keep_word_timings_for_highlight(project):
    words = [{"word": w, "start": round(i * 0.4, 3), "end": round(i * 0.4 + 0.35, 3), "score": 0.9}
             for i, w in enumerate("今日はいい天気ですね")]
    (project / "transcript" / "words.json").write_text(json.dumps({"language": "ja", "words": words}),
                                                       encoding="utf-8")
    write_selection(project, lang="ja", **{"in": "00:00:00.000", "out": "00:00:04.000"})

    cues = build_cues(words, 0.0, 4.0, lang="ja")
    assert all(cue["words"] for cue in cues)
    assert "".join(w["word"] for c in cues for w in c["words"]) == "".join(w["word"] for w in words)

    build(project, "clip01")

    captions = [line for line in read(project).splitlines() if ",Cap,," in line]
    assert all("{\\k" in line for line in captions)
    assert [plain(line) for line in captions] == [cue["text"] for cue in cues]


def test_cap_margin_that_would_cover_the_title_is_rejected(project):
    """cap_margin terlalu besar menabrak judul hook; nilai itu harus ditolak."""
    write_selection(project, cap_margin="901")

    with pytest.raises(ValueError, match="cap_margin"):
        build(project, "clip01")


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


def test_ass_text_normalizes_carriage_returns_to_one_line_break():
    from common import ass_text
    assert ass_text("baris satu\r\nbaris dua\rbaris tiga") == "baris satu\\Nbaris dua\\Nbaris tiga"
