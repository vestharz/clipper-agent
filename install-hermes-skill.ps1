param([switch]$Update)
$ErrorActionPreference = 'Stop'
$source = Join-Path $PSScriptRoot 'skill\clipper-caption'
$hermesHome = $env:HERMES_HOME
if (-not $hermesHome) { $hermesHome = Join-Path $env:LOCALAPPDATA 'hermes' }
if ([string]::IsNullOrWhiteSpace($hermesHome)) {
    throw 'HERMES_HOME / LOCALAPPDATA kosong; set $env:HERMES_HOME dulu.'
}
if (-not [System.IO.Path]::IsPathRooted($hermesHome)) {
    throw "HERMES_HOME harus path absolut: $hermesHome"
}
$skillsRoot = Join-Path $hermesHome 'skills'
$target = Join-Path $skillsRoot 'clipper-caption'
if (-not [System.IO.Path]::IsPathRooted($target)) {
    throw "Target skill tidak absolut: $target"
}

if (-not (Test-Path -LiteralPath (Join-Path $source 'SKILL.md'))) {
    throw "SKILL.md tidak ditemukan di $source."
}
if (Test-Path -LiteralPath $target) {
    if (-not $Update) {
        Write-Host "Skill sudah ada: $target`nTidak ada file yang ditimpa. Jalankan ulang dengan -Update untuk menimpa dari repo (backup dulu)." -ForegroundColor Yellow
        exit 2
    }
    $stamp = [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmss-fff')
    $backup = Join-Path $hermesHome "backups\clipper-caption-$stamp"
    New-Item -ItemType Directory -Path (Split-Path $backup) -Force | Out-Null
    Copy-Item -LiteralPath $target -Destination $backup -Recurse
    # Salin dulu ke staging di folder yang sama, baru swap: kalau copy gagal, skill lama utuh.
    $staging = Join-Path $skillsRoot ".clipper-caption-staging-$stamp"
    $old = Join-Path $skillsRoot ".clipper-caption-old-$stamp"
    try {
        Copy-Item -LiteralPath $source -Destination $staging -Recurse
        Move-Item -LiteralPath $target -Destination $old
        Move-Item -LiteralPath $staging -Destination $target
        Remove-Item -LiteralPath $old -Recurse -Force
    } catch {
        if (Test-Path -LiteralPath $staging) { Remove-Item -LiteralPath $staging -Recurse -Force }
        if ((Test-Path -LiteralPath $old) -and -not (Test-Path -LiteralPath $target)) {
            Move-Item -LiteralPath $old -Destination $target
        } elseif (-not (Test-Path -LiteralPath $target)) {
            Copy-Item -LiteralPath $backup -Destination $target -Recurse
        }
        throw
    }
    Write-Host "Backup skill lama: $backup"
} else {
    New-Item -ItemType Directory -Path $skillsRoot -Force | Out-Null
    Copy-Item -LiteralPath $source -Destination $target -Recurse
}
Write-Host "Skill terpasang: $target" -ForegroundColor Green
Write-Host "Mulai sesi Hermes baru dengan working directory $PSScriptRoot supaya AGENTS.md ikut dibaca."
