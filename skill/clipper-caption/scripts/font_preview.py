''"""Bandingkan font caption pada satu frame klip — tanpa render video penuh.

Pakai:
    .venv\\Scripts\\python.exe scripts\\font_preview.py projects\\<job> clip01 36.5 --all
    .venv\\Scripts\\python.exe scripts\\font_preview.py projects\\<job> clip01 36.5 Anton.ttf Montserrat.ttf

Menulis review/font-<Family>.jpg untuk tiap font di <workspace>/cache/fonts (atau --fonts-dir).
Filter yang dipakai sama dengan render_clip.py: split_layout + split_filter, jadi
frame yang dihasilkan identik dengan video final. Tidak menyentuh .ass/captions,
tidak merender MP4, tidak meng-approve apa pun.

Nama family dibaca dari tabel `name` font (nameID 1/2) via fontTools, karena ASS
`Style:` butuh nama family (mis. 'Montserrat Black'), bukan nama file.
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def workspace_of(project: Path) -> Path:
    """Naik dari projects/<job> sampai ketemu folder yang punya tools/common.py."""
    for p in [project, *project.parents]:
        if (p / "tools" / "common.py").exists():
            return p
    sys.exit("tidak menemukan workspace (folder dengan tools/common.py) dari " + str(project))


def family_name(ttf: Path) -> str:
    from fontTools.ttLib import TTFont
    font = TTFont(ttf)
    names = {n.nameID: n.toUnicode() for n in font["name"].names if n.platformID == 3}
    return names.get(1) or ttf.stem


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", type=Path)
    ap.add_argument("clip")
    ap.add_argument("at", type=float, help="detik relatif klip; pilih detik di dalam sebuah cue")
    ap.add_argument("fonts", nargs="*", help="nama file .ttf di fonts-dir")
    ap.add_argument("--all", action="store_true", help="pakai semua *.ttf di fonts-dir")
    ap.add_argument("--fonts-dir", type=Path, default=None)
    a = ap.parse_args()

    project = a.project.resolve()
    ws = workspace_of(project)
    sys.path.insert(0, str(ws / "tools"))
    from common import parse_selection, safe_path, split_filter, split_layout
    from render_clip import esc_filter_path

    fonts_dir = (a.fonts_dir or ws / "cache" / "fonts").resolve()
    picks = sorted(fonts_dir.glob("*.ttf")) if a.all else [fonts_dir / name for name in a.fonts]
    picks = [p for p in picks if p.exists()]
    if not picks:
        sys.exit(f"tidak ada font di {fonts_dir}; unduh ke folder itu dulu")

    meta = json.loads(safe_path(project, "source", "meta.json").read_text(encoding="utf-8"))
    video = safe_path(project, meta["file"])
    c = parse_selection(project / "selection.md")[a.clip]
    if c.get("crop") != "split":
        sys.exit("font_preview hanya mendukung crop: split (sama seperti filter pilih-layout)")
    ass_src = safe_path(project, "captions", f"{a.clip}.ass").read_text(encoding="utf-8")
    graph_base = split_filter(split_layout(c, meta))

    outdir = safe_path(project, "review")
    outdir.mkdir(exist_ok=True)
    made = []
    for ttf in picks:
        font = family_name(ttf)
        ass = re.sub(r"(?m)^(Style: [^,]+),([^,]+),", lambda m: f"{m.group(1)},{font},", ass_src)
        tmp_ass = Path(tempfile.mkdtemp()) / f"{ttf.stem}.ass"
        tmp_ass.write_text(ass, encoding="utf-8")
        sub = f"subtitles={esc_filter_path(tmp_ass)}:fontsdir={esc_filter_path(fonts_dir)}"
        out = outdir / f"font-{font}.jpg"
        done = subprocess.run(
            ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "info", "-y",
             "-ss", f"{c['start'] + a.at:.3f}", "-i", str(video),
             "-filter_complex", graph_base + f";[stack]{sub}[v]", "-map", "[v]",
             "-frames:v", "1", "-q:v", "2", str(out)],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        if done.returncode:
            print(f"{font}: GAGAL {done.stderr.strip()[:300]}")
            continue
        # libass menulis 'fontselect: (Family, ...) -> Family-Regular, ...'; Arial = fallback.
        sel = [ln for ln in done.stderr.splitlines() if "fontselect:" in ln]
        chosen = sel[-1].split("->")[-1].strip() if sel else "?"
        flag = "" if chosen.lower().startswith(font.split(" ")[0].lower()) else "  <-- FALLBACK"
        print(f"{font}: {out}  selected={chosen}{flag}")
        made.append(out)
    print(f"FILES {len(made)}  (lampirkan tiap JPG ke user sebagai MEDIA:, lalu tunggu pilihan)")


if __name__ == "__main__":
    main()
