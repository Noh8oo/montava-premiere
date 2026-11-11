param([Parameter(Mandatory=$true)][string]$Python, [switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$basePython = (Get-Command $Python -ErrorAction Stop).Source
$audioEnvironment = Join-Path $projectRoot '.premiere-runtime/audio-tools'
$audioPython = Join-Path $audioEnvironment 'Scripts/python.exe'
$savedEncoding = $env:PYTHONUTF8
try {
    $env:PYTHONUTF8 = '1'
    & $basePython -c 'import sys,struct; assert sys.platform == "win32" and sys.version_info[:2] == (3,11) and struct.calcsize("P") == 8, "This tested installer requires Windows x64 and Python 3.11"'
    if ($LASTEXITCODE -ne 0) { throw 'Audio tools runtime preflight failed.' }
    if (-not $CheckOnly) {
        if (-not (Test-Path -LiteralPath $audioPython -PathType Leaf)) {
            & $basePython -m venv $audioEnvironment
            if ($LASTEXITCODE -ne 0) { throw 'Could not create isolated audio tools environment.' }
        }
        & $audioPython -m pip install --require-hashes -r (Join-Path $projectRoot 'requirements-audio-tools-windows-py311.lock')
        if ($LASTEXITCODE -ne 0) { throw 'Audio tools installation failed.' }
        & $audioPython (Join-Path $projectRoot 'opencut/tools/install_audio_tool_assets.py')
        if ($LASTEXITCODE -ne 0) { throw 'Separation model verification failed.' }
    }
    if (-not (Test-Path -LiteralPath $audioPython -PathType Leaf)) { throw 'Audio tools environment is not installed.' }
    & $audioPython -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Audio tools dependency check failed.' }
    & $audioPython -c 'import importlib.metadata as m; import torch,webrtcvad; from ffsubsync.ffsubsync import make_parser; from audio_separator.separator import Separator; assert m.version("ffsubsync") == "0.5.1" and m.version("audio-separator") == "0.47.1"; assert torch.version.cuda is None; print("ffsubsync 0.5.1 and Audio Separator 0.47.1 CPU imports verified")'
    if ($LASTEXITCODE -ne 0) { throw 'Audio tools runtime verification failed.' }
    & $audioPython (Join-Path $projectRoot 'opencut/tools/install_audio_tool_assets.py') --check-only
    if ($LASTEXITCODE -ne 0) { throw 'Installed separation model failed SHA256 verification.' }
} finally { $env:PYTHONUTF8 = $savedEncoding }
