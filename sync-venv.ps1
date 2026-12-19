$ErrorActionPreference = 'Stop'
$env:UV_CACHE_DIR = Join-Path $PSScriptRoot 'cache\uv'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
# requirements.txt (runtime + autoframe) + requirements-test.txt (pytest/ruff) disinkron bersama,
# supaya uv pip sync tidak meng-uninstall tool tes dari .venv.
$requirements = @((Join-Path $PSScriptRoot 'requirements.txt'), (Join-Path $PSScriptRoot 'requirements-test.txt'))
& uv pip sync --python $python @requirements --index-strategy unsafe-best-match
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
