"""Unduh video dari link ke <project>/source dan catat metadata + kredit."""
import argparse
import json
import math
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def run(cmd):
    done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        sys.exit(f"{cmd[0]} gagal (exit {done.returncode}): {done.stderr.strip()}")
    return done


def probe(path):
    return json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                           "-of", "json", str(path)]).stdout)


def info_cmd(url):
    """Metadata sebagai satu dokumen JSON (--print terpisah gagal memuat kunci yang absen)."""
    return ["yt-dlp", "--js-runtimes", "node", "--no-playlist", "--skip-download",
            "--dump-single-json", "--", url]


def video_info(info):
    """Field kredit dari JSON yt-dlp; kunci hilang, None, atau "NA" jadi string kosong."""
    def text(key):
        value = info.get(key)
        return "" if value is None or value == "NA" else str(value)
    return {key: text(key) for key in ("title", "uploader", "license")}


def pick_audio(streams):
    """Track audio yang ditandai default; fixture multi-bahasa bisa menaruh bahasa lain di awal."""
    audios = [s for s in streams if s["codec_type"] == "audio"]
    return next((s for s in audios if s.get("disposition", {}).get("default")), audios[0] if audios else None)


def download_cmd(url, downloads):
    """Prefer H.264/AAC agar normalize() cukup remux (copy), bukan transcode 1080p."""
    return ["yt-dlp", "--js-runtimes", "node", "--no-playlist",
            "-f", "bv*[height<=1080]+ba/b[height<=1080]",
            "-S", "res:1080,vcodec:h264,acodec:aac",
            "-o", str(downloads / "source.%(ext)s"), "--", url]


def normalize(src, dest):
    streams = probe(src)["streams"]
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    audio = pick_audio(streams)
    if video is None or audio is None:
        sys.exit("Sumber harus punya video dan audio.")
    rotated = any(side.get("rotation", 0) for side in video.get("side_data_list", []))
    compatible = (video["codec_name"] == "h264" and video.get("pix_fmt") == "yuv420p"
                  and audio["codec_name"] == "aac" and not rotated)
    transcode = ["-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "192k"]
    run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
         "-map", f"0:{video['index']}", "-map", f"0:{audio['index']}",
         *(["-c", "copy"] if compatible else transcode), "-movflags", "+faststart", str(dest)])
    return "copy" if compatible else "transcode"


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

    fields = video_info(json.loads(run(info_cmd(a.url)).stdout))
    downloads.mkdir(exist_ok=True)
    run(download_cmd(a.url, downloads))
    candidates = [p for p in downloads.iterdir() if p.is_file() and not p.name.endswith(".part")]
    if len(candidates) != 1:
        sys.exit(f"Diharapkan satu file unduhan, ketemu {len(candidates)}: {candidates}")
    tmp = source / "video.part.mp4"
    try:
        mode = normalize(candidates[0], tmp)
        data = probe(tmp)
        v = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
        duration = float(data["format"].get("duration", "nan"))
        has_audio = any(s["codec_type"] == "audio" for s in data["streams"])
        if not (v and 0 < duration < math.inf and has_audio):
            sys.exit("Video tidak punya gambar, durasi valid, atau audio; file MP4 tidak dipertahankan.")
        tmp.replace(video)
    finally:
        tmp.unlink(missing_ok=True)

    num, den = (v.get("avg_frame_rate") or "0/1").split("/")
    print(f"Normalisasi sumber: {mode}", file=sys.stderr)
    meta = {
        "url": a.url,
        "title": fields["title"],
        "uploader": fields["uploader"],
        "license": fields["license"],
        "duration": duration,
        "width": int(v["width"]),
        "height": int(v["height"]),
        "fps": round(float(num) / float(den), 3) if float(den) else 0,
        "has_audio": has_audio,
        "file": str(video.relative_to(project)),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

    (source / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(meta, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()