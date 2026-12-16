"""transcribe: resume yang aman, tulis atomik, dan import tanpa torch."""
import importlib.util
import json
import sys

import pytest

import transcribe


def words_file(project):
    return project / "transcript" / "words.json"


@pytest.fixture
def local_video(project):
    path = project / "source" / "video.mp4"
    path.write_bytes(b"fixture video")
    return path


def fake_transcript(project, video, model="large-v3"):
    path = words_file(project)
    path.write_text(json.dumps({"model": model, "language": "id",
                                "words": [{"word": "uji", "start": 0.0, "end": 0.5}],
                                "segments": [{"id": 1, "start": 0.0, "end": 0.5, "text": "uji"}],
                                "source": {"sha256": transcribe.video_digest(video),
                                           "model": model, "compute": "int8", "language": None}}), encoding="utf-8")
    for name in ("lang.txt", "transcript.md"):
        (path.parent / name).write_text("uji", encoding="utf-8")
    return path


def test_digest_follows_the_video_content(project, local_video):
    same = project / "source" / "copy.mp4"
    same.write_bytes(local_video.read_bytes())
    assert transcribe.video_digest(local_video) == transcribe.video_digest(same)

    same.write_bytes(local_video.read_bytes() + b"0")
    assert transcribe.video_digest(local_video) != transcribe.video_digest(same)


def test_resume_skips_a_transcript_from_the_same_video_and_model(project, local_video):
    fake_transcript(project, local_video)

    assert transcribe.should_transcribe(project, "large-v3") is False


def test_resume_reruns_when_the_video_or_the_model_changed(project, local_video):
    fake_transcript(project, local_video)

    assert transcribe.should_transcribe(project, "large-v3-turbo") is True

    local_video.write_bytes(local_video.read_bytes() + b"0")
    assert transcribe.should_transcribe(project, "large-v3") is True


def test_resume_reruns_when_the_asr_options_changed(project, local_video):
    fake_transcript(project, local_video)

    assert transcribe.should_transcribe(project, "large-v3", "float16") is True
    assert transcribe.should_transcribe(project, "large-v3", "int8", "ja") is True
    assert transcribe.should_transcribe(project, "large-v3", "int8", None) is False


def test_force_ignores_a_matching_transcript(project, local_video):
    fake_transcript(project, local_video)

    assert transcribe.should_transcribe(project, "large-v3", force=True) is True


def test_resume_without_transcript_runs(project, local_video):
    assert transcribe.should_transcribe(project, "large-v3") is True


def test_write_json_leaves_no_partial_file(tmp_path):
    target = tmp_path / "words.json"
    transcribe.write_json(target, {"a": 1})
    transcribe.write_json(target, {"b": 2})

    assert json.loads(target.read_text(encoding="utf-8")) == {"b": 2}
    assert [p.name for p in tmp_path.iterdir()] == ["words.json"]


@pytest.mark.skipif(importlib.util.find_spec("torch") is not None, reason="torch terpasang")
def test_help_works_without_torch(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["transcribe.py", "--help"])

    with pytest.raises(SystemExit) as stop:
        transcribe.main()

    assert stop.value.code == 0
    assert "--resume" in capsys.readouterr().out