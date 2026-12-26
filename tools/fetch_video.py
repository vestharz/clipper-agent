"""Unduh video dari link ke <project>/source dan catat metadata + kredit."""
import argparse
import ipaddress
import json
import math
import shutil
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from common import parse_fps

DEFAULT_TIMEOUT_S = 3600        # batas satu proses yt-dlp/ffmpeg (detik)
MAX_FILESIZE = 2 * 1024 ** 3    # 2 GiB per sumber
MAX_DURATION_S = 4 * 3600       # 4 jam per sumber


def _resolve(host, port):
    """Alamat IP hasil resolusi DNS host (dipisah agar bisa di-mock di tes)."""
    infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    return sorted({info[4][0] for info in infos})


def _is_internal(ip):
    addr = ipaddress.ip_address(ip)
    return not addr.is_global or addr.is_multicast or addr.is_unspecified


def validate_url(url):
    """Hanya http/https ke host publik; tolak localhost, IP privat/reserved, skema lain.

    Cek DNS ini hanya lapisan awal: tidak kebal DNS rebinding atau redirect ke jaringan
    internal, jadi URL dari sumber tak tepercaya sebaiknya tetap diisolasi di level egress.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"URL harus http/https dan lengkap: {url!r}")
    host = parsed.hostname
    if not host or host == "localhost" or host.endswith(".localhost"):
        raise ValueError(f"host URL tidak diizinkan: {host!r}")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        ipaddress.ip_address(host)
        literal = True
    except ValueError:
        literal = False
    candidates = [host] if literal else _resolve(host, port)
    if not candidates:
        raise ValueError(f"host URL tidak bisa diresolusi: {host!r}")
    for ip in candidates:
        if _is_internal(ip):
            raise ValueError(f"URL menuju alamat privat/internal tidak diizinkan: {host} -> {ip}")
    return url


def check_limits(info, max_duration_s=MAX_DURATION_S, max_filesize=MAX_FILESIZE):
    """Tolak metadata yang jelas melewati batas durasi/ukuran sebelum unduh."""
    duration = info.get("duration")
    if duration is not None and float(duration) > max_duration_s:
        raise ValueError(f"durasi {float(duration):.0f}s melewati batas {max_duration_s:.0f}s")
    size = info.get("filesize") or info.get("filesize_approx")
    if size is not None and float(size) > max_filesize:
        raise ValueError(f"ukuran {float(size) / 1024 ** 2:.0f} MiB melewati batas {max_filesize / 1024 ** 2:.0f} MiB")
    return None


def run(cmd, timeout=None):
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        sys.exit(f"{cmd[0]} timeout setelah {timeout:.0f} detik (--timeout untuk menaikkan)")
    if done.returncode:
        sys.exit(f"{cmd[0]} gagal (exit {done.returncode}): {done.stderr.strip()}")
    return done


def probe(path):
    text = str(path)
    if text.startswith("-"):
        text = "./" + text  # jangan dibaca ffprobe sebagai opsi
    return json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                           "-of", "json", text]).stdout)


def info_cmd(url, timeout=None):
    """Metadata sebagai satu dokumen JSON (--print terpisah gagal memuat kunci yang absen)."""
    extra = ["--socket-timeout", f"{max(1, round(timeout))}"] if timeout else []
    return ["yt-dlp", "--js-runtimes", "node", "--no-playlist", "--skip-download",
            *extra, "--dump-single-json", "--", url]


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


def download_cmd(url, downloads, max_filesize=None, timeout=None):
    """Prefer H.264/AAC agar normalize() cukup remux (copy), bukan transcode 1080p."""
    extra = []
    if max_filesize:
        extra += ["--max-filesize", str(int(max_filesize))]
    if timeout:
        extra += ["--socket-timeout", f"{max(1, round(timeout))}"]
    return ["yt-dlp", "--js-runtimes", "node", "--no-playlist", "-N", "8",
            "-f", "bv*[height<=1080]+ba/b[height<=1080]",
            "-S", "res:1080,vcodec:h264,acodec:aac",
            *extra, "-o", str(downloads / "source.%(ext)s"), "--", url]


def _has_nvenc() -> bool:
    probe_nvenc = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", "color=s=256x256:d=0.1", "-c:v", "h264_nvenc", "-f", "null", "-"],
        capture_output=True)
    return probe_nvenc.returncode == 0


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
    if compatible:
        run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
             "-map", f"0:{video['index']}", "-map", f"0:{audio['index']}",
             "-c", "copy", "-movflags", "+faststart", str(dest)])
        return "copy"
    # Coba NVENC dulu untuk transcode ~5-10x lebih cepat; fallback ke libx264 jika gagal.
    if _has_nvenc():
        nvenc = subprocess.run(
            ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
             "-map", f"0:{video['index']}", "-map", f"0:{audio['index']}",
             "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dest)],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        if nvenc.returncode == 0:
            return "transcode"
    transcode = ["-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "192k"]
    run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
         "-map", f"0:{video['index']}", "-map", f"0:{audio['index']}",
         *transcode, "-movflags", "+faststart", str(dest)])
    return "transcode"


def prepare_source(project, retry=False):
    """Siapkan <project>/source; --retry hanya mengosongkan source/downloads/ (video/meta tidak disentuh)."""
    if not (project / "selection.md").exists():
        sys.exit(f"bukan folder project: {project}")
    source = project / "source"
    video = source / "video.mp4"
    meta = source / "meta.json"
    downloads = source / "downloads"
    if video.exists() or meta.exists():
        sys.exit(f"Sumber sudah ada di {source}. Hapus manual jika memang mau mulai ulang.")
    if downloads.exists() and any(downloads.iterdir()):
        if not retry:
            sys.exit(f"Sisa unduhan belum lengkap di {downloads} tanpa video.mp4/meta.json. "
                     "Jalankan ulang dengan --retry untuk mengosongkan folder itu saja.")
        for leftover in downloads.iterdir():
            if leftover.is_dir():
                shutil.rmtree(leftover)
            else:
                leftover.unlink()
        downloads.rmdir()
    source.mkdir(parents=True, exist_ok=True)
    return source, video, downloads


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project", type=Path)
    ap.add_argument("url")
    ap.add_argument("--retry", action="store_true",
                    help="kosongkan source/downloads/ yang tersisa (tidak menyentuh video.mp4/meta.json)")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S,
                    help=f"batas waktu satu proses unduh/ffmpeg dalam detik (default {DEFAULT_TIMEOUT_S})")
    ap.add_argument("--max-size-mb", type=float, default=MAX_FILESIZE / 1024 ** 2,
                    help=f"batas ukuran file sumber dalam MiB (default {MAX_FILESIZE // 1024 ** 2})")
    ap.add_argument("--max-duration", type=float, default=MAX_DURATION_S,
                    help=f"batas durasi sumber dalam detik (default {MAX_DURATION_S})")
    a = ap.parse_args()

    try:
        validate_url(a.url)
    except ValueError as exc:
        sys.exit(f"URL ditolak: {exc}")
    max_filesize = a.max_size_mb * 1024 ** 2
    project = a.project.resolve()
    source, video, downloads = prepare_source(project, retry=a.retry)

    try:
        info = json.loads(run(info_cmd(a.url, timeout=a.timeout), timeout=a.timeout).stdout)
    except ValueError as exc:
        sys.exit(f"Metadata yt-dlp tidak bisa dibaca: {exc}")
    try:
        check_limits(info, max_duration_s=a.max_duration, max_filesize=max_filesize)
    except ValueError as exc:
        sys.exit(f"Sumber ditolak: {exc}")
    fields = video_info(info)
    downloads.mkdir(exist_ok=True)
    tmp = source / "video.part.mp4"
    try:
        run(download_cmd(a.url, downloads, max_filesize=max_filesize, timeout=a.timeout), timeout=a.timeout)
        candidates = [p for p in downloads.iterdir() if p.is_file() and not p.name.endswith(".part")]
        if len(candidates) != 1:
            sys.exit(f"Diharapkan satu file unduhan, ketemu {len(candidates)}: {candidates}")
        mode = normalize(candidates[0], tmp)
        data = probe(tmp)
        v = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
        duration = float(data["format"].get("duration", "nan"))
        has_audio = any(s["codec_type"] == "audio" for s in data["streams"])
        if not (v and 0 < duration < math.inf and has_audio):
            sys.exit("Video tidak punya gambar, durasi valid, atau audio; file MP4 tidak dipertahankan.")
        if duration > a.max_duration:
            sys.exit(f"Sumber ditolak: durasi {duration:.0f}s melewati batas {a.max_duration:.0f}s")
        # --max-filesize hanya membatasi tiap format; hasil merge bisa lebih besar.
        size = tmp.stat().st_size
        if size > max_filesize:
            sys.exit(f"Sumber ditolak: ukuran {size / 1024 ** 2:.0f} MiB melewati batas {max_filesize / 1024 ** 2:.0f} MiB")
        tmp.replace(video)
    except BaseException:
        tmp.unlink(missing_ok=True)
        shutil.rmtree(downloads, ignore_errors=True)  # unduhan tidak lengkap tidak ditinggalkan
        raise

    print(f"Normalisasi sumber: {mode}", file=sys.stderr)
    meta = {
        "url": a.url,
        "title": fields["title"],
        "uploader": fields["uploader"],
        "license": fields["license"],
        "duration": duration,
        "width": int(v["width"]),
        "height": int(v["height"]),
        "fps": round(parse_fps(v.get("avg_frame_rate")), 3),
        "has_audio": has_audio,
        "file": str(video.relative_to(project)),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

    (source / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    # Simpan daftar track subtitle agar draft_transcript.py tidak perlu memanggil yt-dlp --dump-single-json lagi.
    yt_subs = {
        "url": a.url,
        "language": info.get("language"),
        "subtitles": {k: [] for k in (info.get("subtitles") or {})},
        "automatic_captions": {k: [] for k in (info.get("automatic_captions") or {})},
        "heatmap": info.get("heatmap") or [],
    }
    (source / "yt_subs.json").write_text(json.dumps(yt_subs, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(meta, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
