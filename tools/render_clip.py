"""Potong, crop/letterbox 9:16, lalu burn caption .ass -> output/<clip>_9x16.mp4."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from approve_cues import SCHEMA, fingerprint
from build_subs import ass_error
from auto_crop import best_center
from common import (crop_box, parse_fps, parse_selection, safe_path, split_filter, split_layout,
                    validate_clip_id)


def crop_spec(c, meta, video: Path) -> str:
    """'auto' -> pusat X terbaik dari analisis frame; spesifikasi lain apa adanya."""
    if c["crop"] != "auto":
        return c["crop"]
    return str(best_center(video, c["start"], c["end"], meta["width"], meta["height"]))


def autoframe_plan(c, meta, video: Path, project: Path, clip_id: str, no_face: bool = False):
    """Hitung crop plan dinamis (segmen {start,end,cx}) dan simpan ke projects/<job>/crop_plan/."""
    from auto_frame import plan_clip, to_json
    segs, method = plan_clip(video, c["start"], c["end"], meta["width"], meta["height"],
                             no_face=no_face)
    segs = [dict(s) for s in segs if s["end"] > s["start"]]
    if not segs:
        # plan kosong/tak valid: jangan render tanpa segmen, pakai crop statis terbaik.
        print(f"autoframe: plan kosong ({method}); fallback crop statis", file=sys.stderr)
        cx = best_center(video, c["start"], c["end"], meta["width"], meta["height"])
        segs, method = ([{"start": c["start"], "end": c["end"], "cx": int(cx),
                          "fallback": "static-guard"}], "static")
    # Normalisasi: segmen harus kontinu menutupi [start, end] tanpa celah/overlap.
    segs.sort(key=lambda s: s["start"])
    segs[0]["start"] = c["start"]
    segs[-1]["end"] = c["end"]
    for prev, cur in zip(segs, segs[1:]):
        cur["start"] = prev["end"]
    out = safe_path(project, "crop_plan", f"{clip_id}.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(to_json(segs, method), encoding="utf-8")
    return segs, method, out


def autoframe_filter(segs, start, end, width, height, cw, ch, ass: Path) -> str:
    """Filtergraph: tiap segmen di-trim+crop statis di cx-nya, lalu concat + subtitle."""
    sub = sub_filter(ass)
    segs = [s for s in segs if min(end, s["end"]) - max(start, s["start"]) > 0]
    if not segs:
        raise ValueError("autoframe_filter: tidak ada segmen valid setelah clamp")
    n = len(segs)
    y = max(0, min((height - ch) // 2, height - ch))

    def seg_chain(prefix, i, s):
        a = max(0.0, s["start"] - start)
        b = min(end, s["end"]) - start
        x = max(0, min(int(round(s["cx"] - cw / 2)), width - cw))
        return (f"{prefix}trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS,"
                f"crop={cw}:{ch}:{x}:{y},scale=1080:1920:flags=bicubic,setsar=1")

    if n == 1:
        return seg_chain("[0:v]", 0, segs[0]) + f",{sub}[v]"
    parts = [f"[0:v]split={n}" + "".join(f"[s{i}]" for i in range(n))]
    labels = []
    for i, s in enumerate(segs):
        parts.append(seg_chain(f"[s{i}]", i, s) + f"[c{i}]")
        labels.append(f"[c{i}]")
    parts.append("".join(labels) + f"concat=n={n}:v=1:a=0,{sub}[v]")
    return ";".join(parts)


def esc_filter_path(path: Path) -> str:
    # Dua level parsing FFmpeg: nilai opsi (separator ':' '=') lalu
    # filtergraph (',' ';' '[' ']'). Escape dari level dalam ke luar.
    p = str(path).replace("\\", "/")
    for specials in (set("\\:=' \t"), set("\\',;[] \t")):
        p = "".join("\\" + ch if ch in specials else ch for ch in p)
    return p


def verify(path: Path, expected_duration: float) -> None:
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                            "-of", "json", str(path)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
    if probe.returncode:
        sys.exit(f"Gagal verifikasi MP4: {probe.stderr.strip()}")
    data = json.loads(probe.stdout)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), {})
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), {})
    if (video.get("width"), video.get("height")) != (1080, 1920):
        sys.exit("Gagal verifikasi MP4: resolusi output harus 1080x1920.")
    if video.get("codec_name") != "h264" or audio.get("codec_name") != "aac":
        sys.exit("Gagal verifikasi MP4: perlu video H.264 dan audio AAC.")
    fps = parse_fps(video.get("avg_frame_rate"))
    frames = int(video.get("nb_frames") or 0)
    # Durasi kontainer saja tidak cukup: audio bisa penuh walau gambar berhenti.
    video_len = frames / fps if frames and fps else float(video.get("duration") or 0)
    audio_len = float(audio.get("duration") or 0)
    # Toleransi satu frame untuk sumber ber-FPS rendah, plus pembulatan muxer.
    tolerance = max(0.1, 1 / fps + 0.02) if fps else 0.1
    if not expected_duration - tolerance <= video_len <= expected_duration + tolerance:
        sys.exit(f"Gagal verifikasi MP4: gambar {video_len:.3f}s, mestinya {expected_duration:.3f}s.")
    if not expected_duration - 0.1 <= audio_len <= expected_duration + tolerance:
        sys.exit(f"Gagal verifikasi MP4: audio {audio_len:.3f}s, mestinya {expected_duration:.3f}s.")
    duration = float(data["format"].get("duration", "nan"))
    if not (duration > 0 and abs(duration - expected_duration) <= tolerance):
        sys.exit(f"Gagal verifikasi MP4: durasi {duration:.3f}s, mestinya {expected_duration:.3f}s.")
    decoded = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
                              "-i", str(path), "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"],
                             capture_output=True, text=True)
    if decoded.returncode:
        sys.exit(f"Gagal verifikasi decode MP4: {decoded.stderr.strip()}")


def next_output_path(out_dir: Path, clip_id: str) -> Path:
    """Nama output bebas: <clip>_9x16.mp4, lalu _v2, _v3, ... (jangan menimpa klip lama)."""
    candidate = out_dir / f"{clip_id}_9x16.mp4"
    n = 2
    while candidate.exists():
        candidate = out_dir / f"{clip_id}_9x16_v{n}.mp4"
        n += 1
    return candidate


def temp_path(out: Path) -> Path:
    """Nama sementara unik per render (folder sama dengan tujuan, aman untuk render paralel)."""
    return out.parent / f".{out.stem}.{os.getpid()}-{uuid.uuid4().hex[:8]}.part.mp4"


STALE_INPUTS = "kedaluwarsa (input berubah)"


def approval_error(project: Path, clip_id: str):
    """None bila approval sah untuk input sekarang; selain itu alasan penolakan (teks)."""
    project = Path(project).resolve()
    approved = safe_path(project, "captions", f"{clip_id}.approved.json")
    if not approved.exists():
        return (f"cue {clip_id} belum disetujui user. Tampilkan `build_subs.py --show`, tunggu persetujuan, "
                f"lalu `approve_cues.py <project> {clip_id} --i-reviewed`.")
    try:
        approval = json.loads(approved.read_text(encoding="utf-8"))
    except ValueError:
        return f"{approved.name} rusak; tampilkan ulang cue dan minta persetujuan."
    if not isinstance(approval, dict) or approval.get("schema") != SCHEMA:
        return f"{approved.name} skema lama/tidak dikenal; tampilkan ulang cue dan minta persetujuan."
    problem = ass_error(project, clip_id)
    if problem:
        return problem
    if approval.get("sha256") != fingerprint(project, clip_id):
        return (f"{approved.name} {STALE_INPUTS}; jalankan build_subs.py --show lalu minta persetujuan ulang.")
    return None


def pick_encoder(choice: str) -> str:
    """'auto' = NVENC bila benar-benar bisa encode di mesin ini, kalau tidak x264."""
    if choice != "auto":
        return choice
    probe = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "color=s=256x256:d=0.1", "-c:v", "h264_nvenc", "-f", "null", "-"],
                           capture_output=True)
    return "nvenc" if probe.returncode == 0 else "x264"


def sub_filter(ass: Path) -> str:
    """Filter subtitles= dengan fontsdir cache/fonts supaya font tambahan ketemu."""
    fonts = Path(__file__).resolve().parents[1] / "cache" / "fonts"
    opts = f"subtitles={esc_filter_path(ass)}"
    if fonts.is_dir() and any(fonts.glob("*.ttf")):
        opts += f":fontsdir={esc_filter_path(fonts)}"
    return opts


def render(project: Path, clip_id: str, encoder: str, overwrite: bool = False, timeout: float = 0,
           loudnorm: bool = True) -> Path:
    validate_clip_id(clip_id)
    project = project.resolve()
    clips = parse_selection(project / "selection.md")
    if clip_id not in clips:
        sys.exit(f"{clip_id} tidak ada di selection.md")
    c = clips[clip_id]
    meta = json.loads(safe_path(project, "source", "meta.json").read_text(encoding="utf-8"))
    video_src = safe_path(project, meta["file"])
    ass = safe_path(project, "captions", f"{clip_id}.ass")
    if c["end"] > meta["duration"] + 0.05:
        sys.exit(f"{clip_id}: out {c['end']}s melewati durasi video {meta['duration']}s")

    # Render hanya untuk cue + judul + crop yang persis sudah disetujui user.
    problem = approval_error(project, clip_id)
    if problem:
        sys.exit(f"Render dihentikan: {problem}")

    game2_start = None
    if c["crop"] == "split":
        layout = split_layout(c, meta)
        game2_start = layout["game2_start"]
        shape = f"split(cam {layout['cam_h']}px, {len(layout['panels']) - 1} game)"
        fc = split_filter(layout) + f";[stack]{sub_filter(ass)}[v]"
        vf = None
    elif c["crop"] == "fit":  # letterbox: gambar utuh, sisa kanvas gelap
        shape = "letterbox"
        base_filter = ("scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                       "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0x16191f,setsar=1,")
        vf = base_filter + sub_filter(ass)
        fc = None
    elif c["crop"] == "autoframe":
        segs, method, plan_path = autoframe_plan(c, meta, video_src, project, clip_id)
        cw, ch, _x, _y = crop_box(meta["width"], meta["height"], "center")
        shape = f"autoframe({method}, {len(segs)} segmen)"
        fc = autoframe_filter(segs, c["start"], c["end"], meta["width"], meta["height"],
                              cw, ch, ass)
        vf = None
    else:
        cw, ch, x, y = crop_box(meta["width"], meta["height"], crop_spec(c, meta, video_src))
        shape = f"crop={cw}x{ch}+{x}+{y}"
        base_filter = f"crop={cw}:{ch}:{x}:{y},scale=1080:1920:flags=bicubic,setsar=1,"
        vf = base_filter + sub_filter(ass)
        fc = None
    out_dir = safe_path(project, "output")
    out_dir.mkdir(exist_ok=True)
    out = safe_path(project, "output", f"{clip_id}_9x16.mp4")
    if not overwrite:
        out = next_output_path(out_dir, clip_id)
    tmp = temp_path(out)
    venc = (["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "21"] if encoder == "nvenc"
            else ["-c:v", "libx264", "-preset", "medium", "-crf", "20"])
    # -ss sebelum -i = seek akurat (ffmpeg modern decode sejak keyframe), timestamp output mulai 0
    duration = c["end"] - c["start"]
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "info", "-nostats", "-y",
           "-ss", f"{c['start']:.3f}", "-i", str(video_src)]
    if game2_start is not None:  # panel game kedua boleh dari waktu lain di video yang sama
        cmd += ["-ss", f"{game2_start:.3f}", "-i", str(video_src)]
    cmd += ["-t", f"{duration:.3f}"]
    if fc is not None:
        cmd = [*cmd, "-filter_complex", fc, "-map", "[v]", "-map", "0:a:0?"]
    else:
        cmd = [*cmd, "-vf", vf]
    af = ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11"] if loudnorm else []
    cmd = [*cmd, *venc, "-pix_fmt", "yuv420p", *af,
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)]
    kept = False
    try:
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=timeout or None)
        except subprocess.TimeoutExpired:
            sys.exit(f"FFmpeg timeout setelah {timeout:.0f} detik (--timeout untuk menaikkan)")
        if done.returncode:
            sys.exit(f"FFmpeg gagal render (exit {done.returncode}):\n{done.stderr.strip()}")
        # "Glyph ... not found, selecting one more font" bisa berakhir dengan fallback yang berhasil.
        missing = [line for line in done.stderr.splitlines()
                   if re.search(r"failed to find any fallback.*glyph", line, re.IGNORECASE)]
        if missing:
            sys.exit(f"Render dihentikan: glyph tidak tersedia. Cek font caption.\n{missing[0]}")
        verify(tmp, duration)
        try:
            with _OUTPUT_LOCK:
                if not overwrite and out.exists():
                    out = next_output_path(out_dir, clip_id)
                tmp.replace(out)
        except (PermissionError, OSError) as exc:
            # Windows: file tujuan sedang dibuka player. Jangan buang hasil render.
            kept = True
            sys.exit(f"Gagal memindahkan hasil ke {out}: {exc}. Hasil render disimpan di {tmp}")
    finally:
        if not kept:
            tmp.unlink(missing_ok=True)
    print(f"{out.relative_to(project)}  {shape}  {duration:.2f}s")
    return out


_OUTPUT_LOCK = threading.Lock()


def _render_many(project: Path, clip_ids: list[str], encoder: str, overwrite: bool = False,
                 timeout: float = 0, jobs: int = 0, loudnorm: bool = True) -> list[Path]:
    workers = jobs if jobs > 0 else (2 if encoder == "nvenc" else 1)
    if workers <= 1 or len(clip_ids) <= 1:
        return [render(project, cid, encoder, overwrite=overwrite, timeout=timeout, loudnorm=loudnorm)
                for cid in clip_ids]
    with ThreadPoolExecutor(max_workers=min(workers, len(clip_ids))) as pool:
        futures = [pool.submit(render, project, cid, encoder, overwrite, timeout, loudnorm) for cid in clip_ids]
        return [f.result() for f in futures]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("project", type=Path)
    ap.add_argument("clips", nargs="*")
    ap.add_argument("--encoder", choices=["auto", "nvenc", "x264"], default="auto")
    ap.add_argument("--overwrite", action="store_true",
                    help="ganti output <clip>_9x16.mp4 yang sudah ada (default: versi baru _v2, _v3, ...)")
    ap.add_argument("--timeout", type=float, default=0,
                    help="batas waktu proses FFmpeg render dalam detik (0 = tanpa batas)")
    ap.add_argument("--jobs", type=int, default=0,
                    help="jumlah render paralel (default 0 = otomatis: 2 untuk nvenc, 1 untuk x264)")
    ap.add_argument("--no-loudnorm", action="store_true",
                    help="matikan normalisasi audio -14 LUFS (default: aktif)")
    a = ap.parse_args()
    a.encoder = pick_encoder(a.encoder)
    print(f"encoder: {a.encoder}")
    project = a.project.resolve()
    clip_ids = ([validate_clip_id(c) for c in a.clips]
                or list(parse_selection(project / "selection.md")))
    _render_many(project, clip_ids, a.encoder, overwrite=a.overwrite, timeout=a.timeout,
                 jobs=a.jobs, loudnorm=not a.no_loudnorm)