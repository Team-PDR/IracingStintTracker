<#
.SYNOPSIS
Builds a zip of the current client for testers who don't have the repo or the .NET SDK.

.EXAMPLE
.\tools\package_test_build.ps1                  # small; needs the .NET 10 Desktop Runtime (ClickOnce users have it)
.\tools\package_test_build.ps1 -SelfContained   # larger; runs on any 64-bit Windows

.NOTES
The zip includes ingester\appsettings.json, which holds the production API key.
Share it only with your team.
#>
param([switch]$SelfContained)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$project = Join-Path $repo 'ingester\StintTracker.csproj'
$settings = Join-Path $repo 'ingester\appsettings.json'
$out = Join-Path $repo 'artifacts\test-build'
$zip = Join-Path $repo 'artifacts\StintTracker-test.zip'

if (-not (Test-Path $settings)) {
    throw "ingester\appsettings.json not found. The build needs it for the API URL and key."
}

if (Test-Path $out) { Remove-Item $out -Recurse -Force }
$sc = if ($SelfContained) { 'true' } else { 'false' }

dotnet publish $project -c Release -r win-x64 --self-contained $sc -o $out -nologo -v q
if ($LASTEXITCODE -ne 0) { throw "dotnet publish failed" }

$commit = git -C $repo rev-parse --short HEAD
$dirty = if (git -C $repo status --porcelain -- ingester) { ' (with uncommitted ingester changes)' } else { '' }
Set-Content -Path (Join-Path $out 'BUILD.txt') -Encoding UTF8 -Value @(
    'Stint Tracker test build',
    "commit $commit$dirty",
    "built $(Get-Date -Format s)",
    "self-contained $sc",
    '',
    'Close the installed Stint Tracker (tray icon > Exit) before running StintTracker.exe;',
    'only one copy can run at a time.'
)

if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path (Join-Path $out '*') -DestinationPath $zip

$mb = [math]::Round((Get-Item $zip).Length / 1MB, 1)
"Created $zip ($mb MB) from commit $commit$dirty"
"Reminder: the zip contains the production API key; share it only with your team."
