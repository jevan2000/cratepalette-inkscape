<#
.SYNOPSIS
    Install Swatch Kit into Inkscape.

.DESCRIPTION
    Copies the extension files into share/inkscape/extensions and nothing else.
    Shipped Inkscape files are never modified. Restart Inkscape afterwards.

.EXAMPLE
    .\install.ps1

.EXAMPLE
    .\install.ps1 -InkscapeRoot "C:\Program Files\Inkscape"
#>
[CmdletBinding()]
param(
    [string]$InkscapeRoot = ""
)

$ErrorActionPreference = "Stop"

$files = @(
    "swatch_kit.inx",
    "swatch_kit.py",
    "swatch_kit_gui.inx",
    "swatch_kit_gui.py",
    "swatch_gui.py",
    "swatch_apply.py",
    "swatch_apply_sequential.inx",
    "swatch_apply_sequential.py",
    "swatch_swap_fill_stroke.inx",
    "swatch_swap_fill_stroke.py",
    "swatch_recolour_lightness.inx",
    "swatch_recolour_lightness.py",
    "swatch_replace_colour.inx",
    "swatch_replace_colour.py",
    "test_swatch_kit.py"
)

function Find-InkscapeRoot {
    $candidates = @()
    if ($InkscapeRoot) { $candidates += $InkscapeRoot }
    $candidates += @(
        "M:\InkScape",
        (Join-Path $env:ProgramFiles "Inkscape"),
        (Join-Path ${env:ProgramFiles(x86)} "Inkscape")
    )
    $command = Get-Command inkscape -ErrorAction SilentlyContinue
    if ($command) { $candidates += (Split-Path (Split-Path $command.Source -Parent) -Parent) }
    foreach ($candidate in $candidates) {
        if (-not $candidate) { continue }
        $extensions = Join-Path $candidate "share\inkscape\extensions"
        if (Test-Path $extensions) { return $candidate }
    }
    return $null
}

$root = Find-InkscapeRoot
if (-not $root) {
    throw "Inkscape not found. Pass -InkscapeRoot 'C:\Program Files\Inkscape'."
}

$target = Join-Path $root "share\inkscape\extensions"
Write-Host "Inkscape:   $root"
Write-Host "Extensions: $target"

$missing = @()
foreach ($file in $files) {
    $source = Join-Path $PSScriptRoot $file
    if (-not (Test-Path $source)) { $missing += $file }
}
if (-not (Test-Path (Join-Path $PSScriptRoot "swatch_core"))) {
    $missing += "swatch_core\"
}
if ($missing.Count -gt 0) {
    throw "Missing source files: $($missing -join ', ')"
}

foreach ($file in $files) {
    Copy-Item (Join-Path $PSScriptRoot $file) (Join-Path $target $file) -Force
    Write-Host "  copied $file"
}

# Replace the whole core folder so a removed module cannot linger.
$coreTarget = Join-Path $target "swatch_core"
if (Test-Path $coreTarget) { Remove-Item $coreTarget -Recurse -Force }
Copy-Item (Join-Path $PSScriptRoot "swatch_core") $target -Recurse -Force
Write-Host "  copied swatch_core\"

# Stale bytecode from an older build can shadow a fixed module.
Get-ChildItem $target -Filter "swatch_*.pyc" -File -ErrorAction SilentlyContinue |
    ForEach-Object { Remove-Item $_.FullName -Force }
Get-ChildItem $coreTarget -Filter "*.pyc" -Recurse -ErrorAction SilentlyContinue |
    ForEach-Object { Remove-Item $_.FullName -Force }

Write-Host ""
Write-Host "Installed. Restart Inkscape, then check:"
Write-Host "  Extensions > Crate > Swatch Kit"
Write-Host "  Extensions > Crate > Swatch Kit (live window)   [experimental]"
Write-Host "  Extensions > Crate > Apply Palette Sequentially"
Write-Host "  Extensions > Crate > Swap Fills and Strokes"
Write-Host "  Extensions > Crate > Recolour by Lightness"
Write-Host "  Extensions > Crate > Replace One Colour"
