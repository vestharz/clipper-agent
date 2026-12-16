"""fetch_video: stderr penerjemah harus terlihat, dan ingest tidak selalu re-encode."""
import pytest

import fetch_video
from conftest import needs_ffmpeg
from helpers import packet_md5, streams


@needs_ffmpeg
def test_run_shows_the_real_error():
    """Sebelumnya yang tampil hanya 'returned non-zero exit status'."""
    with pytest.raises(SystemExit) as failed:
        fetch_video.run(["ffmpeg", "-hide_banner", "-thisflagdoesnotexist"])

    message = str(failed.value)
    assert "thisflagdoesnotexist" in message
    assert "ffmpeg" in message


@needs_ffmpeg
def test_normalize_copies_when_codec_fits(sample_mp4, tmp_path):
    """H.264/AAC di MP4 tidak perlu di-encode ulang: paket video tetap identik."""
    out = tmp_path / "video.mp4"

    assert fetch_video.normalize(sample_mp4, out) == "copy"
    assert packet_md5(out) == packet_md5(sample_mp4)


@needs_ffmpeg
def test_normalize_transcodes_only_when_container_rejects_codec(sample_mkv, tmp_path):
    """PCM tidak bisa masuk MP4: file di-transcode, audio menjadi AAC."""
    out = tmp_path / "video.mp4"

    assert fetch_video.normalize(sample_mkv, out) == "transcode"
    assert streams(out)["audio"]["codec_name"] == "aac"
