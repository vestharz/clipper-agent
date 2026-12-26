"""fetch_video: validasi URL (SSRF), batas sumber daya, timeout, dan --retry yang aman."""
import pytest

import fetch_video


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=abc",
    "http://example.com/video",
    "https://example.com:8443/a/b?c=d",
])
def test_validate_url_accepts_public_http_and_https(url, monkeypatch):
    monkeypatch.setattr(fetch_video, "_resolve", lambda host, port: ["93.184.216.34"])
    assert fetch_video.validate_url(url) == url


@pytest.mark.parametrize("url", [
    "",
    "bukan url",
    "ftp://example.com/v.mp4",
    "file:///C:/secret.mp4",
    "javascript:alert(1)",
    "http://localhost:8000/v.mp4",
    "http://127.0.0.1/v.mp4",
    "http://10.0.0.5/v.mp4",
    "http://192.168.1.20/v.mp4",
    "http://172.16.0.9/v.mp4",
    "http://169.254.169.254/latest/meta-data/",
    "http://[::1]/v.mp4",
    "http://0.0.0.0/v.mp4",
])
def test_validate_url_rejects_unsupported_or_internal_targets(url):
    with pytest.raises(ValueError):
        fetch_video.validate_url(url)


def test_validate_url_rejects_hostnames_resolving_to_private_addresses(monkeypatch):
    monkeypatch.setattr(fetch_video, "_resolve", lambda host, port: ["10.1.2.3"])
    with pytest.raises(ValueError, match="privat"):
        fetch_video.validate_url("https://rebind.example.com/v.mp4")


def test_validate_url_allows_hostnames_resolving_to_public_addresses(monkeypatch):
    monkeypatch.setattr(fetch_video, "_resolve", lambda host, port: ["93.184.216.34"])
    assert fetch_video.validate_url("https://public.example.com/v.mp4")


def test_limits_have_conservative_defaults():
    assert fetch_video.DEFAULT_TIMEOUT_S > 0
    assert fetch_video.MAX_FILESIZE < 4 * 1024 ** 3
    assert fetch_video.MAX_DURATION_S <= 4 * 3600


def test_metadata_limits_reject_oversized_or_overlong_media():
    huge = {"filesize_approx": fetch_video.MAX_FILESIZE + 1}
    with pytest.raises(ValueError, match="ukuran"):
        fetch_video.check_limits(huge)
    long_v = {"duration": fetch_video.MAX_DURATION_S + 1}
    with pytest.raises(ValueError, match="durasi"):
        fetch_video.check_limits(long_v)
    assert fetch_video.check_limits({"duration": 60, "filesize_approx": 1024}) is None


def test_limits_can_be_overridden():
    assert fetch_video.check_limits({"duration": 900}, max_duration_s=1200) is None
    with pytest.raises(ValueError, match="durasi"):
        fetch_video.check_limits({"duration": 900}, max_duration_s=600)


def test_retry_refuses_to_touch_video_and_meta(tmp_path):
    project = tmp_path
    (project / "selection.md").write_text("## clip01\nin: 0\nout: 1\n", encoding="utf-8")
    (project / "source" / "downloads").mkdir(parents=True)
    (project / "source" / "downloads" / "source.mp4").write_bytes(b"sisa")
    (project / "source" / "meta.json").write_text("{}", encoding="utf-8")

    with pytest.raises(SystemExit, match="Sumber sudah ada"):
        fetch_video.prepare_source(project, retry=True)
    assert (project / "source" / "meta.json").exists()
    assert (project / "source" / "downloads" / "source.mp4").exists()



def test_retry_clears_only_the_downloads_folder(tmp_path):
    project = tmp_path
    (project / "selection.md").write_text("## clip01\nin: 0\nout: 1\n", encoding="utf-8")
    downloads = project / "source" / "downloads"
    downloads.mkdir(parents=True)
    (downloads / "source.mp4").write_bytes(b"sisa")
    (project / "source" / "video.mp4").write_bytes(b"lama")

    with pytest.raises(SystemExit, match="Sumber sudah ada"):
        fetch_video.prepare_source(project, retry=True)
    assert downloads.exists() and (project / "source" / "video.mp4").exists()
    assert (project / "source" / "video.mp4").read_bytes() == b"lama"


def test_retry_workflow_removes_partial_downloads_and_allows_a_new_run(tmp_path):
    project = tmp_path
    (project / "selection.md").write_text("## clip01\nin: 0\nout: 1\n", encoding="utf-8")
    downloads = project / "source" / "downloads"
    downloads.mkdir(parents=True)
    (downloads / "source.part").write_bytes(b"sisa")

    fetch_video.prepare_source(project, retry=True)

    assert not downloads.exists() and not (project / "source" / "video.mp4").exists()
