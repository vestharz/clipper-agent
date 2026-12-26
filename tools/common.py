"""Urutkan kata hasil alignment menjadi baris frasa bahasa Inggris/Indonesia."""
import hashlib
import json
import math
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE_VARS = (("HF_HOME", "huggingface"), ("TORCH_HOME", "torch"), ("UV_CACHE_DIR", "uv"))


def cache_dirs():
    """Model/cache di <workspace>/cache, bukan ~/.cache; dipanggil saat import agar tool baru ikut aman."""
    for var, name in CACHE_VARS:
        os.environ.setdefault(var, str(ROOT / "cache" / name))


cache_dirs()

KEYS = ("in", "out", "title", "comment", "credit", "crop", "lang", "translate", "show_comment",
        "cap_margin", "highlight", "font", "font_size",
        "cam", "game", "game2", "game2_in", "label", "label2")


CLIP_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def validate_clip_id(clip_id):
    """ID clip hanya boleh [A-Za-z0-9_-]; dipakai sebagai bagian path file."""
    if not isinstance(clip_id, str) or not CLIP_ID_RE.fullmatch(clip_id):
        raise ValueError(f"clip_id tidak aman: {clip_id!r} (hanya A-Z, a-z, 0-9, _ dan -)")
    return clip_id


def safe_path(base, *parts):
    """Path di bawah `base`; tolak hasil resolve() yang keluar dari base (path traversal)."""
    base = Path(base).resolve()
    target = base.joinpath(*parts).resolve()
    if not target.is_relative_to(base):
        raise ValueError(f"path di luar project: {target}")
    return target


def parse_fps(value):
    """'30000/1001' | '25' | None -> float; nilai rusak/penyebut 0 -> 0.0."""
    try:
        num, _, den = str(value or "").partition("/")
        den_f = float(den) if den else 1.0
        return float(num) / den_f if den_f else 0.0
    except (TypeError, ValueError):
        return 0.0


def parse_time(value):
    """'72.4' | '1:12.4' | '00:01:12.400' -> detik (float)."""
    parts = value.strip().split(":")
    if len(parts) == 1:
        return float(parts[0])
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    h, m, s = parts
    return int(h) * 3600 + int(m) * 60 + float(s)


def update_selection(path: Path, clip_id: str, values: dict) -> None:
    """Ganti/tambah baris 'key: value' di blok '## clip_id'; nilai None = hapus barisnya."""
    data = path.read_bytes().decode("utf-8")
    eol = "\r\n" if "\r\n" in data else "\n"
    lines = data.splitlines()
    has_fence = any(line.strip().startswith("```") for line in lines)
    in_fence, start, end = False, None, len(lines)
    for i, line in enumerate(lines):
        text = line.strip()
        if text.startswith("```"):
            in_fence = not in_fence
            if start is not None:
                end = i
                break
        elif (in_fence or not has_fence) and text.startswith("## "):
            if start is not None:
                end = i
                break
            if text[3:].strip() == clip_id:
                start = i
    if start is None:
        raise ValueError(f"blok '## {clip_id}' tidak ada di {path}")
    block = [line for line in lines[start + 1:end] if line.partition(":")[0].strip().lower() not in values]
    blank = []
    while block and not block[-1].strip():
        blank.append(block.pop())
    block += [f"{key}: {value}" for key, value in values.items() if value is not None]
    lines[start + 1:end] = block + blank
    path.write_bytes((eol.join(lines) + eol).encode("utf-8"))


def parse_selection(path):
    """Blok '## clip01' berisi baris 'key: value'. Return {clip_id: dict}.

    Bila file memakai pagar kode (```), hanya isi di dalam pagar yang
    dibaca — baris penjelasan sesudah pagar tidak boleh menimpa nilai
    (mis. kalimat yang dimulai 'Crop: ...'). File tanpa pagar dibaca
    utuh seperti sebelumnya.
    """
    raw_lines = Path(path).read_text(encoding="utf-8").splitlines()
    has_fence = any(l.strip().startswith("```") for l in raw_lines)
    clips, current, in_fence = {}, None, False
    for raw in raw_lines:
        if raw.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if has_fence and not in_fence:
            continue
        line = raw.strip()
        if line.startswith("## "):
            current = validate_clip_id(line[3:].strip())
            if current in clips:
                raise ValueError(f"blok '## {current}' duplikat di {path}")
            clips[current] = {}
            continue
        if current and not line.startswith("#") and ":" in line:
            key, _, value = line.partition(":")
            key = key.strip().lower()
            if key in KEYS:
                if key not in ("title", "comment", "credit", "label", "label2"):
                    value = re.split(r"\s+#", value, maxsplit=1)[0]
                clips[current][key] = value.strip()
    if not clips:
        raise ValueError(f"tidak ada blok '## clip' di {path}")
    for cid, c in clips.items():
        if "in" not in c or "out" not in c:
            raise ValueError(f"{cid}: butuh 'in' dan 'out'")
        try:
            c["start"], c["end"] = parse_time(c["in"]), parse_time(c["out"])
        except ValueError as exc:
            raise ValueError(f"{cid}: waktu in/out tidak valid: {c['in']} - {c['out']}") from exc
        if not (math.isfinite(c["start"]) and math.isfinite(c["end"])):
            raise ValueError(f"{cid}: waktu in/out harus angka berhingga")
        if not (0 <= c["start"] < c["end"]):
            raise ValueError(f"{cid}: waktu harus berhingga, in >= 0, dan out harus setelah in")
        c.setdefault("crop", "center")
        c.setdefault("lang", "auto")
        c.setdefault("translate", "none")
        c.setdefault("show_comment", "no")
        c.setdefault("title", "")
        c.setdefault("comment", "")
        c.setdefault("credit", "")
        c.setdefault("highlight", "word")
        show = str(c.get("show_comment", "no")).strip().lower()
        if show in ("yes", "true", "ya", "y", "1", "on"):
            c["show_comment"] = "yes"
        elif show in ("", "no", "false", "tidak", "n", "0", "off"):
            c["show_comment"] = "no"
        else:
            raise ValueError(f"{cid}: show_comment harus yes/no (diterima: yes/true/ya/y/1/on atau no/false/tidak/n/0/off)")
        c.setdefault("cap_margin", "560")
        if c["crop"] not in ("center", "left", "right", "fit", "auto", "autoframe", "split"):
            try:
                if not math.isfinite(float(c["crop"])):
                    raise ValueError
            except ValueError:
                raise ValueError(f"{cid}: crop harus center, left, right, fit, auto, autoframe, split, atau koordinat X piksel") from None
        if c["translate"] not in ("none", "", "-", "id", "en"):
            raise ValueError(f"{cid}: translate harus none, id, atau en")
        if c["highlight"] not in ("word", "pop", "off"):
            raise ValueError(f"{cid}: highlight harus word, pop, atau off")
        try:
            margin = int(c["cap_margin"])
        except ValueError:
            raise ValueError(f"{cid}: cap_margin harus angka piksel (0-900)") from None
        # Sisakan ruang untuk judul dan blok komentar/kredit di atas caption.
        if not 0 <= margin <= 900:
            raise ValueError(f"{cid}: cap_margin harus angka piksel (0-900)")
        c["cap_margin"] = margin
        if c.get("font") and not re.fullmatch(r"[\w \-]{1,64}", c["font"]):
            raise ValueError(f"{cid}: font harus 1-64 huruf/angka/spasi/'-'/\"_\" (tanpa koma/titik dua)") from None
        if c.get("font_size"):
            try:
                size = int(c["font_size"])
            except ValueError:
                raise ValueError(f"{cid}: font_size harus angka (1-300)") from None
            if not 1 <= size <= 300:
                raise ValueError(f"{cid}: font_size harus angka (1-300)")
            c["font_size"] = size
    return clips


def ass_time(seconds):
    """Detik -> 'h:mm:ss.cc' untuk file .ass."""
    whole, cs = divmod(round(max(seconds, 0.0) * 100), 100)
    h, rest = divmod(whole, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def ass_text(text):
    """Brace adalah override ASS; kurung kurawal diganti agar caption aman."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", "\\N")


SENTENCE_END = (".", "!", "?", "。", "！", "？", "…")

# White untuk teks biasa; kuning (sama dengan judul) untuk kata yang sudah diucapkan.
WHITE = r"{\c&H00FFFFFF&}"
# Animasi pop-in cepat (100% -> 112% -> 100% dalam 160 ms) saat cue muncul.
POP = r"{\t(0,80,\fscx112\fscy112)\t(80,160,\fscx100\fscy100)}"


def karaoke_text(cue):
    """Tag \\k per kata memakai waktu WhisperX; kata berubah warna saat diucapkan."""
    words = cue["words"]
    # Jaga teks persis seperti cue, baik dengan spasi maupun tanpa spasi.
    sep = "" if "".join(w["word"] for w in words) == cue["text"] else " "
    parts = []
    for i, word in enumerate(words):
        nxt = words[i + 1]["start"] if i + 1 < len(words) else cue["end"]
        centis = max(round((nxt - word["start"]) * 100), 1)
        parts.append(rf"{{\k{centis}}}{ass_text(word['word'])}")
    return sep.join(parts)


def relative_words(rows, start):
    return [{"word": row["word"], "start": round(row["start"] - start, 3),
             "end": round(row["end"] - start, 3)} for row in rows]


def build_cues(words, start, end, lang="en", min_words=3, max_words=6, max_chars=44,
               max_gap=0.5, max_dur=4.0):
    """Gabung kata jadi cue 3-6 kata; utamakan potong di akhir kalimat, hindari kata yatim."""
    compact = lang == "zh"
    if compact:
        min_words, max_words, max_chars = 4, 14, 20
    sep = "" if compact else " "
    rows = []
    if lang == "ja":
        rows = [{"word": (w.get("word") or "").strip(), "start": max(w["start"], start),
                 "end": min(w["end"], end)} for w in words
                if w.get("start") is not None and w.get("end") is not None
                and (w.get("word") or "").strip() and min(w["end"], end) > max(w["start"], start)]
        return ja_cues(rows, start, max_gap, max_dur)
    # Token tanpa timestamp (angka/simbol dari WhisperX) menempel ke kata berwaktu
    # terdekat agar tidak hilang dari caption; waktunya ikut host, tanpa timing karangan.
    pending = []
    for w in words:
        text = (w.get("word") or "").strip()
        if w.get("start") is None or w.get("end") is None:
            if text:
                pending.append(text)
            continue
        ws, we = max(w["start"], start), min(w["end"], end)
        if text and we > ws:
            glued = pending
            rows.append({"word": sep.join(pending + [text]) if glued else text,
                         "start": ws, "end": we, "glued": glued})
            pending = []
        elif pending:
            pending = []  # host terdekat di luar rentang klip: ikut dibuang
    if pending and rows:
        rows[-1]["word"] = sep.join([rows[-1]["word"]] + pending)
        rows[-1]["glued"] = rows[-1].get("glued", []) + pending

    # 1) pecah di akhir kalimat atau jeda panjang
    chunks, cur = [], []
    for i, r in enumerate(rows):
        cur.append(r)
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        gap = (nxt["start"] - r["end"]) if nxt else 99.0
        if nxt is None or gap > max_gap or r["word"].endswith(SENTENCE_END):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)

    # 2) potongan < min_words tidak boleh berdiri sendiri: akhir kalimat ikut potongan
    #    sebelumnya, sisanya ("So", "And") ikut potongan sesudahnya. Langkah 3 memecah lagi.
    merged, carry = [], []
    for ch in chunks:
        ch = carry + ch
        carry = []
        if len(ch) >= min_words:
            merged.append(ch)
        elif merged and ch[-1]["word"].endswith(SENTENCE_END):
            merged[-1] = merged[-1] + ch
        else:
            carry = ch
    if carry:
        if merged:
            merged[-1] = merged[-1] + carry
        else:
            merged.append(carry)

    # 3) pecah potongan panjang jadi bagian yang hampir sama, tiap bagian tetap >= min_words
    groups = []
    for ch in merged:
        chars = sum(len(x["word"]) + 1 for x in ch)
        parts = max(-(-len(ch) // max_words), 1)
        if -(-chars // max_chars) > parts and len(ch) // -(-chars // max_chars) >= min_words:
            parts = -(-chars // max_chars)
        size, extra = divmod(len(ch), parts)
        pos = 0
        for k in range(parts):
            take = size + (1 if k < extra else 0)
            groups.append(ch[pos:pos + take])
            pos += take

    # 4) pecah grup di jeda diam panjang (>2 dtk antar kata): caption tidak
    #    boleh menggantung melewati diam panjang hanya karena pengelompokan
    #    kata. Hasil pecah boleh < min_words; waktu kata tidak berubah.
    split_groups = []
    for g in groups:
        part = [g[0]]
        for prev_w, w in zip(g, g[1:]):
            if w["start"] - prev_w["end"] > 2.0:
                split_groups.append(part)
                part = []
            part.append(w)
        split_groups.append(part)
    groups = split_groups

    cues = []
    for i, g in enumerate(groups):
        text = ("" if compact else " ").join(x["word"] for x in g)
        limit = groups[i + 1][0]["start"] if i + 1 < len(groups) else end
        # durasi minimum 0,6 s supaya cue pendek tidak berkedip, tapi tidak menabrak cue berikutnya
        cue_end = min(max(g[-1]["end"], g[0]["start"] + 0.6), limit, end)
        cues.append({"start": round(g[0]["start"] - start, 3),
                     "end": round(cue_end - start, 3),
                     "text": text,
                     "glued": [t for x in g for t in x.get("glued", [])],
                     "words": relative_words(g, start)})
    return cues


def ja_cues(rows, start, max_gap, max_dur):
    """Gabung frasa BudouX tanpa membelah token WhisperX."""
    if not rows:
        return []
    from itertools import accumulate
    try:
        import budoux
    except ImportError as exc:
        raise RuntimeError("caption Jepang butuh paket budoux (ada di requirements-test.txt; "
                           "pasang di .venv untuk caption JA)") from exc

    text = "".join(r["word"] for r in rows)
    phrases = budoux.load_default_japanese_parser().parse(text)
    cuts = set(accumulate(map(len, phrases)))
    # shortcut: target panjang/waktu lunak; satu frasa panjang tidak dibelah.
    units, lo, offset = [], 0, 0
    for hi, row in enumerate(rows, 1):
        offset += len(row["word"])
        if offset in cuts or row["word"].endswith(SENTENCE_END) or hi == len(rows):
            units.append({"text": "".join(r["word"] for r in rows[lo:hi]),
                          "start": rows[lo]["start"], "end": row["end"],
                          "words": relative_words(rows[lo:hi], start)})
            lo = hi

    cues = []
    cur = units[0].copy()
    for unit in units[1:]:
        if (cur["text"].endswith(SENTENCE_END) or unit["start"] - cur["end"] > max_gap
                or ((len(cur["text"] + unit["text"]) > 22 or unit["end"] - cur["start"] > max_dur)
                    and cur["end"] - cur["start"] >= 0.7)):
            cues.append(cur)
            cur = unit.copy()
        else:
            cur["text"] += unit["text"]
            cur["end"] = unit["end"]
            cur["words"] = cur["words"] + unit["words"]
    cues.append(cur)
    for cue in cues:
        for key in ("start", "end"):
            cue[key] = round(cue[key] - start, 3)
    return cues


def boundary_report(words, start, end):
    """Laporkan apakah potongan klip memotong kata, dan apakah kalimat terakhir selesai."""
    timed = [w for w in words if w.get("start") is not None and w.get("end") is not None and w["word"].strip()]
    cut_in = [w["word"].strip() for w in timed if w["start"] < start < w["end"]]
    cut_out = [w["word"].strip() for w in timed if w["start"] < end < w["end"]]
    last = [w for w in timed if w["end"] <= end + 0.001]
    last_word = last[-1]["word"].strip() if last else ""
    return {"cut_at_in": cut_in, "cut_at_out": cut_out,
            "last_word": last_word,
            "sentence_end": last_word.endswith(SENTENCE_END)}


def crop_box(width, height, spec):
    """Ambil kotak 9:16 dari frame sumber. spec: center|left|right|<piksel-x pusat>."""
    if spec in ("center", "left", "right"):
        center = {"center": width / 2, "left": width * 0.25, "right": width * 0.75}[spec]
    else:
        center = float(spec)
    cw, ch = 2 * round(height * 9 / 32), height
    if cw > width:  # sumber sangat sempit: crop vertikal agar rasio tetap 9:16
        cw, ch = width, 2 * round((width * 16 / 9) / 2)
    x = min(max(round(center - cw / 2), 0), width - cw)
    y = (height - ch) // 2
    if cw <= 0 or ch <= 0 or width <= 0 or height <= 0:
        raise ValueError(f"dimensi crop tidak valid: cw={cw} ch={ch} width={width} height={height}")
    for name, val in (("x", x), ("y", y)):
        if val < 0:
            raise ValueError(f"crop {name} negatif: {val}")
    return cw, ch, x, y


SPLIT_CAM_MIN, SPLIT_CAM_MAX = 560, 720  # tinggi panel webcam di kanvas 1920


def parse_box(value, name):
    """'x,y,lebar,tinggi' dalam piksel video sumber -> tuple int."""
    try:
        x, y, w, h = (int(part) for part in str(value).split(","))
    except ValueError:
        raise ValueError(f"{name} harus x,y,lebar,tinggi (angka piksel), bukan {value!r}") from None
    if x < 0 or y < 0 or w < 32 or h < 32:
        raise ValueError(f"{name} tidak valid: {value!r} (x,y >= 0; lebar,tinggi >= 32)")
    return x, y, w, h


def cover_crop(box, out_w, out_h):
    """Potongan terbesar berasio out_w:out_h DI DALAM kotak user -> (w, h, x, y), semua genap.

    Tidak pernah mengambil piksel di luar kotak, jadi webcam yang tidak ikut
    dikotaki tidak bisa bocor ke panel game.
    """
    x, y, w, h = box
    x0, y0 = x + x % 2, y + y % 2
    w, h = (x + w - x0) // 2 * 2, (y + h - y0) // 2 * 2
    cw, ch = w, h
    if w * out_h > h * out_w:
        cw = h * out_w // out_h // 2 * 2
    else:
        ch = w * out_h // out_w // 2 * 2
    return cw, ch, x0 + (w - cw) // 4 * 2, y0 + (h - ch) // 4 * 2


def split_layout(c, meta):
    """`crop: split`: webcam di atas, 1-2 gameplay di bawahnya, kanvas 1080x1920."""
    width, height = meta["width"], meta["height"]
    boxes = []
    for name in ("cam", "game", "game2"):
        if not c.get(name):
            if name == "game2":
                continue
            raise ValueError(f"crop: split butuh '{name}: x,y,lebar,tinggi'; jalankan pilih-layout.bat")
        x, y, w, h = parse_box(c[name], name)
        if x + w > width or y + h > height:
            raise ValueError(f"{name} {c[name]} keluar dari video {width}x{height}")
        boxes.append((x, y, w, h))
    # Tinggi panel cam mengikuti bentuk kotak webcam, supaya tidak di-zoom lagi.
    cam = boxes[0]
    cam_h = min(max(round(1080 * cam[3] / cam[2] / 2) * 2, SPLIT_CAM_MIN), SPLIT_CAM_MAX)
    rest = 1920 - cam_h
    heights = [cam_h, rest] if len(boxes) == 2 else [cam_h, rest // 4 * 2, rest - rest // 4 * 2]
    panels = [{"crop": cover_crop(box, 1080, h), "height": h, "input": 1 if i == 2 else 0}
              for i, (box, h) in enumerate(zip(boxes, heights))]
    game2_start = None
    if len(panels) == 3:
        game2_start = parse_time(c["game2_in"]) if c.get("game2_in") else c["start"]
        duration = meta.get("duration")
        if game2_start < 0 or (duration and game2_start + c["end"] - c["start"] > duration + 0.05):
            raise ValueError(f"game2_in {c.get('game2_in')} + durasi klip melewati durasi video {duration}s")
    labels = []
    if c.get("label"):
        labels.append((c["label"], cam_h + 90))
    if c.get("label2") and len(panels) == 3:  # selalu di bawah blok caption
        labels.append((c["label2"], max(cam_h + heights[1] + 24, 1920 - c.get("cap_margin", 560) + 24)))
    return {"cam_h": cam_h, "panels": panels, "game2_start": game2_start, "labels": labels,
            "title_margin": cam_h - 80}  # judul duduk di sambungan webcam-game


def split_filter(layout):
    """Filtergraph: crop + scale tiap panel lalu tumpuk -> [stack]."""
    panels = layout["panels"]
    main = [i for i, p in enumerate(panels) if p["input"] == 0]
    parts = [f"[0:v]split={len(main)}" + "".join(f"[s{i}]" for i in main)]
    for i, p in enumerate(panels):
        w, h, x, y = p["crop"]
        source = f"[s{i}]" if p["input"] == 0 else "[1:v]"
        parts.append(f"{source}crop={w}:{h}:{x}:{y},scale=1080:{p['height']}:flags=bicubic,setsar=1[p{i}]")
    parts.append("".join(f"[p{i}]" for i in range(len(panels))) + f"vstack=inputs={len(panels)}[stack]")
    return ";".join(parts)


def letterbox_margins(width=1920, height=1080):
    """MarginV (Cap, Note) untuk mode letterbox (`crop: fit`).

    `render_clip.py` menskalakan sumber ke dalam kanvas 1080x1920 lalu
    mem-pad di tengah, jadi area video berbagi=(1920-disp_h)/2 .. +disp_h.
    Posisi dihitung relatif terhadap tepi gambar, bukan angka tetap dari
    dasar layar:
    - Caption (`Cap`, Alignment=8/atas-tengah): MarginV = tepi bawah video
      + 24px, jadi blok caption selalu mulai tepat 24px di bawah gambar
      untuk cue satu maupun dua baris (Alignment atas menambatkan tepi
      ATAS blok, bukan bawahnya). Untuk 16:9 tepi bawah video di y=1264,
      jadi MarginV=1288. Blok dua baris (±190px) berakhir di y≈1478,
      di atas garis 78% layar (y=1497).
    - Komentar dan kredit (style `Note`, Alignment=8) ditaruh di pita atas,
      di antara judul (MarginV=240) dan tepi atas gambar.
    Return None bila penempatan itu tidak muat (pita terlalu sempit, atau
    blok dua baris tidak berakhir di atas 78% layar — sumber sudah
    mendekati 9:16) — layout crop penuh dipakai apa adanya.
    """
    if not isinstance(width, int) or not isinstance(height, int) or width <= 0 or height <= 0:
        raise ValueError(f"dimensi sumber harus integer positif: {width!r}x{height!r}")
    canvas_w, canvas_h = 1080, 1920
    scale = min(canvas_w / width, canvas_h / height)
    disp_h = 2 * round(height * scale / 2)  # ffmpeg: force_divisible_by=2
    video_top = (canvas_h - disp_h) // 2
    video_bottom = video_top + disp_h
    caption_h = 190  # maks 2 baris @fontsize 78 (±95px/baris)
    cap_top = video_bottom + 24  # jarak minimal dari tepi bawah gambar
    if (video_top < 200 or cap_top + caption_h > int(canvas_h * 0.78)):
        return None
    note_margin = 240 + (video_top - 240) // 2
    return cap_top, note_margin


def ass_file(cues, title="", comment="", show_comment=False, title_seconds=3.5,
             crop="center", source_width=None, source_height=None, credit="",
             cap_margin=560, highlight="word", title_margin=240, title_end=None, labels=(),
             font="Arial", font_size=78):
    # Default (crop penuh): Cap MarginV 560 menaruh teks di ~65-70% tinggi
    # frame 1920; Note/kredit di atasnya (800) agar tidak menutup muka.
    # Letterbox (`fit`): caption Alignment=8 dengan MarginV = tepi bawah
    # gambar + 24px (relatif, bukan angka tetap dari dasar layar);
    # komentar/kredit di pita atas (Alignment 8, MarginV ~448 untuk 16:9).
    cap_align, note_margin, note_align = 2, max(cap_margin + 240, 800), 2
    if crop == "fit":
        margins = letterbox_margins(source_width or 1920, source_height or 1080)
        if margins:
            cap_margin, note_margin = margins
            cap_align = note_align = 8
    head = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        # kuning = &HBBGGRR. MarginV caption default 560; letterbox: lihat letterbox_margins.
        # Primary = kuning (aktif saat \\k), Secondary = putih (sebelum diucapkan); tanpa \\k teks tetap putih.
        f"Style: Cap,{font},{font_size},&H0000E5FF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,1,0,1,7,3,{cap_align},60,60,{cap_margin},1",
        # Judul selalu 12,5% dari atas; komentar/kredit di atas caption (crop) atau di pita atas (letterbox).
        f"Style: Title,{font},66,&H0000E5FF,&H0000E5FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,3,6,0,8,55,55,{title_margin},1",
        f"Style: Note,{font},40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,3,5,0,{note_align},55,55,{note_margin},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    if labels:
        head.insert(head.index("[Events]") - 1,
                    f"Style: Label,{font},40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,"
                    "-1,0,0,0,100,100,0,0,3,8,0,7,34,34,0,1")
    events = []
    persist = title_seconds if title_end is None else title_end
    for text, margin in labels:
        events.append(f"Dialogue: 1,{ass_time(0)},{ass_time(persist)},Label,,0,0,{margin},,{ass_text(text)}")
    if title:
        events.append(f"Dialogue: 1,{ass_time(0)},{ass_time(persist)},Title,,0,0,0,,{ass_text(title)}")
    # Komentar dan kredit berbagi style Note, ditumpuk vertikal dalam satu
    # event (\N) supaya tidak saling menimpa; tampil bersama judul.
    note_lines = []
    if comment and show_comment:
        note_lines.append(ass_text(comment))
    if credit:
        note_lines.append(ass_text(credit))
    if note_lines:
        sep = "\\N"
        events.append(f"Dialogue: 1,{ass_time(0)},{ass_time(title_seconds)},Note,,0,0,0,,{sep.join(note_lines)}")
    for c in cues:
        use_k = highlight in ("word", "pop") and c.get("words") and c.get("source_text", c["text"]) == c["text"]
        body = karaoke_text(c) if use_k else WHITE + ass_text(c["text"])
        if highlight == "pop":
            body = POP + body
        events.append(f"Dialogue: 0,{ass_time(c['start'])},{ass_time(c['end'])},Cap,,0,0,0,,{body}")
    if not events:
        raise ValueError("tidak ada cue maupun judul untuk ditulis")
    return "\n".join(head + events) + "\n"


def read_translation(path):
    lines = [l.strip() for l in Path(path).read_text(encoding="utf-8").splitlines()]
    return [l for l in lines if l]


_LARGE_HASH_BYTES = 10 * 1024 * 1024  # 10 MiB: pakai cache sidecar hanya untuk file besar
_EDGE_BYTES = 65536


def _edge_digest(path: Path, size: int) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        h.update(handle.read(_EDGE_BYTES))
        if size > _EDGE_BYTES:
            handle.seek(max(0, size - _EDGE_BYTES))
            h.update(handle.read(_EDGE_BYTES))
    return h.hexdigest()


def fast_sha256(path: Path) -> str:
    """SHA-256 cepat berbasis C (file_digest) + cache sidecar untuk file >= 10 MiB."""
    p = Path(path)
    st = p.stat()
    if st.st_size < _LARGE_HASH_BYTES:
        with open(p, "rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    cache_file = p.with_name(f".{p.name}.sha256.json")
    edge = _edge_digest(p, st.st_size)
    try:
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
        if (cached.get("size") == st.st_size and cached.get("mtime_ns") == st.st_mtime_ns
                and cached.get("edge") == edge and isinstance(cached.get("sha256"), str)):
            return cached["sha256"]
    except (OSError, ValueError):
        pass
    with open(p, "rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    try:
        tmp = cache_file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"size": st.st_size, "mtime_ns": st.st_mtime_ns,
                                   "edge": edge, "sha256": digest}), encoding="utf-8")
        tmp.replace(cache_file)
    except OSError:
        pass
    return digest


if __name__ == "__main__":
    # self-check cepat: waktu, escaping, crop, cue
    assert parse_time("1:12.5") == 72.5 and parse_time("00:01:12.400") == 72.4
    assert ass_time(72.4) == "0:01:12.40"
    assert "(" in ass_text("a{b}c")
    assert crop_box(1920, 1080, "center")[:2] == (608, 1080)
    assert crop_box(1080, 1920, "center") == (1080, 1920, 0, 0)
    assert crop_box(1000, 1080, "center")[1] <= 1080
    assert crop_box(500, 1080, "center")[1] == 888
    assert crop_box(1920, 1080, "left")[2] == 176 and crop_box(1920, 1080, "9999")[2] == 1312
    # letterbox (`fit`): Cap Alignment=8 di tepi bawah gambar+24 (1288 utk 16:9,
    # blok 2 baris berakhir y=1478 < 78% layar=1497), Note di pita atas (8, 448).
    assert letterbox_margins(1920, 1080) == (1288, 448)
    assert letterbox_margins(1920, 1080)[0] + 190 <= int(1920 * 0.78)
    assert letterbox_margins(1080, 1080) is None  # blok 2 baris melewati 78%: fallback
    assert letterbox_margins(1080, 1920) is None  # tak ada pita: fallback crop penuh
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        fenced = Path(td) / "selection.md"
        fenced.write_text("```text\n## clip01\nin: 00:00:00.000\nout: 00:00:10.000\n"
                          "crop: fit\n```\nCrop: penjelasan sesudah pagar\n", encoding="utf-8")
        assert parse_selection(fenced)["clip01"]["crop"] == "fit"
        plain = Path(td) / "plain.md"
        plain.write_text("## clip01\nin: 00:00:00.000\nout: 00:00:10.000\ncrop: left\n",
                         encoding="utf-8")
        assert parse_selection(plain)["clip01"]["crop"] == "left"
    fit_ass = ass_file([{"start": 0.0, "end": 1.0, "text": "uji"}],
                       crop="fit", source_width=1920, source_height=1080)
    assert ",8,60,60,1288,1" in fit_ass and ",8,55,55,448,1" in fit_ass, fit_ass
    plain_ass = ass_file([{"start": 0.0, "end": 1.0, "text": "uji"}], crop="center")
    assert ",2,60,60,560,1" in plain_ass and ",2,55,55,800,1" in plain_ass, plain_ass
    noted = ass_file([{"start": 0.0, "end": 1.0, "text": "uji"}], "Judul", "komentar",
                     True, credit="NASA Goddard Space Flight Center")
    assert "komentar\\NNASA Goddard Space Flight Center" in noted, noted
    assert "komentar" not in ass_file([{"start": 0.0, "end": 1.0, "text": "uji"}],
                                     "Judul", "komentar", False), "show_comment=no"
    words = [{"word": w, "start": i * 0.3, "end": i * 0.3 + 0.25}
             for i, w in enumerate("satu dua tiga empat lima enam tujuh".split())]
    # 3-6 kata per cue, tidak ada kata yatim, utamakan potong di akhir kalimat
    text = "one two three four five six seven. eight nine ten eleven twelve thirteen fourteen fifteen"
    long = [{"word": w, "start": i * 0.3, "end": i * 0.3 + 0.25} for i, w in enumerate(text.split())]
    lc = build_cues(long, 0.0, 99)
    counts = [len(c["text"].split()) for c in lc]
    assert all(3 <= n <= 6 for n in counts), [c["text"] for c in lc]
    assert "seven." in [c["text"].split()[-1] for c in lc], [c["text"] for c in lc]
    for a, b in zip(lc, lc[1:]):  # cue tidak menabrak cue berikutnya
        assert a["end"] <= b["start"] + 0.001, (a, b)
    so = [{"word": w, "start": i * 0.3 + (0.8 if i else 0), "end": i * 0.3 + (0.8 if i else 0) + 0.25}
          for i, w in enumerate("So everything you do is related to water.".split())]
    assert all(len(c["text"].split()) >= 3 for c in build_cues(so, 0, 99)), build_cues(so, 0, 99)
    # jeda diam panjang di dalam grup memecah cue (caption hanya saat ada suara)
    gapw = [{"word": "This?", "start": 0.0, "end": 0.3}, {"word": "Yes.", "start": 0.4, "end": 0.7},
            {"word": "bit.", "start": 4.6, "end": 4.9}, {"word": "By", "start": 5.5, "end": 5.7},
            {"word": "what?", "start": 5.8, "end": 6.1}]
    gc = build_cues(gapw, 0, 99)
    assert [c["text"] for c in gc] == ["This? Yes.", "bit. By what?"], gc
    assert gc[0]["end"] <= 0.7 + 0.001 and gc[1]["start"] == 4.6, gc
    cues = build_cues(words, 0.0, 2.1)
    assert cues and all(c["end"] > c["start"] for c in cues), cues
    part = build_cues(words, 0.6, 1.2)  # kata di luar rentang dibuang, waktu relatif ke in
    assert part[0]["start"] == 0.0 and part[-1]["end"] <= 0.6, part
    rep = boundary_report(long, 0.0, 4.4)
    assert rep["sentence_end"] is False and rep["cut_at_out"], rep
    assert boundary_report(long, 0.0, 2.0)["cut_at_out"] == ["seven."], boundary_report(long, 0.0, 2.0)
    assert build_cues([{"word": "こん", "start": 0, "end": .2}, {"word": "にちは", "start": .2, "end": .5}],
                      0, 1, lang="ja")[0]["text"] == "こんにちは"
    # ja: cue tidak boleh memotong frasa BudouX; waktu dari token pertama/terakhir
    s = "ウィキメディア財団の活動をほんの1分でお伝えしました。今日は天気がとても良いですね。"
    jt = [{"word": ch, "start": i * 0.1, "end": i * 0.1 + 0.08} for i, ch in enumerate(s)]
    import budoux
    bounds, pos = {0}, 0
    for ph in budoux.load_default_japanese_parser().parse(s):
        pos += len(ph)
        bounds.add(pos)
    jc, pos = build_cues(jt, 0, 99, lang="ja"), 0
    assert "".join(c["text"] for c in jc) == s, jc
    for c in jc:
        assert pos in bounds, (c, "cue mulai di tengah frasa")
        assert c["start"] == round(jt[pos]["start"], 3), c
        pos += len(c["text"])
        assert pos in bounds and c["end"] == round(jt[pos - 1]["end"], 3), c
    assert any(c["text"].endswith("。") for c in jc[:-1]), jc
    print("common.py ok")
