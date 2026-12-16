"""WhisperX: timestamp per kata dari source/video.mp4 -> transcript/."""
import argparse
import json
import os
import sys
from pathlib import Path

# Model (5 GB) disimpan di D, bukan di C. Harus diset sebelum torch/whisperx diimpor.
for _var, _dir in (("HF_HOME", "huggingface"), ("TORCH_HOME", "torch"), ("UV_CACHE_DIR", "uv")):
    os.environ[_var] = str(Path(__file__).resolve().parents[1] / "cache" / _dir)

import torch
import whisperx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project", type=Path)
    ap.add_argument("--model", default="large-v3")
    ap.add_argument("--compute", default="int8")
    ap.add_argument("--language", default=None, help="kode bahasa (id/en/ja/…); kosong = deteksi otomatis")
    a = ap.parse_args()

    project = a.project.resolve()
    video = project / "source" / "video.mp4"
    if not video.exists():
        sys.exit(f"tidak ada {video}; jalankan fetch_video.py dulu")
    out = project / "transcript"
    out.mkdir(exist_ok=True)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu":
        print("PERINGATAN: CUDA tidak tersedia, memakai CPU (jauh lebih lambat)", file=sys.stderr)

    audio = whisperx.load_audio(str(video))
    model = whisperx.load_model(a.model, device, compute_type=a.compute, language=a.language)
    result = model.transcribe(audio, batch_size=4)
    lang = result["language"]

    align_model, meta = whisperx.load_align_model(language_code=lang, device=device)
    aligned = whisperx.align(result["segments"], align_model, meta, audio, device,
                            return_char_alignments=False)

    words = [{"word": w.get("word", ""), "start": w.get("start"), "end": w.get("end"),
              **({"score": w["score"]} if isinstance(w.get("score"), (int, float)) else {})}
             for s in aligned["segments"] for w in s.get("words", [])]
    timed = [w for w in words if w["start"] is not None]
    if not timed:
        sys.exit("tidak ada kata bertimestamp; audio mungkin tanpa suara")
    assert all(x["start"] <= y["start"] for x, y in zip(timed, timed[1:])), "urutan waktu kata tidak naik"

    segments = [{"id": i + 1, "start": round(s["start"], 3), "end": round(s["end"], 3),
                 "text": s["text"].strip()} for i, s in enumerate(aligned["segments"])]
    data = {"model": a.model, "compute": a.compute, "device": device, "language": lang,
            "timed_words": len(timed), "words": words, "segments": segments}
    (out / "words.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    (out / "lang.txt").write_text(lang + "\n", encoding="utf-8")

    md = [f"# Transkrip ({lang}, {len(timed)} kata bertimestamp)", "",
          "Nomor kurung siku dipakai saat menandai kandidat; waktu absolut dari awal video.", ""]
    for s in segments:
        md.append(f"[{s['id']}] {fmt(s['start'])}-{fmt(s['end'])}  {s['text']}")
    (out / "transcript.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps({"language": lang, "segments": len(segments), "timed_words": len(timed),
                      "device": device, "model": a.model}, ensure_ascii=False))


def fmt(t):
    m, s = divmod(t, 60)
    return f"{int(m):02d}:{s:06.3f}"


if __name__ == "__main__":
    main()