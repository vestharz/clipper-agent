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

# Repo harus bersih dan pull hanya fast-forward, supaya update dari GitHub tidak bikin konflik.
$ff = & git -C $PSScriptRoot config --get pull.ff 2>$null
if ($ff -eq 'only') { Write-Output 'OK git pull.ff : only' }
else { Write-Warning "git config pull.ff belum 'only' (sekarang: '$ff'). Jalankan: git config pull.ff only" }
$dirty = & git -C $PSScriptRoot status --porcelain 2>$null
if ($dirty) { Write-Warning "Repo kotor; commit/stash dulu sebelum update:`n$($dirty -join "`n")" }

# Cache global di C: hanya boleh berisi sisa lama; model workspace ada di D:\...\cache.
foreach ($dir in @("$env:USERPROFILE\.cache\huggingface", "$env:USERPROFILE\.cache\torch")) {
    if (Test-Path -LiteralPath $dir) {
        $mb = [math]::Round((Get-ChildItem -LiteralPath $dir -Recurse -File -ErrorAction SilentlyContinue |
            Measure-Object Length -Sum).Sum / 1MB)
        if ($mb -gt 50) { Write-Warning "Cache global $dir ($mb MB) terisi. Tool harus memakai <workspace>\cache; hapus duplikat ini." }
    }
}
if ($failed) { exit 1 }
