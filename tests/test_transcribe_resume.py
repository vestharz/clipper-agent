"""transcribe: fingerprint resume menyertakan beam/batch; ASR mentah tersimpan sebelum align."""
import json
import sys
import types

import pytest

import transcribe


@pytest.fixture
def project_with_video(project):
    path = project / "source" / "video.mp4"
    path.write_bytes(b"video")
    return project


def write_source(project, video, **over):
    data = {"model": "large-v3", "language": "id", "words": [{"word": "uji", "start": 0.0, "end": 0.5}],
            "segments": [], "source": {"sha256": transcribe.video_digest(video), "model": "large-v3",
                                       "compute": "int8", "language": None, "beam_size": 1, "batch_size": 8,
                                       **over}}
    (project / "transcript" / "words.json").write_text(json.dumps(data), encoding="utf-8")


def test_resume_reruns_when_beam_or_batch_changed(project_with_video):
    project = project_with_video
    write_source(project, project / "source" / "video.mp4")

    assert transcribe.should_transcribe(project, "large-v3") is False
    assert transcribe.should_transcribe(project, "large-v3", beam_size=5) is True
    assert transcribe.should_transcribe(project, "large-v3", batch_size=16) is True


def test_legacy_source_without_beam_treats_greedy_default_as_match(project_with_video):
    project = project_with_video
    write_source(project, project / "source" / "video.mp4")
    data = json.loads((project / "transcript" / "words.json").read_text(encoding="utf-8"))
    data["source"].pop("beam_size")
    data["source"].pop("batch_size")
    (project / "transcript" / "words.json").write_text(json.dumps(data), encoding="utf-8")

    assert transcribe.should_transcribe(project, "large-v3", beam_size=1, batch_size=8) is False
    assert transcribe.should_transcribe(project, "large-v3", beam_size=5) is True


def test_norm_range_rejects_non_finite_and_negative_values():
    with pytest.raises(ValueError):
        transcribe._norm_range(-1, 5)
    with pytest.raises(ValueError):
        transcribe._norm_range(0, float("inf"))
    with pytest.raises(ValueError):
        transcribe._norm_range(float("nan"), 5)


def test_validate_options():
    transcribe._validate_options(1, 1)
    with pytest.raises(ValueError, match="batch"):
        transcribe._validate_options(0, 1)
    with pytest.raises(ValueError, match="beam"):
        transcribe._validate_options(1, 0)


def _fake_whisperx():
    return types.SimpleNamespace(
        load_audio=lambda path: [0.0] * 16000 * 5,
        load_model=lambda *a, **k: types.SimpleNamespace(
            transcribe=lambda *a, **k: {"language": "fr", "segments": [{"start": 0, "end": 1, "text": "bonjour"}]}),
        load_align_model=lambda **k: (_ for _ in ()).throw(RuntimeError("model alignment tidak ada")),
        align=lambda *a, **k: {"segments": []})


def test_failed_alignment_keeps_asr_raw_and_names_language(project_with_video, monkeypatch, capsys):
    project = project_with_video
    monkeypatch.setitem(sys.modules, "torch",
                        types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: False)))
    monkeypatch.setitem(sys.modules, "whisperx", _fake_whisperx())
    before = (project / "transcript" / "words.json").read_bytes()

    with pytest.raises(SystemExit) as failed:
        transcribe.transcribe(project)

    raw = project / "transcript" / "asr_raw.json"
    assert raw.exists()
    data = json.loads(raw.read_text(encoding="utf-8"))
    assert data["language"] == "fr" and data["segments"][0]["text"] == "bonjour"
    message = str(failed.value)
    assert "fr" in message and "asr_raw.json" in message and "--language" in message
    assert (project / "transcript" / "words.json").read_bytes() == before
    assert "fr" in capsys.readouterr().err


def test_audio_window_rejects_start_past_the_end():
    with pytest.raises(ValueError, match="durasi audio"):
        transcribe.slice_audio([0.0] * 16000, 5.0, 6.0)


def test_audio_window_rejects_an_empty_slice():
    with pytest.raises(ValueError, match="kosong"):
        transcribe.slice_audio([0.0] * 32000, 1.0, 1.0 + 1e-9)


def test_audio_window_returns_the_requested_slice():
    audio = list(range(160))
    assert transcribe.slice_audio(audio, 0.0, 0.005) == audio[0:80]
    assert transcribe.slice_audio(audio, 0.005, 0.010) == audio[80:160]


def test_transcribe_surfaces_a_clear_window_error(project_with_video, monkeypatch):
    project = project_with_video
    monkeypatch.setitem(sys.modules, "torch",
                        types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: False)))
    monkeypatch.setitem(sys.modules, "whisperx", _fake_whisperx())

    with pytest.raises(SystemExit, match="durasi audio"):
        transcribe.transcribe(project, start=10.0, end=12.0)
