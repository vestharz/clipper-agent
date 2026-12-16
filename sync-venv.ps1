$ErrorActionPreference = 'Stop'
$env:UV_CACHE_DIR = Join-Path $PSScriptRoot 'cache\uv'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$requirements = Join-Path $PSScriptRoot 'requirements.txt'
& uv pip sync --python $python $requirements --index-strategy unsafe-best-match
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
