"""selection.md + transcript/words.json -> captions/<clip>.ass (timing tidak diubah)."""
import argparse
import json
import sys
from pathlib import Path

from common import (ass_file, boundary_report, build_cues, parse_selection, read_translation,
                    safe_path, split_layout, validate_clip_id)


def render_inputs(project: Path, clip_id: str):
    """(cues, clip, lang, teks .ass) yang diharapkan dari input saat ini; murni, tanpa menulis file.

    Dipakai build() untuk menulis .ass dan approve_cues/render_clip untuk memastikan
    .ass di disk masih persis hasil input sekarang (approval tidak basi).
    """
    validate_clip_id(clip_id)
    project = Path(project).resolve()
    clips = parse_selection(project / "selection.md")
    if clip_id not in clips:
        sys.exit(f"{clip_id} tidak ada di selection.md (ada: {', '.join(clips)})")
    c = clips[clip_id]
    data = json.loads(safe_path(project, "transcript", "words.json").read_text(encoding="utf-8"))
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

    # Dimensi sumber untuk layout letterbox (`fit`); tanpa meta, ass_file
    # memakai asumsi 1920x1080.
    src_w = src_h = None
    meta = {}
    meta_path = safe_path(project, "source", "meta.json")
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except ValueError:
            meta = {}
        if meta:
            if c["crop"] == "fit" or meta.get("width") is not None or meta.get("height") is not None:
                w, h = meta.get("width"), meta.get("height")
                if not (isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0):
                    raise ValueError(f"meta.json: width/height harus integer positif (sekarang {w!r}x{h!r})")
            duration = meta.get("duration")
            if isinstance(duration, (int, float)) and c["end"] > duration + 0.05:
                raise ValueError(f"{clip_id}: out {c['end']}s melewati durasi sumber {duration}s")
            src_w, src_h = meta.get("width"), meta.get("height")
    split = {}
    if c["crop"] == "split":
        if not (src_w and src_h):
            raise ValueError("crop: split butuh width/height di source/meta.json")
        layout = split_layout(c, meta)
        split = {"title_margin": layout["title_margin"], "title_end": c["end"] - c["start"],
                 "labels": layout["labels"]}
    ass_text = ass_file(cues, c["title"], c["comment"],
                        show_comment=c["show_comment"] == "yes",
                        crop=c["crop"], source_width=src_w, source_height=src_h,
                        credit=c.get("credit", ""),
                        cap_margin=c["cap_margin"],
                        highlight="off" if translate and c["highlight"] == "word" else c["highlight"],
                        font=c.get("font") or "Arial",
                        font_size=int(c["font_size"]) if c.get("font_size") else 78, **split)
    return cues, c, lang, edge, ass_text


STALE_ASS = ("captions/<clip>.ass tidak cocok dengan input sekarang (selection/words/translate/meta "
             "berubah). Jalankan build_subs.py lagi lalu tampilkan --show dan minta persetujuan ulang.")


def current_ass_text(project: Path, clip_id: str) -> str:
    """Teks .ass yang diharapkan dari input saat ini (tanpa menulis file)."""
    return render_inputs(project, clip_id)[4]


def ass_error(project: Path, clip_id: str):
    """None bila .ass di disk persis hasil input sekarang; selain itu pesan penolakan."""
    ass = safe_path(project, "captions", f"{clip_id}.ass")
    if not ass.exists():
        return f"{clip_id}: .ass belum ada; jalankan build_subs.py --show dulu"
    if ass.read_text(encoding="utf-8") != current_ass_text(project, clip_id):
        return f"{clip_id}: {STALE_ASS}"
    return None


def validate_ass(project: Path, clip_id: str) -> None:
    problem = ass_error(project, clip_id)
    if problem:
        sys.exit(problem)


def build(project: Path, clip_id: str, show: bool = False) -> Path:
    project = Path(project).resolve()
    cues, c, lang, edge, ass_text = render_inputs(project, clip_id)
    data = json.loads(safe_path(project, "transcript", "words.json").read_text(encoding="utf-8"))
    translate = c["translate"] not in ("none", "", "-")

    project.joinpath("captions").mkdir(exist_ok=True)
    target = safe_path(project, "captions", f"{clip_id}.ass")
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.write_text(ass_text, encoding="utf-8")
    tmp.replace(target)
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