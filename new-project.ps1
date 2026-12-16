param([Parameter(Mandatory = $true)][string]$Name)
$ErrorActionPreference = 'Stop'
if ($Name -notmatch '^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$') {
    throw 'Nama job: 1-64 huruf/angka, boleh pakai tanda - dan _.'
}
$projects = Join-Path $PSScriptRoot 'projects'
$target = Join-Path $projects $Name
if (Test-Path -LiteralPath $target) { throw "Project sudah ada: $target" }
Copy-Item -LiteralPath (Join-Path $projects '_template') -Destination $target -Recurse
Write-Output $target
