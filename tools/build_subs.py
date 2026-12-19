"""selection.md + transcript/words.json -> captions/<clip>.ass (timing tidak diubah)."""
import argparse
import json
import sys
from pathlib import Path

from common import (ass_file, boundary_report, build_cues, parse_selection, read_translation,
                    safe_path, validate_clip_id)


def build(project: Path, clip_id: str, show: bool = False) -> Path:
    validate_clip_id(clip_id)
    project = project.resolve()
    clips = parse_selection(project / "selection.md")
    if clip_id not in clips:
        sys.exit(f"{clip_id} tidak ada di selection.md (ada: {', '.join(clips)})")
    c = clips[clip_id]
    data = json.loads((project / "transcript" / "words.json").read_text(encoding="utf-8"))
    lang = data["language"] if c["lang"] == "auto" else c["lang"]
    cues = build_cues(data["words"], c["start"], c["end"], lang=lang)
    if not cues:
        sys.exit(f"{clip_id}: tidak ada kata di rentang {c['in']}-{c['out']}")
    edge = boundary_report(data["words"], c["start"], c["end"])
    if edge["cut_at_in"] or edge["cut_at_out"]:
        sys.exit(f"{clip_id}: potongan memotong kata {edge['cut_at_in'] + edge['cut_at_out']}. "
                 "Geser in/out ke batas kata (lihat transcript/words.json).")

    tr_file = safe_path(project, "captions", f"{clip_id}.translate.txt")
    translate = c["translate"] not in ("none", "", "-")
    for cue in cues:
        cue["source_text"] = cue["text"]
    if translate:
        if not tr_file.exists():
            sys.exit(f"{clip_id}: translate={c['translate']} tapi {tr_file.name} belum ada. "
                     "Isi satu baris terjemahan per cue (jumlah baris harus sama).")
        lines = read_translation(tr_file)
        if len(lines) != len(cues):
            sys.exit(f"{clip_id}: {tr_file.name} berisi {len(lines)} baris, cue-nya {len(cues)}. "
                     "Waktu tidak boleh diubah; padatkan/pecah teksnya, bukan timing.")
        for cue, line in zip(cues, lines):
            cue["text"] = line

    project.joinpath("captions").mkdir(exist_ok=True)
    target = safe_path(project, "captions", f"{clip_id}.ass")
    # Dimensi sumber untuk layout letterbox (`fit`); tanpa meta, ass_file
    # memakai asumsi 1920x1080.
    src_w = src_h = None
    meta_path = safe_path(project, "source", "meta.json")
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            src_w, src_h = meta.get("width"), meta.get("height")
        except ValueError:
            pass
    target.write_text(ass_file(cues, c["title"], c["comment"],
                               show_comment=c["show_comment"].lower() in ("yes", "true", "ya"),
                               crop=c["crop"], source_width=src_w, source_height=src_h,
                               credit=c.get("credit", ""),
                               cap_margin=c["cap_margin"], highlight="off" if translate else c["highlight"]),
                      encoding="utf-8")
    unit = "karakter" if lang in ("ja", "zh") and not translate else "kata"
    sizes = [len(x["text"]) if unit == "karakter" else len(x["text"].split()) for x in cues]
    if show:
        scores = [w.get("score") for w in data["words"]
                  if w.get("score") is not None and c["start"] <= (w.get("start") or -1) < c["end"]]
        print(f"Judul: {c['title']!r} | crop: {c['crop']} | bahasa: {lang}->{c['translate']}")
        if c["crop"] == "fit":
            print("Letterbox: caption Alignment atas di tepi bawah gambar +24px (relatif, bukan MarginV tetap dari dasar layar; blok maks 2 baris berakhir <78% layar), komentar & kredit di pita atas.")
        print(f"{'#':>3}  {'mulai':>7}  {'selesai':>7}  sumber | terjemahan | tanda")
        for n, x in enumerate(cues, 1):
            overlap = [w for w in data["words"] if w.get("start") is not None
                       and w.get("end") is not None and w["start"] < c["end"] and w["end"] > c["start"]
                       and w["start"] - c["start"] < x["end"] and w["end"] - c["start"] > x["start"]]
            low = [w.get("word", "") for w in overlap if w.get("score") is not None and w["score"] < 0.5]
            dur = x["end"] - x["start"]
            cps = len(x["text"]) / max(dur, 0.001)
            flags = []
            if low:
                flags.append("⚠ dengarkan: " + ", ".join(low))
            if x.get("glued"):
                flags.append("ⓘ angka/simbol tanpa waktu: " + ", ".join(x["glued"]))
            if dur < 0.83:
                flags.append(f"pendek ({dur:.2f}s)")
            if cps > 20:
                flags.append(f"{cps:.0f} cps")
            print(f"{n:>3}  {x['start']:7.2f}  {x['end']:7.2f}  {x['source_text']} | {x['text']} | {'; '.join(flags)}")
        if not scores:
            print("⚠ Confidence WhisperX tidak tersedia untuk data ini; tidak ada tanda kata otomatis. Cek dengar seluruh cue terhadap audio.")
        else:
            print("⚠ Kata dengan confidence WhisperX < 0.50 ditandai; tetap dengarkan keseluruhan cue sebelum menyetujui.")
        glued = [t for x in cues for t in x.get("glued", [])]
        if glued:
            print(f"ⓘ {len(glued)} kata tanpa waktu (angka/simbol) menempel ke kata berwaktu terdekat: "
                  + ", ".join(glued))
        print("Render terkunci sampai cue ditinjau dan disetujui user.")
    print(f"{target.relative_to(project)}: {len(cues)} cue "
          f"({min(sizes)}-{max(sizes)} {unit}), {lang}->{c['translate']}, "
          f"kata terakhir: {edge['last_word']!r}, akhir kalimat: {'ya' if edge['sentence_end'] else 'TIDAK'}")
    return target


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("project", type=Path)
    ap.add_argument("clips", nargs="*", help="kosong = semua clip di selection.md")
    ap.add_argument("--show", action="store_true", help="cetak tabel cue untuk direview sebelum render")
    a = ap.parse_args()
    project = a.project.resolve()
    ids = [validate_clip_id(cid) for cid in a.clips] or list(parse_selection(project / "selection.md"))
    for cid in ids:
        build(project, cid, a.show)