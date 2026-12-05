# Run one StageVerse stream on our own Windows GPU server (later, cheaper per
# fan than a hosted service). One server = one fan walking around, or one
# shared broadcast camera for watch-only mode.
#
# Needs: a Windows GPU machine (e.g. AWS g4dn.xlarge with the NVIDIA driver),
# the packaged build from streaming/build/package_windows.ps1, ports 80/tcp
# and the WebRTC UDP range open (or a TURN server).
#
# Usage:
#   .\start_stream.ps1 -Build "C:\StageVerseBuild\Windows"
#   then open http://<server address>/ in a browser.
#
# STATUS: written against the UE 5.3 Pixel Streaming layout, not yet run on a
# real server. The hosted route (Eagle 3D Streaming) does not need this file.
param(
  [Parameter(Mandatory = $true)][string]$Build,
  [int]$Width = 1920,
  [int]$Height = 1080,
  [int]$Fps = 60,
  [int]$StreamerPort = 8888
)
$ErrorActionPreference = "Stop"

$exe = Get-ChildItem -Path $Build -Filter *.exe -File | Select-Object -First 1
if (-not $exe) { throw "No game .exe in $Build" }

# UE 5.3 packaged builds carry a script that downloads the matching official
# Epic signalling server (Samples\PixelStreaming\WebServers\get_ps_servers.bat).
$web = Join-Path $Build "Samples\PixelStreaming\WebServers"
$signal = Join-Path $web "SignallingWebServer"
if (-not (Test-Path $signal)) {
  $getter = Join-Path $web "get_ps_servers.bat"
  if (-not (Test-Path $getter)) { throw "Missing $getter. Was the build packaged with the PixelStreaming plugin on?" }
  Push-Location $web; & cmd /c $getter; Pop-Location
}

$runner = Get-ChildItem -Path (Join-Path $signal "platform_scripts\cmd") -Include "run_local.bat", "start.bat" -Recurse | Select-Object -First 1
if (-not $runner) { throw "Could not find the signalling server start script under $signal" }

Write-Host "Starting signalling server ($($runner.Name))..."
Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "`"$($runner.FullName)`"" -WorkingDirectory $runner.DirectoryName
Start-Sleep -Seconds 8

$gameArgs = @(
  "-PixelStreamingURL=ws://127.0.0.1:$StreamerPort",
  "-RenderOffScreen",
  "-ResX=$Width", "-ResY=$Height", "-ForceRes",
  "-PixelStreamingWebRTCFps=$Fps",
  "-AudioMixer",
  "-Unattended"
)
Write-Host "Starting StageVerse: $($exe.Name) $($gameArgs -join ' ')"
Start-Process -FilePath $exe.FullName -ArgumentList $gameArgs
Write-Host "Open http://localhost/ on this machine (or http://<public address>/) to watch."
