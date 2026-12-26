"""Alur cepat: draf subtitle -> pilih klip -> WhisperX hanya pada klip -> rapikan in/out."""
import json
import subprocess
import sys
import types

import numpy as np
import pytest

import draft_transcript
import render_clip
import transcribe
import transcribe_clips
from build_subs import build
from common import parse_selection
from conftest import needs_ffmpeg

SUBS = {"events": [{"tStartMs": 0}, {"tStartMs": 1000, "dDurationMs": 5000, "segs": [{"utf8": "halo "}, {"utf8": "semua"}]},
                   {"tStartMs": 3000, "dDurationMs": 10, "aAppend": 1, "segs": [{"utf8": "\n"}]},
                   {"tStartMs": 3000, "dDurationMs": 4000, "segs": [{"utf8": "ini tes."}]},
                   {"tStartMs": 3725000, "dDurationMs": 2000, "segs": [{"utf8": "jam kedua"}]}]}


def test_draft_segments_are_ordered_and_grouped():
    segments = draft_transcript.group(draft_transcript.parse_json3(SUBS))

    assert [s[2] for s in segments] == ["halo semua ini tes.", "jam kedua"]
    assert draft_transcript.fmt(segments[1][0]) == "62:05.000"


def test_track_is_the_spoken_language_not_a_translation():
    auto = {"en": [], "ja-orig": [], "ja": []}
    assert draft_transcript.choose_track({"language": "ja", "automatic_captions": auto}) == ("ja-orig", True)
    assert draft_transcript.choose_track({"automatic_captions": auto}) == ("ja-orig", True)
    assert draft_transcript.choose_track({"language": "ko", "automatic_captions": {"en": []}}) is None
    assert draft_transcript.choose_track({"language": "en", "subtitles": {"en-US": []}}) == ("en-US", False)


def test_draft_writes_file_or_exits_3(tmp_path, monkeypatch):
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "meta.json").write_text('{"url": "https://youtu.be/x"}')
    info = {"language": "id", "automatic_captions": {"id-orig": []}}

    def fake_run(cmd, timeout=None):
        if "--dump-single-json" not in cmd:
            (tmp_path / "transcript" / "subs" / "sub.id-orig.json3").write_text(json.dumps(SUBS))
        return types.SimpleNamespace(stdout=json.dumps(info))

    monkeypatch.setattr(draft_transcript, "run", fake_run)
    draft_transcript.main([str(tmp_path), "--hotwords", "xQc, Opus"])
    assert "halo semua ini tes." in (tmp_path / "transcript" / "draft.md").read_text(encoding="utf-8")
    assert transcribe.read_hotwords(tmp_path) == "xQc, Opus"

    info.clear()
    with pytest.raises(SystemExit) as stop:
        draft_transcript.main([str(tmp_path)])
    assert stop.value.code == draft_transcript.NO_SUBS


def test_draft_marks_youtube_heatmap_peaks(tmp_path, monkeypatch):
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "meta.json").write_text('{"url": "https://youtu.be/h"}')
    cached = {
        "url": "https://youtu.be/h",
        "language": "id",
        "subtitles": {},
        "automatic_captions": {"id-orig": []},
        "heatmap": [
            {"start_time": 0.0, "end_time": 10.0, "value": 0.92},
            {"start_time": 3720.0, "end_time": 3730.0, "value": 0.40},
        ],
    }
    (tmp_path / "source" / "yt_subs.json").write_text(json.dumps(cached), encoding="utf-8")

    def fake_run(cmd, timeout=None):
        assert "--dump-single-json" not in cmd, "harus pakai cache yt_subs.json"
        (tmp_path / "transcript" / "subs" / "sub.id-orig.json3").write_text(json.dumps(SUBS))
        return types.SimpleNamespace(stdout="")

    monkeypatch.setattr(draft_transcript, "run", fake_run)
    draft_transcript.main([str(tmp_path)])
    text = (tmp_path / "transcript" / "draft.md").read_text(encoding="utf-8")
    assert "Most Replayed" in text
    assert "[🔥 0.92]" in text
    assert "0.40" not in text


def test_highlight_pop_emits_scale_transform_and_karaoke():
    from common import POP, ass_file

    cue = {"start": 0.0, "end": 1.2, "text": "halo dunia", "source_text": "halo dunia",
           "words": [{"word": "halo", "start": 0.0, "end": 0.5}, {"word": "dunia", "start": 0.5, "end": 1.2}]}
    ass = ass_file([cue], highlight="pop")
    assert POP in ass and r"{\k50}halo" in ass


def test_plan_reuses_old_windows_and_never_overlaps():
    clips = [{"start": 100.0, "end": 130.0}, {"start": 140.0, "end": 160.0}, {"start": 500.0, "end": 520.0}]
    keep, todo = transcribe_clips.plan([], clips, 3600)
    assert keep == [] and todo == [[92.0, 168.0], [492.0, 528.0]]
    keep, again = transcribe_clips.plan(todo, clips, 3600)
    assert keep == todo and again == []
    keep, more = transcribe_clips.plan(todo, clips + [{"start": 170.0, "end": 190.0}], 3600)
    assert keep == [[492.0, 528.0]] and more == [[92.0, 198.0]]


def test_snap_moves_to_sentence_edges_without_cutting_words():
    words = [{"word": w, "start": s, "end": e} for w, s, e in
             [("lalu", 9.0, 9.4), ("dia", 10.0, 10.4), ("bilang", 10.4, 11.0), ("apa", 12.0, 12.5), ("ya", 12.5, 13.0)]]
    segments = [{"start": 10.0, "end": 12.5}]
    start, end = transcribe_clips.snap(10.7, 12.2, words, segments)
    assert 9.4 <= start <= 10.0 and end == 12.5


def fake_whisperx(monkeypatch, calls):
    """Satu kalimat 3 kata tiap 4 detik audio; waktu relatif terhadap potongan yang diberikan."""
    def segments(audio):
        return [{"start": t + 0.5, "end": t + 2.3, "text": "satu dua tiga."} for t in range(0, len(audio) // 16000 - 3, 4)]

    class Model:
        def transcribe(self, audio, batch_size=None, language=None):
            calls.append(round(len(audio) / 16000, 1))
            return {"language": language or "id", "segments": segments(audio)}

    def align(segs, *_args, **_kwargs):
        return {"segments": [{**s, "words": [{"word": w, "start": s["start"] + i * 0.6, "end": s["start"] + i * 0.6 + 0.5,
                                              "score": 0.9} for i, w in enumerate(["satu", "dua", "tiga."])]}
                             for s in segs]}

    module = types.SimpleNamespace(load_audio=lambda _p: np.zeros(60 * 16000, np.float32),
                                   load_model=lambda *a, **k: Model(),
                                   load_align_model=lambda **k: (None, None), align=align)
    monkeypatch.setitem(sys.modules, "whisperx", module)
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: True)))


@needs_ffmpeg
def test_clips_only_transcription_builds_and_renders(tmp_path, monkeypatch):
    for name in ("source", "transcript", "output"):
        (tmp_path / name).mkdir()
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30",
                    "-f", "lavfi", "-i", "sine", "-t", "60", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(tmp_path / "source" / "video.mp4")], check=True)
    meta = {"width": 640, "height": 360, "duration": 60.0, "file": "source/video.mp4"}
    (tmp_path / "source" / "meta.json").write_text(json.dumps(meta))
    block = "## {}\nin: {}\nout: {}\ntitle: Tes\n"
    selection = tmp_path / "selection.md"
    selection.write_text(block.format("clip01", "21.2", "26.0"), encoding="utf-8")
    calls = []
    fake_whisperx(monkeypatch, calls)

    transcribe_clips.main([str(tmp_path)])

    first = parse_selection(selection)["clip01"]
    data = json.loads((tmp_path / "transcript" / "words.json").read_text(encoding="utf-8"))
    assert calls == [20.8], "hanya jendela klip (+8 dtk), bukan 60 dtk penuh"
    assert data["words"][0]["start"] == pytest.approx(13.7), "waktu harus absolut terhadap video"
    assert (first["start"], first["end"]) != (21.2, 26.0)
    build(tmp_path, "clip01")  # gagal bila in/out memotong kata

    transcribe_clips.main([str(tmp_path)])
    assert calls == [20.8], "tidak boleh transkrip ulang"

    with selection.open("a", encoding="utf-8") as handle:
        handle.write(block.format("clip02", "45", "50"))
    transcribe_clips.main([str(tmp_path)])
    assert len(calls) == 2, "hanya jendela klip baru"
    assert parse_selection(selection)["clip01"] == first
    build(tmp_path, "clip01")
    build(tmp_path, "clip02")

    subprocess.run([sys.executable, str(transcribe_clips.Path(__file__).parents[1] / "tools" / "approve_cues.py"),
                    str(tmp_path), "clip01", "--i-reviewed"], check=True)
    out = render_clip.render(tmp_path, "clip01", render_clip.pick_encoder("auto"))
    assert out.exists()
