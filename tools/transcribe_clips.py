"""WhisperX HANYA pada klip di selection.md, lalu in/out dirapikan ke batas kalimat.

Pakai:  .venv\\Scripts\\python.exe tools\\transcribe_clips.py projects\\<job>
transcript/words.json tetap berformat biasa (waktu absolut), berisi jendela di sekitar klip saja.
Jendela yang sudah pernah ditranskrip dipakai ulang, jadi menambah klip tidak menimpa klip lama.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

from common import cache_dirs, parse_selection, safe_path, update_selection
from transcribe import fmt, load_audio_window, read_hotwords, video_digest, write_json

PAD = 8.0   # detik ekstra di kiri-kanan klip
SNAP = 2.5  # jarak maksimum menarik in/out ke awal/akhir kalimat


def merge(windows):
    out = []
    for a, b in sorted(windows):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def covered(c, windows, duration):
    lo, hi = max(c["start"] - 2, 0), min(c["end"] + 2, duration)
    return any(a <= lo and hi <= b for a, b in windows)


def plan(old, clips, duration):
    """(jendela lama yang tetap dipakai, jendela baru yang harus ditranskrip)."""
    keep, todo = [list(w) for w in old], []
    need = [[max(c["start"] - PAD, 0), min(c["end"] + PAD, duration)]
            for c in clips if not covered(c, old, duration)]
    for a, b in merge(need):
        # Serap jendela yang bertumpang tindih supaya tidak ada kata ganda.
        while hits := [w for w in keep + todo if w[0] < b and a < w[1]]:
            for w in hits:
                (keep if w in keep else todo).remove(w)
                a, b = min(a, w[0]), max(b, w[1])
        todo.append([a, b])
    return keep, sorted(todo)


def snap(start, end, words, segments):
    """Tarik in/out ke batas kalimat (atau kata) terdekat tanpa memotong kata."""
    timed = [w for w in words if w.get("start") is not None and w.get("end") is not None and w["word"].strip()]
    if not timed:
        return start, end

    def near(sentences, t, fallback):
        best = min(sentences, key=lambda v: abs(v - t), default=None)
        return best if best is not None and abs(best - t) <= SNAP else min(fallback, key=lambda v: abs(v - t))

    first = near([s["start"] for s in segments], start, [w["start"] for w in timed])
    last = near([s["end"] for s in segments], end, [w["end"] for w in timed])
    if last <= first:
        return start, end
    lo = max(first - 0.1, max((w["end"] for w in timed if w["end"] <= first), default=0.0), 0.0)
    hi = min(last + 0.25, min((w["start"] for w in timed if w["start"] >= last), default=last + 0.25))
    lo, hi = math.floor(lo * 1000 + 1e-6) / 1000, math.ceil(hi * 1000 - 1e-6) / 1000
    for _ in range(10):  # WhisperX kadang punya kata bertumpang tindih
        inside_in = [w["start"] for w in timed if w["start"] < lo < w["end"]]
        inside_out = [w["end"] for w in timed if w["start"] < hi < w["end"]]
        if not inside_in and not inside_out:
            break
        lo = math.floor(min(inside_in) * 1000 + 1e-6) / 1000 if inside_in else lo
        hi = math.ceil(max(inside_out) * 1000 - 1e-6) / 1000 if inside_out else hi
    return lo, hi


def clock(t):
    hours, ms = divmod(round(t * 1000), 3_600_000)
    minutes, ms = divmod(ms, 60000)
    return f"{hours:02d}:{minutes:02d}:{ms / 1000:06.3f}"


def run_windows(video, windows, a, language, hotwords):
    """WhisperX per jendela, model dimuat sekali. Return (parts, language, device)."""
    cache_dirs()
    import torch
    import whisperx

    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu":
        print("PERINGATAN: CUDA tidak tersedia, memakai CPU (jauh lebih lambat)", file=sys.stderr)
    asr = whisperx.load_model(a.model, device, compute_type=a.compute, language=language, vad_method="silero",
                              asr_options={"beam_size": 1, "best_of": 1,
                                           **({"hotwords": hotwords} if hotwords else {})})
    aligner, parts, full_audio = None, [], None
    for start, end in windows:
        try:
            chunk = load_audio_window(video, start, end)
        except RuntimeError:
            from transcribe import slice_audio
            if full_audio is None:
                full_audio = whisperx.load_audio(str(video))
            chunk = slice_audio(full_audio, start, end)
        result = asr.transcribe(chunk, batch_size=a.batch_size, language=language)
        language = language or result["language"]
        words, segments = [], []
        if result["segments"]:
            try:
                aligner = aligner or whisperx.load_align_model(language_code=language, device=device)
                aligned = whisperx.align(result["segments"], aligner[0], aligner[1], chunk, device,
                                         return_char_alignments=False)
            except Exception as exc:
                sys.exit(f"Gagal alignment bahasa {language!r} ({type(exc).__name__}: {exc}). "
                         "Coba --language en/id/ja.")

            def shift(value):
                return None if value is None else round(value + start, 3)

            for s in aligned["segments"]:
                segments.append({"start": shift(s["start"]), "end": shift(s["end"]), "text": s["text"].strip()})
                for w in s.get("words", []):
                    score = {"score": w["score"]} if isinstance(w.get("score"), (int, float)) else {}
                    words.append({"word": w.get("word", ""), "start": shift(w.get("start")),
                                  "end": shift(w.get("end")), **score})
        parts.append({"range": [start, end], "words": words, "segments": segments})
        print(f"transkrip {fmt(start)}-{fmt(end)}: {len(words)} kata", flush=True)
    return parts, language, device


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", type=Path)
    ap.add_argument("--model", default="large-v3")
    ap.add_argument("--compute", default="int8")
    ap.add_argument("--language", default=None)
    ap.add_argument("--hotwords", default=None, help="default: hotwords.txt di folder project")
    ap.add_argument("--batch-size", type=int, default=8)
    a = ap.parse_args(argv)

    project = a.project.resolve()
    selection = project / "selection.md"
    clips = parse_selection(selection)
    if any(c["title"] == "Teks hook user" for c in clips.values()):
        sys.exit("selection.md masih berisi contoh template; isi dulu dengan klip pilihan.")
    duration = json.loads(safe_path(project, "source", "meta.json").read_text(encoding="utf-8"))["duration"]
    late = [cid for cid, c in clips.items() if c["start"] >= duration]
    if late:
        sys.exit(f"{', '.join(late)}: 'in' melewati durasi video {duration}s")
    video = safe_path(project, "source", "video.mp4")
    hotwords = read_hotwords(project, a.hotwords)
    lang_file = project / "transcript" / "lang.txt"
    language = (a.language or next((c["lang"] for c in clips.values() if c["lang"] != "auto"), None)
                or (lang_file.read_text(encoding="utf-8").strip() if lang_file.exists() else None) or None)

    started = time.perf_counter()
    sha = video_digest(video)
    words_file = safe_path(project, "transcript", "words.json")
    try:
        old = json.loads(words_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    source = old.get("source") or {}
    reusable = ((source.get("sha256"), source.get("model"), source.get("compute"), source.get("hotwords"))
                == (sha, a.model, a.compute, hotwords) and language in (None, old.get("language")))
    if reusable and source.get("range") is None:
        print("Transkrip penuh sudah ada dan masih cocok; tidak perlu transkrip ulang.")
        return
    old_parts = old.get("parts", []) if reusable else []
    old_windows = [p["range"] for p in old_parts]
    keep, todo = plan(old_windows, list(clips.values()), duration)
    fresh = [cid for cid, c in clips.items() if not covered(c, old_windows, duration)]
    if not todo:
        print("Semua klip sudah tercakup transkrip sebelumnya.")
        return

    new_parts, language, device = run_windows(video, todo, a, language or old.get("language"), hotwords)
    parts = sorted([p for p in old_parts if p["range"] in keep] + new_parts, key=lambda p: p["range"])
    words = [w for p in parts for w in p["words"]]
    segments = [{"id": i, **{k: s[k] for k in ("start", "end", "text")}}
                for i, s in enumerate((s for p in parts for s in p["segments"]), 1)]
    timed = [w for w in words if w["start"] is not None]
    if not timed:
        sys.exit("tidak ada kata bertimestamp di rentang klip; cek in/out")
    if any(x["start"] > y["start"] for x, y in zip(timed, timed[1:])):
        write_json(words_file.with_name("raw_error.json"), {"parts": parts})
        sys.exit("urutan waktu kata tidak naik; words.json tidak diubah (lihat transcript/raw_error.json)")

    words_file.parent.mkdir(exist_ok=True)
    lang_file.write_text(language + "\n", encoding="utf-8")
    md = [f"# Transkrip jendela klip ({language}, {len(timed)} kata)", "", "Waktu absolut dari awal video.", ""]
    md += [f"[{s['id']}] {fmt(s['start'])}-{fmt(s['end'])}  {s['text']}" for s in segments]
    words_file.with_name("transcript.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    write_json(words_file, {"model": a.model, "compute": a.compute, "device": device, "language": language,
                            "timed_words": len(timed), "words": words, "segments": segments, "parts": parts,
                            "seconds": {"total": round(time.perf_counter() - started, 2)},
                            "source": {"sha256": sha, "model": a.model, "compute": a.compute,
                                       "language": language, "range": "clips", "beam_size": 1,
                                       "batch_size": a.batch_size, "hotwords": hotwords}})

    for cid in fresh:
        c = clips[cid]
        new_in, new_out = snap(c["start"], c["end"], words, segments)
        if (new_in, new_out) != (c["start"], c["end"]):
            update_selection(selection, cid, {"in": clock(new_in), "out": clock(new_out)})
        said = " ".join(w["word"].strip() for w in timed if new_in <= w["start"] < new_out)
        print(f"{cid}: in {c['in']} -> {clock(new_in)}, out {c['out']} -> {clock(new_out)}\n   teks: {said}")
    print(f"Selesai dalam {time.perf_counter() - started:.0f} detik. Lanjut: build_subs.py --show.")


if __name__ == "__main__":
    main()
