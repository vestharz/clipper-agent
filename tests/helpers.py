"""Pembantu tes: probe dan potongan media tanpa mengimpor kode yang diuji."""
import json
import subprocess


def probe(path):
    done = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                           "-of", "json", str(path)], capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def streams(path):
    return {s["codec_type"]: s for s in probe(path)["streams"]}


def packet_md5(path):
    """Hash paket video apa adanya: sama dengan sumber = file tidak di-encode ulang."""
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0",
                           "-c", "copy", "-f", "md5", "-"], capture_output=True, text=True, check=True).stdout.strip()
