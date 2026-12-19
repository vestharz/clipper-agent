"""transcribe: resume yang aman, tulis atomik, dan import tanpa torch."""
import importlib.util
import json
import os
import sys
from pathlib import Path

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


def test_resume_reruns_when_the_range_changed(project, local_video):
    fake_transcript(project, local_video)

    assert transcribe.should_transcribe(project, "large-v3", "int8", None,
                                        start=10.0, end=20.0) is True
    words = words_file(project)
    data = json.loads(words.read_text(encoding="utf-8"))
    data["source"]["range"] = [10.0, 20.0]
    words.write_text(json.dumps(data), encoding="utf-8")
    assert transcribe.should_transcribe(project, "large-v3", "int8", None,
                                        start=10.0, end=20.0) is False
    assert transcribe.should_transcribe(project, "large-v3", "int8", None) is True


def test_norm_range_validation():
    assert transcribe._norm_range(None, None) is None
    with pytest.raises(ValueError):
        transcribe._norm_range(10, None)
    with pytest.raises(ValueError):
        transcribe._norm_range(10, 5)


def test_force_ignores_a_matching_transcript(project, local_video):
    fake_transcript(project, local_video)

    assert transcribe.should_transcribe(project, "large-v3", force=True) is True


def test_resume_without_transcript_runs(tmp_path):
    assert transcribe.should_transcribe(tmp_path, "large-v3") is True


def test_legacy_transcript_without_source_uses_mtime(project, local_video):
    path = words_file(project)
    path.write_text(json.dumps({"words": []}), encoding="utf-8")
    local_video.write_bytes(b"fixture video v2")

    older = local_video.stat().st_mtime - 100
    os.utime(path, (older, older))
    assert transcribe.should_transcribe(project, "large-v3") is True

    newer = local_video.stat().st_mtime + 100
    os.utime(path, (newer, newer))
    assert transcribe.should_transcribe(project, "large-v3") is False


@pytest.mark.parametrize("broken", ["null", "[]", "bukan json"])
def test_malformed_words_json_falls_back_to_mtime(project, local_video, broken):
    path = words_file(project)
    path.write_text(broken, encoding="utf-8")
    older = local_video.stat().st_mtime - 100
    os.utime(path, (older, older))

    assert transcribe.transcript_source(project) is None
    assert transcribe.should_transcribe(project, "large-v3") is True


def test_write_json_keeps_the_old_file_when_replace_fails(tmp_path, monkeypatch):
    target = tmp_path / "words.json"
    transcribe.write_json(target, {"a": 1})

    def boom(self, other):
        raise OSError("disk penuh")

    monkeypatch.setattr(Path, "replace", boom)
    with pytest.raises(OSError):
        transcribe.write_json(target, {"b": 2})

    assert json.loads(target.read_text(encoding="utf-8")) == {"a": 1}


@pytest.mark.skipif(importlib.util.find_spec("torch") is not None, reason="torch terpasang")
def test_help_works_without_torch(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["transcribe.py", "--help"])

    with pytest.raises(SystemExit) as stop:
        transcribe.main()

    assert stop.value.code == 0
    assert "--resume" in capsys.readouterr().out


def test_cache_dirs_defaults_to_the_workspace_cache(monkeypatch):
    """Probe/tool baru yang import common tidak boleh jatuh ke ~/.cache (duplikat 2,9 GB)."""
    for var in ("HF_HOME", "TORCH_HOME", "UV_CACHE_DIR"):
        monkeypatch.delenv(var, raising=False)

    transcribe.cache_dirs()

    assert os.environ["HF_HOME"].endswith(os.path.join("cache", "huggingface"))
    assert os.environ["TORCH_HOME"].endswith(os.path.join("cache", "torch"))
    assert os.environ["UV_CACHE_DIR"].endswith(os.path.join("cache", "uv"))


def test_cache_dirs_keeps_existing_env(monkeypatch):
    monkeypatch.setenv("HF_HOME", "D:/lain/hf")

    transcribe.cache_dirs()

    assert os.environ["HF_HOME"] == "D:/lain/hf"

def test_out_of_order_words_keep_raw_aligned_output(project, local_video, monkeypatch):
    """Hasil align GPU harus tersimpan sebelum words.json ditolak."""
    import types
    aligned = {"segments": [{"start": 0.0, "end": 1.2, "text": " dua satu",
                             "words": [{"word": "dua", "start": 0.8, "end": 1.0, "score": 0.9},
                                       {"word": "satu", "start": 0.1, "end": 0.4, "score": 0.9}]}]}
    fake_torch = types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: False))
    fake_whisperx = types.SimpleNamespace(
        load_audio=lambda path: [],
        load_model=lambda *a, **k: types.SimpleNamespace(transcribe=lambda *a, **k: {"language": "id", "segments": []}),
        load_align_model=lambda **k: (None, None),
        align=lambda *a, **k: aligned)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    monkeypatch.setitem(sys.modules, "whisperx", fake_whisperx)
    before = words_file(project).read_text(encoding="utf-8")

    with pytest.raises(SystemExit) as failed:
        transcribe.transcribe(project)

    raw = project / "transcript" / "raw_error.json"
    assert raw.exists() and "raw_error.json" in str(failed.value)
    assert json.loads(raw.read_text(encoding="utf-8")) == aligned
    assert words_file(project).read_text(encoding="utf-8") == before
