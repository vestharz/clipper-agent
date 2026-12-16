"""Unduh video dari link ke <project>/source dan catat metadata + kredit."""
import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, encoding="utf-8", **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project", type=Path)
    ap.add_argument("url")
    a = ap.parse_args()

    project = a.project.resolve()
    if not (project / "selection.md").exists():
        sys.exit(f"bukan folder project: {project}")
    source = project / "source"
    source.mkdir(parents=True, exist_ok=True)
    video = source / "video.mp4"
    downloads = source / "downloads"
    if video.exists() or (source / "meta.json").exists() or (downloads.exists() and any(downloads.iterdir())):
        sys.exit(f"Sumber sudah ada di {source}. Hapus manual jika memang mau mulai ulang.")

    info = run(["yt-dlp", "--js-runtimes", "node", "--no-playlist", "--skip-download",
                "--print", "TITLE:%(title)s", "--print", "UPLOADER:%(uploader)s",
                "--print", "LICENSE:%(license)s", a.url]).stdout.splitlines()
    fields = dict(line.split(":", 1) for line in info if ":" in line)
    downloads.mkdir(exist_ok=True)
    run(["yt-dlp", "--js-runtimes", "node", "--no-playlist",
         "-f", "bv*[height<=1080]+ba/b[height<=1080]",
         "-o", str(downloads / "source.%(ext)s"), a.url])
    candidates = [p for p in downloads.iterdir() if p.is_file() and not p.name.endswith(".part")]
    if len(candidates) != 1:
        sys.exit(f"Diharapkan satu file unduhan, ketemu {len(candidates)}: {candidates}")
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(candidates[0]),
         "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(source / "video.part.mp4")])
    (source / "video.part.mp4").replace(video)

    probe = run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)]).stdout
    data = json.loads(probe)
    v = next(s for s in data["streams"] if s["codec_type"] == "video")
    num, den = (v.get("avg_frame_rate") or "0/1").split("/")
    has_audio = any(s["codec_type"] == "audio" for s in data["streams"])
    if float(data["format"]["duration"]) <= 0 or not has_audio:
        video.unlink(missing_ok=True)
        sys.exit("Video tidak punya durasi valid atau audio; file MP4 tidak dipertahankan.")
    meta = {
        "url": a.url,
        "title": fields.get("TITLE", ""),
        "uploader": fields.get("UPLOADER", ""),
        "license": fields.get("LICENSE", ""),
        "duration": float(data["format"]["duration"]),
        "width": int(v["width"]),
        "height": int(v["height"]),
        "fps": round(float(num) / float(den), 3) if float(den) else 0,
        "has_audio": has_audio,
        "file": str(video.relative_to(project)),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    assert meta["duration"] > 0 and meta["has_audio"], "video tanpa audio: transkrip tidak mungkin"
    (source / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(meta, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()