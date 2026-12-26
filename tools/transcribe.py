"""WhisperX: timestamp per kata dari source/video.mp4 -> transcript/."""
import argparse
import json
import math
import subprocess
import sys
import time
from pathlib import Path

from common import cache_dirs, fast_sha256

# Model (5 GB) disimpan di D, bukan di C. Harus diset sebelum torch/whisperx diimpor.


def video_digest(path):
    return fast_sha256(path)


def transcript_source(project):
    """Fingerprint video+opsi ASR yang tersimpan di words.json, atau None untuk transkrip lama."""
    try:
        data = json.loads((project / "transcript" / "words.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    source = data.get("source") if isinstance(data, dict) else None
    return source if isinstance(source, dict) else None


def _norm_range(start, end):
    if start is None and end is None:
        return None
    if start is None or end is None:
        raise ValueError("range butuh start >= 0 dan end > start")
    try:
        a, b = float(start), float(end)
    except (TypeError, ValueError):
        raise ValueError("range butuh angka finite") from None
    if not (math.isfinite(a) and math.isfinite(b)) or not (0 <= a < b):
        raise ValueError("range butuh angka finite, start >= 0 dan end > start")
    return [round(a, 3), round(b, 3)]


AUDIO_RATE = 16000


def slice_audio(audio, start, end, sampled_rate=AUDIO_RATE):
    """Potong audio [start, end] detik; tolak start lewat durasi audio atau irisan kosong."""
    duration = len(audio) / float(sampled_rate)
    if start >= duration:
        raise ValueError(f"start {start:.3f}s melewati durasi audio {duration:.3f}s")
    lo, hi = int(start * sampled_rate), int(end * sampled_rate)
    chunk = audio[lo:hi]
    if len(chunk) == 0:
        raise ValueError(f"irisan audio {start:.3f}-{end:.3f}s kosong (durasi {duration:.3f}s)")
    return chunk


def load_audio_window(video, start, end, sampled_rate=AUDIO_RATE):
    """Ekstrak HANYA jendela [start, end] lewat ffmpeg -ss tanpa mendecode seluruh video ke RAM."""
    import numpy as np

    dur = max(0.0, float(end) - float(start))
    if dur <= 0:
        raise ValueError(f"irisan audio {start:.3f}-{end:.3f}s kosong")
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
           "-ss", f"{float(start):.3f}", "-t", f"{dur:.3f}", "-i", str(video),
           "-vn", "-ac", "1", "-ar", str(sampled_rate), "-f", "s16le", "-acodec", "pcm_s16le", "-"]
    done = subprocess.run(cmd, capture_output=True)
    if done.returncode != 0:
        raise RuntimeError(f"ffmpeg gagal membaca audio jendela {start:.3f}-{end:.3f}s: "
                           f"{done.stderr.decode('utf-8', errors='replace').strip()}")
    chunk = np.frombuffer(done.stdout, np.int16).astype(np.float32) / 32768.0
    if len(chunk) == 0:
        raise ValueError(f"irisan audio {start:.3f}-{end:.3f}s kosong atau melewati durasi video")
    return chunk


def _validate_options(batch_size, beam_size):
    if not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError(f"batch_size harus bilangan bulat >= 1 (sekarang {batch_size!r})")
    if not isinstance(beam_size, int) or beam_size < 1:
        raise ValueError(f"beam_size harus bilangan bulat >= 1 (sekarang {beam_size!r})")


def read_hotwords(project, override=None):
    """Nama/istilah penting dari --hotwords atau <project>/hotwords.txt; None bila kosong."""
    if override is None:
        path = Path(project) / "hotwords.txt"
        override = path.read_text(encoding="utf-8-sig", errors="replace") if path.exists() else ""
    words = ", ".join(line.strip() for line in override.splitlines() if line.strip())
    return words or None


def should_transcribe(project, model, compute="int8", language=None, force=False,
                      start=None, end=None, batch_size=8, beam_size=1, hotwords=None):
    """False hanya bila transcript/words.json yakin berasal dari video dan opsi ASR yang sama."""
    _validate_options(batch_size, beam_size)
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
    # Transkrip format lama belum mencatat beam/batch; anggap nilai default (greedy, 8).
    if source.get("beam_size", 1) != beam_size or source.get("batch_size", 8) != batch_size:
        return True
    if source.get("hotwords") != hotwords:
        return True
    if source.get("range") != _norm_range(start, end):
        return True
    return source.get("sha256") != video_digest(video)


def write_json(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def transcribe(project, model="large-v3", compute="int8", language=None,
               batch_size=8, beam_size=1, start=None, end=None, hotwords=None):
    """Jalankan WhisperX; torch/whisperx diimpor di sini supaya --help dan tes tidak butuh GPU.

    `start`/`end` (detik, opsional): transkripsi hanya jendela itu -> timestamp tetap
    absolut terhadap video. Untuk video panjang + klip pendek ini ~100x lebih cepat
    dari transkripsi penuh (mis. 22 dtk klip vs 63 mnt video).
    """
    _validate_options(batch_size, beam_size)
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

    offset = 0.0
    clock = time.perf_counter()
    seconds = {}
    if start is not None or end is not None:
        rng = _norm_range(start, end)
        offset = rng[0]
        try:
            audio = load_audio_window(video, rng[0], rng[1])
        except RuntimeError:
            try:
                audio = slice_audio(whisperx.load_audio(str(video)), rng[0], rng[1])
            except ValueError as exc:
                sys.exit(f"Jendela --start/--end tidak valid: {exc}")
        except ValueError as exc:
            sys.exit(f"Jendela --start/--end tidak valid: {exc}")
    else:
        audio = whisperx.load_audio(str(video))
    seconds["audio"] = round(time.perf_counter() - clock, 2)

    clock = time.perf_counter()
    # Silero VAD jauh lebih cepat dari pyannote; greedy (beam_size=1) ~1,7x lebih cepat
    # dari beam 5 dengan teks hampir identik (diuji 300 dtk: perbedaan hanya tanda baca).
    asr = whisperx.load_model(model, device, compute_type=compute, language=language,
                              vad_method="silero",
                              asr_options={"beam_size": beam_size, "best_of": beam_size,
                                           **({"hotwords": hotwords} if hotwords else {})})
    seconds["model"] = round(time.perf_counter() - clock, 2)

    clock = time.perf_counter()
    result = asr.transcribe(audio, batch_size=batch_size)
    seconds["transcribe"] = round(time.perf_counter() - clock, 2)
    lang = result["language"]
    if language is None:
        print(f"Bahasa terdeteksi WhisperX: {lang}", file=sys.stderr)
        if lang not in ("en", "id", "ja"):
            print(f"PERINGATAN: bahasa {lang} belum punya alur alignment teruji; "
                  "pakai --language hanya bila Anda yakin bahasanya.", file=sys.stderr)
    # Simpan ASR mentah sebelum alignment: kalau model alignment / align gagal, hasil GPU tidak hilang.
    asr_raw = out / "asr_raw.json"
    write_json(asr_raw, {"language": lang, "segments": result["segments"],
                         "model": model, "range": _norm_range(start, end)})
    clock = time.perf_counter()
    try:
        align_model, meta = whisperx.load_align_model(language_code=lang, device=device)
        aligned = whisperx.align(result["segments"], align_model, meta, audio, device,
                                 return_char_alignments=False)
    except Exception as exc:
        sys.exit(f"Gagal alignment bahasa {lang!r} ({type(exc).__name__}: {exc}). Hasil ASR mentah "
                 f"tersimpan di {asr_raw}. Periksa model alignment bahasa itu, atau jalankan ulang "
                 f"dengan --language en/id/ja bila audio memang bahasa tersebut.")
    seconds["align"] = round(time.perf_counter() - clock, 2)

    words = [{"word": w.get("word", ""),
              "start": w["start"] + offset if w.get("start") is not None else None,
              "end": w["end"] + offset if w.get("end") is not None else None,
              **({"score": w["score"]} if isinstance(w.get("score"), (int, float)) else {})}
             for s in aligned["segments"] for w in s.get("words", [])]
    timed = [w for w in words if w["start"] is not None]
    if not timed:
        sys.exit("tidak ada kata bertimestamp; audio mungkin tanpa suara")
    if any(w["start"] > y["start"] for w, y in zip(timed, timed[1:])):
        raw = out / "raw_error.json"
        write_json(raw, aligned)  # hasil align GPU tidak hilang walau words.json ditolak
        sys.exit(f"urutan waktu kata tidak naik; jangan pakai words.json ini. Hasil mentah: {raw}")

    segments = [{"id": i + 1, "start": round(s["start"] + offset, 3),
                 "end": round(s["end"] + offset, 3),
                 "text": s["text"].strip()} for i, s in enumerate(aligned["segments"])]
    # words.json adalah penanda resume: tulis berkas turunannya dulu supaya run yang mati di tengah
    # tidak membuat resume melewati lang.txt/transcript.md yang belum diperbarui.
    (out / "lang.txt").write_text(lang + "\n", encoding="utf-8")

    md = [f"# Transkrip ({lang}, {len(timed)} kata bertimestamp)", "",
          "Nomor kurung siku dipakai saat menandai kandidat; waktu absolut dari awal video.", ""]
    if start is not None or end is not None:
        md.insert(2, f"Catatan: hanya jendela {fmt(offset)}–{fmt(offset + (rng[1] - rng[0]))} "
                     "yang ditranskripsi (--start/--end).")
    for s in segments:
        md.append(f"[{s['id']}] {fmt(s['start'])}-{fmt(s['end'])}  {s['text']}")
    (out / "transcript.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    data = {"model": model, "compute": compute, "device": device, "language": lang,
            "timed_words": len(timed), "words": words, "segments": segments,
            "seconds": seconds,
            "source": {"sha256": source_sha, "model": model, "compute": compute,
                       "language": language, "range": _norm_range(start, end),
                       "beam_size": beam_size, "batch_size": batch_size, "hotwords": hotwords}}
    write_json(out / "words.json", data)
    print(json.dumps({"language": lang, "segments": len(segments), "timed_words": len(timed),
                      "device": device, "model": model, "seconds": seconds}, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("project", type=Path)
    ap.add_argument("--model", default="large-v3")
    ap.add_argument("--compute", default="int8")
    ap.add_argument("--language", default=None, help="kode bahasa (id/en/ja/…); kosong = deteksi otomatis")
    ap.add_argument("--batch-size", type=int, default=8, help="batch ASR (default 8; naikkan jika VRAM cukup)")
    ap.add_argument("--beam-size", type=int, default=1,
                    help="beam ASR (default 1 = greedy, ~1,7x lebih cepat dari 5)")
    ap.add_argument("--start", type=float, default=None,
                    help="detik awal; transkripsi hanya jendela --start..--end (timestamp tetap absolut)")
    ap.add_argument("--end", type=float, default=None,
                    help="detik akhir jendela transkripsi (wajib bersama --start)")
    ap.add_argument("--resume", action=argparse.BooleanOptionalAction, default=True,
                    help="lewati transkripsi bila words.json cocok dengan video, model, compute, dan language")
    ap.add_argument("--hotwords", default=None, help="nama/istilah penting, pisah koma (default: hotwords.txt)")
    a = ap.parse_args()

    project = a.project.resolve()
    video = project / "source" / "video.mp4"
    if not video.exists():
        sys.exit(f"tidak ada {video}; jalankan fetch_video.py dulu")
    hotwords = read_hotwords(project, a.hotwords)
    if not should_transcribe(project, a.model, a.compute, a.language, force=not a.resume,
                             start=a.start, end=a.end,
                             batch_size=a.batch_size, beam_size=a.beam_size, hotwords=hotwords):
        print(json.dumps({"resumed": True, "model": a.model,
                          "words_json": str(project / "transcript" / "words.json")}, ensure_ascii=False))
        return
    transcribe(project, a.model, a.compute, a.language,
               batch_size=a.batch_size, beam_size=a.beam_size, start=a.start, end=a.end,
               hotwords=hotwords)


def fmt(t):
    m, s = divmod(t, 60)
    return f"{int(m):02d}:{s:06.3f}"


if __name__ == "__main__":
    main()
