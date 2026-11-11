param([Parameter(Mandatory=$true)][string]$Python, [switch]$CheckOnly, [string]$WheelDirectory)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$basePython = (Get-Command $Python -ErrorAction Stop).Source
$arabicPython = Join-Path $projectRoot '.premiere-runtime/arabic-tools/Scripts/python.exe'
$savedEncoding = $env:PYTHONUTF8
try {
    $env:PYTHONUTF8 = '1'
    & $basePython -c 'import sys,struct; assert sys.platform == "win32" and sys.version_info[:2] == (3,11) and struct.calcsize("P") == 8, "Requires tested Windows x64 Python 3.11"'
    if ($LASTEXITCODE -ne 0) { throw 'Arabic runtime platform check failed.' }
    if (-not $CheckOnly) {
        if (-not (Test-Path -LiteralPath $arabicPython -PathType Leaf)) {
            & $basePython -m venv (Join-Path $projectRoot '.premiere-runtime/arabic-tools')
            if ($LASTEXITCODE -ne 0) { throw 'Could not create isolated Arabic environment.' }
        }
        $pipArgs = @('-m','pip','install','--require-hashes','-r',(Join-Path $projectRoot 'requirements-arabic-tools-windows-py311.lock'))
        if ($WheelDirectory) { $pipArgs += @('--no-index','--find-links',(Resolve-Path -LiteralPath $WheelDirectory).Path) }
        & $arabicPython @pipArgs
        if ($LASTEXITCODE -ne 0) { throw 'Arabic dependency installation failed.' }
        & $arabicPython (Join-Path $projectRoot 'opencut/tools/install_arabic_assets.py')
        if ($LASTEXITCODE -ne 0) { throw 'Arabic model acquisition / verification failed.' }
    }
    & $arabicPython -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Arabic runtime dependency check failed.' }
    & $arabicPython (Join-Path $projectRoot 'opencut/tools/install_arabic_assets.py') --check-only
    if ($LASTEXITCODE -ne 0) { throw 'Arabic source/model hashes differ from the tested assets.' }
    & $arabicPython -c 'import os,sys; os.environ.update(OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="2",MKL_NUM_THREADS="2"); import numpy,safetensors,rapidfuzz; assert "torch" not in sys.modules and "transformers" not in sys.modules; print("Lightweight Arabic CPU runtime imports verified")'
    if ($LASTEXITCODE -ne 0) { throw 'Arabic runtime import verification failed.' }
} finally { $env:PYTHONUTF8 = $savedEncoding }
