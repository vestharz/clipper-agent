"""WhisperX: timestamp per kata dari source/video.mp4 -> transcript/."""
import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

# Model (5 GB) disimpan di D, bukan di C. Harus diset sebelum torch/whisperx diimpor.
ROOT = Path(__file__).resolve().parents[1]
CACHE_VARS = (("HF_HOME", "huggingface"), ("TORCH_HOME", "torch"), ("UV_CACHE_DIR", "uv"))


def cache_dirs():
    for var, name in CACHE_VARS:
        os.environ.setdefault(var, str(ROOT / "cache" / name))


def video_digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def transcript_source(project):
    """Fingerprint video+opsi ASR yang tersimpan di words.json, atau None untuk transkrip lama."""
    try:
        data = json.loads((project / "transcript" / "words.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    source = data.get("source") if isinstance(data, dict) else None
    return source if isinstance(source, dict) else None


def should_transcribe(project, model, compute="int8", language=None, force=False):
    """False hanya bila transcript/words.json yakin berasal dari video dan opsi ASR yang sama."""
    if force:
        return True
    words = project / "transcript" / "words.json"
    if not words.exists():
        return True
    source = transcript_source(project)
    video = project / "source" / "video.mp4"
    if source is None:  # transkrip versi lama: pakai waktu ubah sebagai bukti terakhir
        return words.stat().st_mtime < video.stat().st_mtime
    if (source.get("model"), source.get("compute"), source.get("language")) != (model, compute, language):
        return True
    return source.get("sha256") != video_digest(video)


def write_json(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def transcribe(project, model="large-v3", compute="int8", language=None):
    """Jalankan WhisperX; torch/whisperx diimpor di sini supaya --help dan tes tidak butuh GPU."""
    cache_dirs()
    import torch
    import whisperx

    video = project / "source" / "video.mp4"
    out = project / "transcript"
    out.mkdir(exist_ok=True)
    # Hash sebelum ASR: video yang diganti saat proses berjalan tidak boleh dianggap sumber kata-kata ini.
    source_sha = video_digest(video)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu":
        print("PERINGATAN: CUDA tidak tersedia, memakai CPU (jauh lebih lambat)", file=sys.stderr)

    clock = time.perf_counter()
    seconds = {}
    audio = whisperx.load_audio(str(video))
    seconds["audio"] = round(time.perf_counter() - clock, 2)

    clock = time.perf_counter()
    asr = whisperx.load_model(model, device, compute_type=compute, language=language)
    seconds["model"] = round(time.perf_counter() - clock, 2)

    clock = time.perf_counter()
    result = asr.transcribe(audio, batch_size=4)
    seconds["transcribe"] = round(time.perf_counter() - clock, 2)
    lang = result["language"]

    clock = time.perf_counter()
    align_model, meta = whisperx.load_align_model(language_code=lang, device=device)
    aligned = whisperx.align(result["segments"], align_model, meta, audio, device,
                             return_char_alignments=False)
    seconds["align"] = round(time.perf_counter() - clock, 2)

    words = [{"word": w.get("word", ""), "start": w.get("start"), "end": w.get("end"),
              **({"score": w["score"]} if isinstance(w.get("score"), (int, float)) else {})}
             for s in aligned["segments"] for w in s.get("words", [])]
    timed = [w for w in words if w["start"] is not None]
    if not timed:
        sys.exit("tidak ada kata bertimestamp; audio mungkin tanpa suara")
    if any(x["start"] > y["start"] for x, y in zip(timed, timed[1:])):
        sys.exit("urutan waktu kata tidak naik; jangan pakai words.json ini")

    segments = [{"id": i + 1, "start": round(s["start"], 3), "end": round(s["end"], 3),
                 "text": s["text"].strip()} for i, s in enumerate(aligned["segments"])]
    # words.json adalah penanda resume: tulis berkas turunannya dulu supaya run yang mati di tengah
    # tidak membuat resume melewati lang.txt/transcript.md yang belum diperbarui.
    (out / "lang.txt").write_text(lang + "\n", encoding="utf-8")

    md = [f"# Transkrip ({lang}, {len(timed)} kata bertimestamp)", "",
          "Nomor kurung siku dipakai saat menandai kandidat; waktu absolut dari awal video.", ""]
    for s in segments:
        md.append(f"[{s['id']}] {fmt(s['start'])}-{fmt(s['end'])}  {s['text']}")
    (out / "transcript.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    data = {"model": model, "compute": compute, "device": device, "language": lang,
            "timed_words": len(timed), "words": words, "segments": segments,
            "seconds": seconds,
            "source": {"sha256": source_sha, "model": model, "compute": compute, "language": language}}
    write_json(out / "words.json", data)
    print(json.dumps({"language": lang, "segments": len(segments), "timed_words": len(timed),
                      "device": device, "model": model, "seconds": seconds}, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("project", type=Path)
    ap.add_argument("--model", default="large-v3")
    ap.add_argument("--compute", default="int8")
    ap.add_argument("--language", default=None, help="kode bahasa (id/en/ja/…); kosong = deteksi otomatis")
    ap.add_argument("--resume", action=argparse.BooleanOptionalAction, default=True,
                    help="lewati transkripsi bila words.json cocok dengan video, model, compute, dan language")
    a = ap.parse_args()

    project = a.project.resolve()
    video = project / "source" / "video.mp4"
    if not video.exists():
        sys.exit(f"tidak ada {video}; jalankan fetch_video.py dulu")
    if not should_transcribe(project, a.model, a.compute, a.language, force=not a.resume):
        print(json.dumps({"resumed": True, "model": a.model,
                          "words_json": str(project / "transcript" / "words.json")}, ensure_ascii=False))
        return
    transcribe(project, a.model, a.compute, a.language)


def fmt(t):
    m, s = divmod(t, 60)
    return f"{int(m):02d}:{s:06.3f}"


if __name__ == "__main__":
    main()
