"""Catat persetujuan user atas cue + judul + crop yang persis akan dirender.

Hanya dijalankan SETELAH user melihat tabel `build_subs.py --show` dan menyatakan setuju.
Setiap perubahan .ass atau selection.md membuat persetujuan kedaluwarsa (hash berubah).
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from common import parse_selection, safe_path, validate_clip_id


def fingerprint(project: Path, clip_id: str) -> str:
    validate_clip_id(clip_id)
    project = project.resolve()
    c = parse_selection(project / "selection.md")[clip_id]
    ass = safe_path(project, "captions", f"{clip_id}.ass")
    return hashlib.sha256(ass.read_bytes() + repr(sorted(c.items())).encode("utf-8")).hexdigest()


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
        validate_clip_id(cid)
        if not safe_path(project, "captions", f"{cid}.ass").exists():
            sys.exit(f"{cid}: .ass belum ada; jalankan build_subs.py --show dulu")
        out = safe_path(project, "captions", f"{cid}.approved.json")
        out.write_text(json.dumps({"clip": cid, "sha256": fingerprint(project, cid),
                                   "approved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
                                  indent=1), encoding="utf-8")
        print(f"{cid}: disetujui -> {out.relative_to(project)}")
