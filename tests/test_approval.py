"""approve_cues / render_clip: approval hanya sah untuk input yang persis membangun .ass."""
import json

import pytest

import approve_cues
import render_clip
from build_subs import build
from conftest import write_selection


def approve(project, clip="clip01"):
    return approve_cues.approve(project, clip)


@pytest.fixture
def built(project):
    path = project / "source" / "video.mp4"
    path.write_bytes(b"video awal")
    build(project, "clip01")
    return project


def test_unchanged_inputs_approve_and_render_check_passes(built):
    approve(built)

    assert render_clip.approval_error(built, "clip01") is None


def test_title_changed_after_build_makes_approval_refuse(built):
    approve(built)
    write_selection(built, title="Judul Lain")

    with pytest.raises(SystemExit, match="build_subs.py"):
        approve(built)


def test_translation_changed_after_build_makes_approval_refuse(built):
    write_selection(built, translate="id")
    (built / "captions").mkdir(exist_ok=True)
    (built / "captions" / "clip01.translate.txt").write_text("satu\ndua\n", encoding="utf-8")
    build(built, "clip01")
    approve(built)
    (built / "captions" / "clip01.translate.txt").write_text("satu\ndua baru\n", encoding="utf-8")

    err = render_clip.approval_error(built, "clip01")
    assert err and "build_subs.py" in err, err


def test_words_json_changed_after_build_invalidates_the_approval(built):
    approve(built)
    words = json.loads((built / "transcript" / "words.json").read_text(encoding="utf-8"))
    words["words"][0]["score"] = 0.1
    (built / "transcript" / "words.json").write_text(json.dumps(words), encoding="utf-8")

    err = render_clip.approval_error(built, "clip01")
    assert err and "build_subs.py" in err, err


def test_video_changed_after_build_invalidates_the_approval(built):
    approve(built)
    (built / "source" / "video.mp4").write_bytes(b"video diganti")

    err = render_clip.approval_error(built, "clip01")
    assert err and "build_subs.py" in err, err


def test_hand_edited_ass_invalidates_the_approval(built):
    approve(built)
    ass = built / "captions" / "clip01.ass"
    text = ass.read_text(encoding="utf-8")
    assert "{Uji Cue" not in text and "Uji Cue" in text
    ass.write_text(text.replace("Uji Cue", "Uji X"), encoding="utf-8")

    err = render_clip.approval_error(built, "clip01")
    assert err and "build_subs.py" in err, err


def test_malformed_or_old_schema_approval_fails_closed(built):
    approve(built)
    approved = built / "captions" / "clip01.approved.json"

    approved.write_text("{bukan json", encoding="utf-8")
    assert render_clip.approval_error(built, "clip01") is not None

    approved.write_text(json.dumps({"clip": "clip01", "sha256": "abc"}), encoding="utf-8")
    assert render_clip.approval_error(built, "clip01") is not None


def test_fingerprint_is_deterministic_json_not_repr(built):
    first = approve_cues.fingerprint(built, "clip01")
    second = approve_cues.fingerprint(built, "clip01")

    assert first == second and len(first) == 64


def test_approve_names_unknown_clip_without_keyerror(project, capsys):
    build(project, "clip01")

    with pytest.raises(SystemExit, match="tidak ada di selection.md"):
        approve_cues.approve(project, "clip99")


def test_render_refuses_when_ass_no_longer_matches_inputs(built, monkeypatch):
    approve(built)
    write_selection(built, title="Judul Baru")
    monkeypatch.setattr(render_clip.subprocess, "run", lambda *a, **k: pytest.fail("FFmpeg tidak boleh jalan"))

    with pytest.raises(SystemExit, match="build_subs.py"):
        render_clip.render(built, "clip01", "x264")
