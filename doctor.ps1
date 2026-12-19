$ErrorActionPreference = 'Stop'
$failed = $false
foreach ($tool in @('ffmpeg','ffprobe','yt-dlp','node','uv')) {
    $cmd = Get-Command $tool -ErrorAction SilentlyContinue
    if ($cmd) { Write-Output "OK $tool : $($cmd.Source)" }
    else { Write-Warning "$tool tidak ditemukan"; $failed = $true }
}
$git = Get-Command git -ErrorAction SilentlyContinue
if (-not $git) {
    Write-Warning 'git tidak ditemukan; cek status repo dilewati'
    $failed = $true
}
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (Test-Path -LiteralPath $py) {
    # Terminal Hermes menyuntik PYTHONPATH berisi site-packages Python lain; entri itu menang atas
    # .venv dan membuat import numpy gagal. Kosongkan hanya selama skrip ini memanggil .venv.
    $savedPythonPath = $env:PYTHONPATH
    try {
        $env:PYTHONPATH = ''
        & $py -c "import sys, torch; from importlib.metadata import version; print(sys.version.split()[0], 'WhisperX', version('whisperx'), 'Torch', torch.__version__, 'CUDA', torch.cuda.is_available()); assert sys.version_info[:2] == (3,11)"
        if ($LASTEXITCODE -ne 0) { $failed = $true }
        $mods = @('mediapipe','cv2')
        & $py -c "import importlib.util as u, sys; [print(m + ':', 'ADA' if u.find_spec(m) else 'tidak ada (fase 2 autoframe opsional)') for m in sys.argv[1:]]" @mods
    } finally {
        $env:PYTHONPATH = $savedPythonPath
    }
} else { Write-Warning 'Belum ada .venv; lihat README.'; $failed = $true }

# Repo harus bersih dan pull hanya fast-forward, supaya update dari GitHub tidak bikin konflik.
if ($git) {
    $ff = & git -C $PSScriptRoot config --get pull.ff 2>$null
    if ($ff -eq 'only') { Write-Output 'OK git pull.ff : only' }
    else { Write-Warning "git config pull.ff belum 'only' (sekarang: '$ff'). Jalankan: git config pull.ff only" }
    $dirty = & git -C $PSScriptRoot status --porcelain 2>$null
    if ($dirty) { Write-Warning "Repo kotor; commit/stash dulu sebelum update:`n$($dirty -join "`n")" }
}

# Cache global di C: hanya boleh berisi sisa lama; model workspace ada di cache workspace.
# Proyek lain (bukan workspace ini) mungkin memakai cache global itu - cek dulu sebelum menghapus.
foreach ($dir in @("$env:USERPROFILE\.cache\huggingface", "$env:USERPROFILE\.cache\torch")) {
    if (Test-Path -LiteralPath $dir) {
        $mb = [math]::Round((Get-ChildItem -LiteralPath $dir -Recurse -File -ErrorAction SilentlyContinue |
            Measure-Object Length -Sum).Sum / 1MB)
        if ($mb -gt 50) {
            Write-Warning "Cache global $dir ($mb MB) terisi. Tool workspace ini memakai <workspace>\cache; proyek lain mungkin memakainya - pastikan dulu sebelum menghapus."
        }
    }
}
if ($failed) { exit 1 }
