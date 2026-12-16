"""Potong, crop/letterbox 9:16, lalu burn caption .ass -> output/<clip>_9x16.mp4."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from approve_cues import fingerprint
from common import crop_box, parse_selection


def esc_filter_path(path: Path) -> str:
    # ffmpeg filtergraph: C:/x -> C\:/x, kutip tunggal di-escape
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def render(project: Path, clip_id: str, encoder: str) -> Path:
    clips = parse_selection(project / "selection.md")
    if clip_id not in clips:
        sys.exit(f"{clip_id} tidak ada di selection.md")
    c = clips[clip_id]
    meta = json.loads((project / "source" / "meta.json").read_text(encoding="utf-8"))
    ass = project / "captions" / f"{clip_id}.ass"
    if not ass.exists():
        sys.exit(f"{ass} belum ada; jalankan build_subs.py dulu")
    if c["end"] > meta["duration"] + 0.05:
        sys.exit(f"{clip_id}: out {c['end']}s melewati durasi video {meta['duration']}s")

    # Render hanya untuk cue + judul + crop yang persis sudah disetujui user.
    approved = project / "captions" / f"{clip_id}.approved.json"
    if not approved.exists():
        sys.exit(f"Render dihentikan: cue {clip_id} belum disetujui user. Tampilkan "
                 f"`build_subs.py --show`, tunggu persetujuan, lalu `approve_cues.py <project> {clip_id} --i-reviewed`.")
    try:
        approval = json.loads(approved.read_text(encoding="utf-8"))
    except ValueError:
        sys.exit(f"{approved.name} rusak; tampilkan ulang cue dan minta persetujuan.")
    if approval.get("sha256") != fingerprint(project, clip_id):
        sys.exit(f"{approved.name} kedaluwarsa (cue/judul/crop berubah sejak disetujui); minta persetujuan ulang.")

    if c["crop"] == "fit":  # letterbox: gambar utuh, sisa kanvas gelap
        shape = "letterbox"
        base_filter = ("scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                       "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0x16191f,setsar=1,")
    else:
        cw, ch, x, y = crop_box(meta["width"], meta["height"], c["crop"])
        shape = f"crop={cw}x{ch}+{x}+{y}"
        base_filter = f"crop={cw}:{ch}:{x}:{y},scale=1080:1920:flags=lanczos,setsar=1,"
    out = project / "output" / f"{clip_id}_9x16.mp4"
    out.parent.mkdir(exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    vf = base_filter + f"subtitles='{esc_filter_path(ass)}'"
    venc = (["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "21"] if encoder == "nvenc"
            else ["-c:v", "libx264", "-preset", "medium", "-crf", "20"])
    # -ss sebelum -i = seek akurat (ffmpeg modern decode sejak keyframe), timestamp output mulai 0
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
           "-ss", f"{c['start']:.3f}", "-t", f"{c['end'] - c['start']:.3f}",
           "-i", str(project / meta["file"]),
           "-vf", vf, *venc, "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)]
    subprocess.run(cmd, check=True)
    tmp.replace(out)
    print(f"{out.relative_to(project)}  {shape}  {c['end'] - c['start']:.2f}s")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("project", type=Path)
    ap.add_argument("clips", nargs="*")
    ap.add_argument("--encoder", choices=["nvenc", "x264"], default="x264")
    a = ap.parse_args()
    project = a.project.resolve()
    for cid in a.clips or list(parse_selection(project / "selection.md")):
        render(project, cid, a.encoder)