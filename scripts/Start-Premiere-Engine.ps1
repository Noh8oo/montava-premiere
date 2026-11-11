param(
    [Parameter(Mandatory = $true)][string]$Python,
    [Parameter(Mandatory = $true)][string]$FFmpegDirectory,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = (Get-Command $Python -ErrorAction Stop).Source
$ffmpegPath = (Resolve-Path -LiteralPath $FFmpegDirectory).Path
foreach ($binary in @('ffmpeg.exe', 'ffprobe.exe')) {
    if (-not (Test-Path -LiteralPath (Join-Path $ffmpegPath $binary) -PathType Leaf)) {
        throw "Missing $binary in FFmpegDirectory."
    }
}
$savedHome = $env:OPENCUT_HOME
$savedFFmpeg = $env:OPENCUT_FFMPEG_DIR
Push-Location $projectRoot
try {
    $env:OPENCUT_HOME = Join-Path $projectRoot '.premiere-runtime'
    $env:OPENCUT_FFMPEG_DIR = $ffmpegPath
    & $pythonPath -c 'from opencut.helpers import get_ffmpeg_path, get_ffprobe_path; get_ffmpeg_path(); get_ffprobe_path(); import flask, flask_cors, waitress; print("Engine preflight passed")'
    if ($LASTEXITCODE -ne 0) { throw 'Engine dependencies or FFmpeg validation failed.' }
    if (-not $CheckOnly) {
        & $pythonPath -m opencut.server --host 127.0.0.1 --port 5679
        if ($LASTEXITCODE -ne 0) { throw "Engine exited with code $LASTEXITCODE" }
    }
} finally {
    Pop-Location
    $env:OPENCUT_HOME = $savedHome
    $env:OPENCUT_FFMPEG_DIR = $savedFFmpeg
}
