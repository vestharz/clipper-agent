"""Fixture bersama: project sintetis kecil — tanpa model, tanpa jaringan."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"

FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))

needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg/ffprobe tidak tersedia")
def _filters():
    if not FFMPEG:
        return ""
    done = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True)
    return done.stdout or ""


needs_libass = pytest.mark.skipif(
    not re.search(r"^\s*\S+\s+subtitles\s", _filters(), re.M),
    reason="ffmpeg tanpa filter subtitles (libass)",
)


# 10 kata 0,4 dtk; "lima" sengaja berconfidence rendah untuk menguji tanda dengar.
WORDS = [{"word": w, "start": round(i * 0.4, 3), "end": round(i * 0.4 + 0.35, 3),
          "score": 0.42 if w == "lima" else 0.92}
         for i, w in enumerate("satu dua tiga empat lima enam tujuh delapan sembilan sepuluh".split())]

META = {"width": 1920, "height": 1080, "duration": 4.0, "fps": 30.0,
        "has_audio": True, "file": "source/video.mp4"}

# Klip 0,4-3,6 dtk: 8 kata, 2 cue. Ditulis persis seperti template project.
SELECTION = """## clip01
in: 00:00:00.400
out: 00:00:03.600
title: Uji Cue
crop: center
lang: id
translate: none
show_comment: no
"""


def write_selection(project, **over):
    """Tulis ulang selection.md dari nilai default + override."""
    values = {"in": "00:00:00.400", "out": "00:00:03.600", "title": "Uji Cue",
              "crop": "center", "lang": "id", "translate": "none", "show_comment": "no"}
    values.update(over)
    body = "\n".join(f"{k}: {v}" for k, v in values.items() if v is not None)
    (project / "selection.md").write_text(f"```text\n## clip01\n{body}\n```\n", encoding="utf-8")


@pytest.fixture
def project(tmp_path):
    """Project tanpa media: cukup untuk parse_selection + build_subs."""
    (tmp_path / "transcript").mkdir()
    (tmp_path / "transcript" / "words.json").write_text(
        json.dumps({"language": "id", "words": WORDS}, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "meta.json").write_text(json.dumps(META), encoding="utf-8")
    (tmp_path / "selection.md").write_text(SELECTION, encoding="utf-8")
    (tmp_path / "output").mkdir()
    return tmp_path


@pytest.fixture
def video_project(project):
    """Project + video 4 dtk 1920x1080 H.264/AAC hasil lavfi."""
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                    "-t", "4", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", str(project / "source" / "video.mp4")], check=True)
    return project


@pytest.fixture
def sample_mp4(tmp_path):
    """Sumber 1 dtk yang codec-nya sudah cocok dengan MP4 (jalur remux)."""
    path = tmp_path / "sample.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25",
                    "-f", "lavfi", "-i", "sine=frequency=440",
                    "-t", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(path)], check=True)
    return path


@pytest.fixture
def sample_mkv(tmp_path):
    """Sumber 1 dtk dengan audio PCM: tidak bisa di-copy ke MP4 (jalur transcode)."""
    path = tmp_path / "sample.mkv"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25",
                    "-f", "lavfi", "-i", "sine=frequency=440",
                    "-t", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le",
                    str(path)], check=True)
    return path
