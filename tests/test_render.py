"""render_clip: verifikasi output, glyph yang hilang, dan pipeline 9:16."""
import subprocess
import sys
from pathlib import Path

import pytest

import render_clip
from build_subs import build
from conftest import TOOLS, needs_ffmpeg, needs_libass
from helpers import probe


def approve(project, clip="clip01"):
    subprocess.run([sys.executable, str(TOOLS / "approve_cues.py"), str(project), clip, "--i-reviewed"],
                   check=True, capture_output=True, text=True)


@needs_ffmpeg
def test_verify_rejects_unreadable_file(tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"bukan video")

    with pytest.raises(SystemExit, match="verifikasi"):
        render_clip.verify(broken, 3.0)


@needs_ffmpeg
def test_verify_rejects_wrong_resolution(sample_mp4):
    with pytest.raises(SystemExit, match="resolusi"):
        render_clip.verify(sample_mp4, 1.0)


@needs_ffmpeg
def test_verify_rejects_picture_that_ends_early(tmp_path):
    """Audio penuh tapi gambar berhenti di tengah: klip seperti ini tidak boleh lolos."""
    path = tmp_path / "short.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=0.5",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=3.2",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True)

    with pytest.raises(SystemExit, match="gambar"):
        render_clip.verify(path, 3.2)


@needs_libass
def test_pipeline_renders_verified_9x16(video_project):
    build(video_project, "clip01")
    approve(video_project)

    out = render_clip.render(video_project, "clip01", "x264")

    info = probe(out)
    by_type = {stream["codec_type"]: stream for stream in info["streams"]}
    video, audio = by_type["video"], by_type["audio"]
    assert (video["width"], video["height"]) == (1080, 1920)
    assert video["codec_name"] == "h264" and audio["codec_name"] == "aac"
    assert abs(float(info["format"]["duration"]) - 3.2) < 0.25
    assert out.name == "clip01_9x16.mp4" and out.exists()


def test_render_stops_on_missing_glyph(project, monkeypatch):
    """Caption berglyph hilang akan tampil kosong; render harus berhenti, bukan diam."""
    build(project, "clip01")
    approve(project)

    class Done:
        returncode = 0
        stdout = ""
        stderr = "[Parsed_subtitles_0 @ 0] fontselect: failed to find any fallback with glyph 0x10FFFD for font: (Arial, 400, 0)\n"

    monkeypatch.setattr(render_clip.subprocess, "run", lambda *a, **k: Done())

    with pytest.raises(SystemExit, match="[Gg]lyph"):
        render_clip.render(project, "clip01", "x264")
    assert not (project / "output" / "clip01_9x16.mp4").exists()


def test_render_requires_approved_cues(project):
    build(project, "clip01")

    with pytest.raises(SystemExit, match="disetujui"):
        render_clip.render(project, "clip01", "x264")


def test_golden_ass(project):
    """Layout .ass terkunci: perubahan gaya/penempatan harus disengaja."""
    build(project, "clip01")

    got = (project / "captions" / "clip01.ass").read_text(encoding="utf-8")
    golden = (Path(__file__).parent / "golden" / "clip01.ass").read_text(encoding="utf-8")
    assert got == golden


def test_esc_filter_path_escapes_filtergraph_characters():
    # Escape dua level (nilai opsi lalu filtergraph), tanpa kutip pembungkus.
    got = render_clip.esc_filter_path(Path(r"D:\AI\clip,1;x[2]'s\clip01.ass"))

    assert got == r"D\\:/AI/clip\,1\;x\[2\]\\\'s/clip01.ass"
    assert render_clip.esc_filter_path(Path(r"D:\AI\clipper-caption-Hermes\projects\p\clip01.ass")) \
        == r"D\\:/AI/clipper-caption-Hermes/projects/p/clip01.ass"


@needs_libass
@pytest.mark.parametrize("folder_name",
                         ["proj, [1]; x", "Bob's", "a=b", "my dir", "O'Brien=a, b; [c]"])
def test_subtitles_filter_accepts_escaped_path(tmp_path, folder_name):
    """Path dengan koma/kurung siku/apostrof/spasi/`=` harus lolos parser filtergraph FFmpeg."""
    folder = tmp_path / folder_name
    folder.mkdir()
    ass = folder / "clip01.ass"
    ass.write_text("[Script Info]\nScriptType: v4.00+\n\n[V4+ Styles]\n"
                   "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
                   "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
                   "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
                   "Style: Cap,Arial,60,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,2,0,0,0,1\n\n"
                   "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                   "Dialogue: 0,0:00:00.00,0:00:01.00,Cap,,0,0,0,,halo\n", encoding="utf-8")
    out = tmp_path / "out.mp4"
    vf = f"scale=1080:1920,subtitles={render_clip.esc_filter_path(ass)}"
    done = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                           "-f", "lavfi", "-i", "color=c=black:s=1080x1920:d=1:r=25",
                           "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                           str(out)], capture_output=True, text=True)

    assert done.returncode == 0, done.stderr
    assert out.stat().st_size > 0


def test_next_output_path_versions_instead_of_overwriting(tmp_path):
    out = tmp_path / "output"
    out.mkdir()

    assert render_clip.next_output_path(out, "clip01") == out / "clip01_9x16.mp4"
    (out / "clip01_9x16.mp4").write_bytes(b"lama")
    assert render_clip.next_output_path(out, "clip01") == out / "clip01_9x16_v2.mp4"
    (out / "clip01_9x16_v2.mp4").write_bytes(b"lama")
    assert render_clip.next_output_path(out, "clip01") == out / "clip01_9x16_v3.mp4"


@needs_libass
def test_second_render_keeps_the_first_output_and_versions_the_new_one(video_project):
    build(video_project, "clip01")
    approve(video_project)
    first = render_clip.render(video_project, "clip01", "x264")
    original = first.read_bytes()

    second = render_clip.render(video_project, "clip01", "x264")

    assert first.name == "clip01_9x16.mp4" and second.name == "clip01_9x16_v2.mp4"
    assert first.read_bytes() == original
    assert second.exists() and second.stat().st_size > 0


@needs_libass
def test_overwrite_flag_replaces_the_existing_output(video_project):
    build(video_project, "clip01")
    approve(video_project)
    first = render_clip.render(video_project, "clip01", "x264")
    first.write_bytes(b"tanda lama")

    out = render_clip.render(video_project, "clip01", "x264", overwrite=True)

    assert out == first and out.read_bytes() != b"tanda lama" and out.stat().st_size > 0
    assert not (video_project / "output" / "clip01_9x16_v2.mp4").exists()


def test_temp_name_is_unique_per_render(project, monkeypatch):
    build(project, "clip01")
    approve(project)
    names = []
    real = render_clip.temp_path

    def spy(out):
        path = real(out)
        names.append(path)
        return path

    class Done:
        returncode = 1
        stdout = ""
        stderr = "boom"

    monkeypatch.setattr(render_clip, "temp_path", spy)
    monkeypatch.setattr(render_clip.subprocess, "run", lambda *a, **k: Done())
    for _ in range(2):
        with pytest.raises(SystemExit):
            render_clip.render(project, "clip01", "x264")
    assert len(set(names)) == 2 and all(n.name.startswith(".clip01_9x16") for n in names), names


def test_locked_destination_keeps_the_part_file_and_reports_it(project, monkeypatch):
    """Windows: file tujuan sedang dibuka player -> .part jangan dihapus, tapi dilaporkan."""
    build(project, "clip01")
    approve(project)
    out = project / "output" / "clip01_9x16.mp4"
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(b"output lama")
    monkeypatch.setattr(render_clip, "verify", lambda *a, **k: None)

    class Done:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(cmd, *a, **k):
        Path(cmd[-1]).write_bytes(b"hasil baru")
        return Done()

    monkeypatch.setattr(render_clip.subprocess, "run", fake_run)
    real_replace = Path.replace

    def locked(self, target):
        if Path(target) == out or Path(target).name == out.name:
            raise PermissionError("file sedang dibuka")
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", locked)
    with pytest.raises(SystemExit) as failed:
        render_clip.render(project, "clip01", "x264", overwrite=True)

    assert ".part" in str(failed.value)
    assert out.read_bytes() == b"output lama"
    parts = list((project / "output").glob("*.part.mp4"))
    assert parts and parts[0].exists(), parts
