# Package StageVerse as a Windows game with Pixel Streaming, on a Windows PC
# (a rented cloud PC is fine) with Unreal Engine 5.3 installed from the Epic
# Games launcher. Rob's Intel Mac cannot make Windows builds, so this runs there.
#
# Usage (PowerShell):
#   .\package_windows.ps1 -Project "C:\StageVerse\MyProject2\MyProject2.uproject"
# Optional:
#   -Engine  "C:\Program Files\Epic Games\UE_5.3"   (default)
#   -Out     "C:\StageVerseBuild"                   (default)
#   -Map     "/Game/Venues/Stadium_Main/Stadium_Main" (default: the project's start map)
#   -Config  Shipping | Development                 (default Shipping)
#
# Output: <Out>\Windows\ holding the game .exe. Zip that folder and upload it
# to the streaming host (Eagle 3D Streaming takes a .zip of exactly this folder).
param(
  [Parameter(Mandatory = $true)][string]$Project,
  [string]$Engine = "C:\Program Files\Epic Games\UE_5.3",
  [string]$Out = "C:\StageVerseBuild",
  [string]$Map = "",
  [ValidateSet("Shipping", "Development")][string]$Config = "Shipping"
)
$ErrorActionPreference = "Stop"

if (-not (Test-Path $Project)) { throw "Project not found: $Project" }
$uat = Join-Path $Engine "Engine\Build\BatchFiles\RunUAT.bat"
if (-not (Test-Path $uat)) { throw "Unreal 5.3 not found at $Engine (install it from the Epic Games launcher)" }

# Make sure Pixel Streaming is on in the .uproject before packaging.
$json = Get-Content $Project -Raw | ConvertFrom-Json
$ps = $json.Plugins | Where-Object { $_.Name -eq "PixelStreaming" }
if (-not $ps -or -not $ps.Enabled) {
  throw "PixelStreaming plugin is not enabled. Run streaming/build/enable_pixel_streaming.py on the project first."
}

$uatArgs = @(
  "BuildCookRun",
  "-project=`"$Project`"",
  "-noP4", "-utf8output", "-unattended",
  "-platform=Win64",
  "-clientconfig=$Config",
  "-build", "-cook", "-stage", "-pak", "-archive",
  "-archivedirectory=`"$Out`"",
  "-prereqs"
)
if ($Map) { $uatArgs += "-map=$Map" }
if ($Config -eq "Shipping") { $uatArgs += "-nodebuginfo" }

Write-Host "Packaging $Project for Windows ($Config). This takes 20-90 minutes the first time."
& $uat @uatArgs
if ($LASTEXITCODE -ne 0) { throw "Packaging failed (exit $LASTEXITCODE). Look for 'Error:' lines above." }

$exe = Get-ChildItem -Path (Join-Path $Out "Windows") -Filter *.exe -File | Select-Object -First 1
Write-Host "Done. Game: $($exe.FullName)"

$zip = Join-Path $Out "StageVerse_Windows.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path (Join-Path $Out "Windows\*") -DestinationPath $zip
Write-Host "Upload this file to the streaming host: $zip"
