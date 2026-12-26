"""Subtitle YouTube -> transcript/draft.md, hanya untuk MEMILIH kandidat (waktunya kasar).

Pakai:  .venv\\Scripts\\python.exe tools\\draft_transcript.py projects\\<job> [--hotwords "xQc, Opus"]
Kode keluar 3: video tidak punya subtitle yang bisa dipakai (jalankan transcribe.py penuh).
Caption final tetap dari WhisperX lewat tools\\transcribe_clips.py.
"""
import argparse
import json
import sys
from pathlib import Path

from common import safe_path
from fetch_video import info_cmd, run

NO_SUBS = 3
ENDINGS = (".", "?", "!", "。", "？", "！")


def choose_track(info):
    """(kode bahasa, otomatis?) untuk bahasa yang DIUCAPKAN; terjemahan otomatis tidak dipakai."""
    manual = {k: v for k, v in (info.get("subtitles") or {}).items() if k != "live_chat"}
    auto = info.get("automatic_captions") or {}
    original = [k for k in auto if k.endswith("-orig")]
    lang = (info.get("language") or (original[0] if original else "")).split("-")[0]
    for key in manual:
        if key.split("-")[0] == lang:
            return key, False
    for key in [k for k in original if k.split("-")[0] == lang] + ([lang] if lang in auto else []):
        return key, True
    if not lang:
        for key in ("en", "ja", "id"):
            if key in manual:
                return key, False
    return None


def parse_json3(data):
    """Event json3 YouTube -> [[start, end, teks]]; ujung dipotong di awal baris berikutnya."""
    lines = []
    for event in data.get("events", []):
        text = " ".join("".join(seg.get("utf8", "") for seg in event.get("segs") or []).split())
        if text:
            start = event.get("tStartMs", 0) / 1000
            lines.append([start, start + event.get("dDurationMs", 0) / 1000, text])
    lines.sort(key=lambda line: line[0])
    for now, after in zip(lines, lines[1:]):
        if after[0] > now[0]:
            now[1] = min(now[1], after[0])
    return lines


def group(lines, max_seconds=12.0, max_gap=1.5):
    """Gabungkan baris pendek jadi segmen sepanjang kalimat."""
    segments = []
    for start, end, text in lines:
        last = segments[-1] if segments else None
        if (last and start - last[1] <= max_gap and end - last[0] <= max_seconds
                and not last[2].endswith(ENDINGS)):
            last[1], last[2] = max(last[1], end), f"{last[2]} {text}"
        else:
            segments.append([start, end, text])
    return segments


def fmt(t):
    minutes, ms = divmod(round(t * 1000), 60000)
    return f"{minutes:02d}:{ms / 1000:06.3f}"


def segment_heat(start, end, heatmap):
    """Skor puncak YouTube Most Replayed (0.0-1.0) yang tumpang tindih dengan [start, end]."""
    peak = 0.0
    for bucket in heatmap or ():
        if not isinstance(bucket, dict):
            continue
        bs = bucket.get("start_time")
        be = bucket.get("end_time")
        val = bucket.get("value")
        if bs is None or be is None or val is None:
            continue
        if float(bs) < end and float(be) > start:
            peak = max(peak, float(val))
    return peak


def top_peaks(heatmap, limit=5, threshold=0.60, min_gap=15.0):
    """Ambil maksimal `limit` puncak heatmap teratas yang terpisah >= min_gap detik."""
    rows = []
    for bucket in heatmap or ():
        if not isinstance(bucket, dict):
            continue
        bs, be, val = bucket.get("start_time"), bucket.get("end_time"), bucket.get("value")
        if bs is None or be is None or val is None or float(val) < threshold:
            continue
        rows.append((float(val), float(bs), float(be)))
    rows.sort(reverse=True)
    picked = []
    for val, bs, be in rows:
        mid = (bs + be) / 2
        if all(abs(mid - (p[1] + p[2]) / 2) >= min_gap for p in picked):
            picked.append((val, bs, be))
            if len(picked) >= limit:
                break
    return sorted(picked, key=lambda p: p[1])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", type=Path)
    ap.add_argument("--hotwords", default="", help="nama/istilah penting, pisah koma; disimpan di hotwords.txt")
    a = ap.parse_args(argv)
    project = a.project.resolve()
    if a.hotwords.strip():
        (project / "hotwords.txt").write_text(a.hotwords.strip() + "\n", encoding="utf-8")
    url = json.loads(safe_path(project, "source", "meta.json").read_text(encoding="utf-8"))["url"]
    cached_subs = safe_path(project, "source", "yt_subs.json")
    info = None
    if cached_subs.exists():
        try:
            loaded = json.loads(cached_subs.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and loaded.get("url") == url:
                info = loaded
        except (OSError, ValueError):
            info = None
    if info is None:
        info = json.loads(run(info_cmd(url), timeout=600).stdout)
    track = choose_track(info)
    if not track:
        print("Video ini tidak punya subtitle untuk bahasa aslinya.")
        sys.exit(NO_SUBS)
    key, is_auto = track
    subs = safe_path(project, "transcript", "subs")
    subs.mkdir(parents=True, exist_ok=True)
    for old in subs.glob("*.json3"):
        old.unlink()
    run(["yt-dlp", "--js-runtimes", "node", "--no-playlist", "--skip-download",
         "--write-auto-subs" if is_auto else "--write-subs", "--sub-langs", key, "--sub-format", "json3",
         "-o", str(subs / "sub.%(ext)s"), "--", url], timeout=600)
    files = sorted(subs.glob("*.json3"))
    segments = group(parse_json3(json.loads(files[0].read_text(encoding="utf-8")))) if files else []
    if not segments:
        print("Subtitle kosong atau gagal diunduh.")
        sys.exit(NO_SUBS)
    lang = key.split("-")[0]
    heatmap = info.get("heatmap") or []
    peaks = top_peaks(heatmap)
    head = [f"# DRAF dari subtitle YouTube ({lang}, {'otomatis' if is_auto else 'manual'})", "",
            "Hanya untuk memilih kandidat: waktunya kasar dan teksnya bisa salah. Setelah selection.md",
            "diisi, jalankan tools\\transcribe_clips.py (caption final dari WhisperX).", ""]
    if peaks:
        summary = ", ".join(f"{fmt(bs)}-{fmt(be)} ({val:.2f})" for val, bs, be in peaks)
        head += [f"Most Replayed (YouTube heatmap): {summary}", ""]
    body = []
    for i, (s, e, text) in enumerate(segments, 1):
        heat = segment_heat(s, e, heatmap)
        tag = f"  [🔥 {heat:.2f}]" if heat >= 0.70 else ""
        body.append(f"[{i}] {fmt(s)}-{fmt(e)}  {text}{tag}")
    out = safe_path(project, "transcript", "draft.md")
    out.write_text("\n".join(head + body) + "\n", encoding="utf-8")
    safe_path(project, "transcript", "lang.txt").write_text(lang + "\n", encoding="utf-8")
    print(f"Draf siap: {out} ({len(segments)} segmen, bahasa {lang})")


if __name__ == "__main__":
    main()
