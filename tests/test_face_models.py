"""auto_frame_face: model MediaPipe tidak boleh diunduh diam-diam; integritas diverifikasi."""
import hashlib

import pytest

import auto_frame_face as af


def test_plan_face_never_downloads_when_model_is_missing(tmp_path, monkeypatch):
    """Model belum ada -> fallback Fase 1 tanpa akses jaringan."""
    monkeypatch.setattr(af, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(af, "_download", lambda *a, **k: pytest.fail("tidak boleh unduh diam-diam"))

    with pytest.raises(RuntimeError, match="install_faces.py"):
        af._load_models()


def test_explicit_install_downloads_with_checksum(tmp_path, monkeypatch):
    payload = b"model palsu"
    sha = hashlib.sha256(payload).hexdigest()
    monkeypatch.setattr(af, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(af, "FACE_MODELS", {"m.bin": ("https://contoh.invalid/m.bin", sha, len(payload))})
    monkeypatch.setattr(af, "_download", lambda url, dest, timeout: dest.write_bytes(payload) or len(payload))

    lines = af.install_faces()

    assert (tmp_path / "m.bin").read_bytes() == payload
    assert any("m.bin" in line for line in lines)


def test_checksum_mismatch_rejects_the_download(tmp_path, monkeypatch):
    monkeypatch.setattr(af, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(af, "FACE_MODELS", {"m.bin": ("https://contoh.invalid/m.bin", "0" * 64, 9)})
    monkeypatch.setattr(af, "_download", lambda url, dest, timeout: dest.write_bytes(b"isi salah") or 9)

    with pytest.raises(RuntimeError, match="checksum"):
        af.install_faces()
    assert not (tmp_path / "m.bin").exists()
    assert not list(tmp_path.glob("*.part"))


def test_interrupted_download_cleans_up_the_part_file(tmp_path, monkeypatch):
    monkeypatch.setattr(af, "MODELS_DIR", tmp_path)

    def broken(url, dest, timeout):
        dest.write_bytes(b"separuh")
        raise OSError("koneksi putus")

    monkeypatch.setattr(af, "_download", broken)
    with pytest.raises(RuntimeError, match="gagal mengunduh"):
        af.install_model("https://contoh.invalid/x.bin", "x.bin", timeout=5)
    assert not list(tmp_path.glob("*.part")) and not (tmp_path / "x.bin").exists()


def test_installed_model_with_wrong_hash_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(af, "MODELS_DIR", tmp_path)
    (tmp_path / "m.bin").write_bytes(b"salah")
    monkeypatch.setattr(af, "FACE_MODELS", {"m.bin": ("https://contoh.invalid/m.bin", "0" * 64, 9)})

    with pytest.raises(RuntimeError, match="checksum"):
        af.model_path("m.bin")
