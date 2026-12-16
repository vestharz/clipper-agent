$ErrorActionPreference = 'Stop'
$failed = $false
foreach ($tool in @('ffmpeg','ffprobe','yt-dlp','node','uv')) {
    $cmd = Get-Command $tool -ErrorAction SilentlyContinue
    if ($cmd) { Write-Output "OK $tool : $($cmd.Source)" }
    else { Write-Warning "$tool tidak ditemukan"; $failed = $true }
}
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (Test-Path -LiteralPath $py) {
    & $py -c "import sys, torch; from importlib.metadata import version; print(sys.version.split()[0], 'WhisperX', version('whisperx'), 'Torch', torch.__version__, 'CUDA', torch.cuda.is_available()); assert sys.version_info[:2] == (3,11)"
    if ($LASTEXITCODE -ne 0) { $failed = $true }
} else { Write-Warning 'Belum ada .venv; lihat README.'; $failed = $true }
if ($failed) { exit 1 }
