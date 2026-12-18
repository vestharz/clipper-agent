"""fetch_video: stderr penerjemah harus terlihat, dan ingest tidak selalu re-encode."""
import subprocess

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


@needs_ffmpeg
def test_normalize_takes_the_default_audio_track(tmp_path):
    """Track pertama senyap, track kedua (default) bertone: audio hasil harus punya suara."""
    src = tmp_path / "dual.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25",
                    "-f", "lavfi", "-i", "anullsrc=channel_layout=mono:sample_rate=48000",
                    "-f", "lavfi", "-i", "sine=frequency=880",
                    "-t", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-map", "0:v", "-map", "1:a", "-map", "2:a",
                    "-disposition:a:0", "0", "-disposition:a:1", "default", str(src)],
                   check=True)
    out = tmp_path / "video.mp4"

    fetch_video.normalize(src, out)

    volume = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(out),
                             "-map", "0:a:0", "-af", "volumedetect", "-f", "null", "-"],
                            capture_output=True, text=True)
    mean = [line for line in volume.stderr.splitlines() if "mean_volume" in line]
    assert mean and float(mean[0].split("mean_volume:")[1].split()[0]) > -40


def test_pick_audio_prefers_the_default_disposition():
    loud = {"codec_type": "audio", "index": 1, "disposition": {"default": 0}}
    mark = {"codec_type": "audio", "index": 2, "disposition": {"default": 1}}

    assert fetch_video.pick_audio([{"codec_type": "video"}, loud, mark]) is mark
    assert fetch_video.pick_audio([loud, mark]) is mark
    assert fetch_video.pick_audio([loud]) is loud
    assert fetch_video.pick_audio([{"codec_type": "video"}]) is None


def test_download_prefers_h264_aac_for_a_remux(tmp_path):
    """Format pilihan harus H.264/AAC agar normalize() masuk jalur copy, bukan transcode."""
    cmd = fetch_video.download_cmd("https://example.invalid/v", tmp_path)

    assert cmd[0] == "yt-dlp"
    assert cmd[cmd.index("-S") + 1] == "res:1080,vcodec:h264,acodec:aac"
    assert cmd[-1] == "https://example.invalid/v"


def test_info_cmd_asks_for_one_json_document():
    cmd = fetch_video.info_cmd("https://example.invalid/v")

    assert cmd[0] == "yt-dlp" and "--print" not in cmd
    assert "--dump-single-json" in cmd and "--skip-download" in cmd and "--no-playlist" in cmd
    assert cmd[cmd.index("--js-runtimes") + 1] == "node"
    assert cmd[-1] == "https://example.invalid/v"


def test_video_info_blanks_missing_none_and_na():
    info = {"title": "Judul", "uploader": None, "license": "NA"}

    assert fetch_video.video_info(info) == {"title": "Judul", "uploader": "", "license": ""}
    assert fetch_video.video_info({}) == {"title": "", "uploader": "", "license": ""}
