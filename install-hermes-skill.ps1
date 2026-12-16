param([switch]$Update)
$ErrorActionPreference = 'Stop'
$source = Join-Path $PSScriptRoot 'skill\clipper-caption'
$hermesHome = $env:HERMES_HOME
if (-not $hermesHome) { $hermesHome = Join-Path $env:LOCALAPPDATA 'hermes' }
$skillsRoot = Join-Path $hermesHome 'skills'
$target = Join-Path $skillsRoot 'clipper-caption'

if (-not (Test-Path -LiteralPath (Join-Path $source 'SKILL.md'))) {
    throw "SKILL.md tidak ditemukan di $source."
}
if (Test-Path -LiteralPath $target) {
    if (-not $Update) {
        Write-Host "Skill sudah ada: $target`nTidak ada file yang ditimpa. Jalankan ulang dengan -Update untuk menimpa dari repo (backup dulu)." -ForegroundColor Yellow
        exit 2
    }
    $backup = Join-Path $hermesHome "backups\clipper-caption-$(Get-Date -Format yyyyMMdd-HHmmss)"
    New-Item -ItemType Directory -Path (Split-Path $backup) -Force | Out-Null
    Copy-Item -LiteralPath $target -Destination $backup -Recurse
    Remove-Item -LiteralPath $target -Recurse -Force
    Write-Host "Backup skill lama: $backup"
}
New-Item -ItemType Directory -Path $skillsRoot -Force | Out-Null
Copy-Item -LiteralPath $source -Destination $target -Recurse
Write-Host "Skill terpasang: $target" -ForegroundColor Green
Write-Host 'Mulai sesi Hermes baru dengan working directory D:\AI\clipper-caption-Hermes supaya AGENTS.md ikut dibaca.'
