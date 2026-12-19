"""Catat persetujuan user atas cue + judul + crop yang persis akan dirender.

Hanya dijalankan SETELAH user melihat tabel `build_subs.py --show` dan menyatakan setuju.
Fingerprint mencakup .ass, selection.md yang dinormalisasi, words.json, meta.json, dan
video sumber; setiap perubahan pada salah satunya membuat persetujuan kedaluwarsa.
--i-reviewed adalah guard prosedural, bukan bukti teknis persetujuan manusia
(lihat references/known-limitations.md).
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from common import parse_selection, safe_path, validate_clip_id

SCHEMA = 2


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fingerprint_data(project: Path, clip_id: str, clip: dict) -> dict:
    """Semua input yang menentukan hasil render, sebagai objek deterministik (JSON, bukan repr)."""
    project = Path(project).resolve()
    meta = json.loads(safe_path(project, "source", "meta.json").read_text(encoding="utf-8"))
    video = safe_path(project, meta["file"])
    ass = safe_path(project, "captions", f"{clip_id}.ass")
    return {
        "schema": SCHEMA,
        "clip": clip_id,
        "ass_sha256": _sha256_file(ass),
        "selection": {k: clip[k] for k in sorted(clip)},
        "words_sha256": _sha256_file(safe_path(project, "transcript", "words.json")),
        "meta_sha256": _sha256_file(safe_path(project, "source", "meta.json")),
        "video_sha256": _sha256_file(video) if video.exists() else "",
    }


def fingerprint(project: Path, clip_id: str) -> str:
    validate_clip_id(clip_id)
    project = Path(project).resolve()
    c = parse_selection(project / "selection.md")[clip_id]
    payload = json.dumps(fingerprint_data(project, clip_id, c), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def approve(project: Path, clip_id: str) -> Path:
    """Tulis captions/<clip>.approved.json; tolak kalau .ass tidak cocok dengan input sekarang."""
    from build_subs import validate_ass

    validate_clip_id(clip_id)
    project = Path(project).resolve()
    clips = parse_selection(project / "selection.md")
    if clip_id not in clips:
        sys.exit(f"{clip_id} tidak ada di selection.md (ada: {', '.join(clips)})")
    validate_ass(project, clip_id)
    out = safe_path(project, "captions", f"{clip_id}.approved.json")
    out.write_text(json.dumps({"clip": clip_id, "schema": SCHEMA, "sha256": fingerprint(project, clip_id),
                               "approved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
                              indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("project", type=Path)
    ap.add_argument("clips", nargs="+")
    ap.add_argument("--i-reviewed", action="store_true",
                    help="wajib: konfirmasi bahwa user sudah melihat dan menyetujui tabel cue")
    a = ap.parse_args()
    if not a.i_reviewed:
        sys.exit("Tambahkan --i-reviewed hanya setelah user menyetujui tabel cue.")
    project = a.project.resolve()
    for cid in a.clips:
        out = approve(project, cid)
        print(f"{cid}: disetujui -> {out.relative_to(project)}")
