# Normalize the Tauri NSIS artifact to the shared installer naming rule:
#   KK<Product>_<Version>_<Arch>_setup.exe
# Safe to run repeatedly; it picks the newest *-setup.exe produced by the build.
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$version = (Get-Content (Join-Path $root 'package.json') -Raw -Encoding UTF8 | ConvertFrom-Json).version
$nsisDir = Join-Path $root 'src-tauri\target\release\bundle\nsis'
if (-not (Test-Path -LiteralPath $nsisDir)) {
    throw "NSIS bundle directory not found: $nsisDir"
}

$candidates = @(Get-ChildItem -LiteralPath $nsisDir -File -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match '(?i)(-setup|_setup)\.exe$' } |
    Sort-Object LastWriteTime -Descending)
if (-not $candidates) {
    throw "No installer exe found under $nsisDir"
}

$src = $candidates[0]
$target = Join-Path $nsisDir ("KKQuant_{0}_x64_setup.exe" -f $version)
if ($src.FullName -ne $target) {
    if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Force }
    Move-Item -LiteralPath $src.FullName -Destination $target -Force
}
Get-ChildItem -LiteralPath $nsisDir -File -Filter 'KKQuant_*_setup.exe' -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -ne $target } |
    Remove-Item -Force -ErrorAction SilentlyContinue
Write-Output ("installer: {0}" -f $target)
