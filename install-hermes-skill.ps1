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
    Write-Host "Skill sudah ada: $target`nTidak ada file yang ditimpa. Backup/rename folder itu dulu kalau memang mau mengganti." -ForegroundColor Yellow
    exit 2
}
New-Item -ItemType Directory -Path $skillsRoot -Force | Out-Null
Copy-Item -LiteralPath $source -Destination $target -Recurse
Write-Host "Skill terpasang: $target" -ForegroundColor Green
Write-Host 'Mulai sesi Hermes baru dengan working directory D:\AI\clipper-caption-Hermes supaya AGENTS.md ikut dibaca.'
