param([Parameter(Mandatory=$true)][string]$Python, [switch]$CheckOnly, [string]$WheelDirectory)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$runtimePython = (Get-Command $Python -ErrorAction Stop).Source
$savedEncoding = $env:PYTHONUTF8
try {
    $env:PYTHONUTF8 = '1'
    & $runtimePython -c 'import sys,struct,click,numpy,onnxruntime,faster_whisper; assert sys.prefix != sys.base_prefix, "Pass the editing tool virtualenv Python"; assert sys.platform == "win32" and sys.version_info[:2] == (3,11) and struct.calcsize("P") == 8, "Requires tested Windows x64 Python 3.11"'
    if ($LASTEXITCODE -ne 0) { throw 'Main editing runtime prerequisites missing.' }
    if (-not $CheckOnly) {
        $pipArgs = @('-m','pip','install','--no-deps','--require-hashes','-r',(Join-Path $projectRoot 'requirements-polish-tools.txt'))
        if ($WheelDirectory) { $pipArgs += @('--no-index','--find-links',(Resolve-Path -LiteralPath $WheelDirectory).Path) }
        & $runtimePython @pipArgs
        if ($LASTEXITCODE -ne 0) { throw 'Optional text tools installation failed.' }
    }
    $verify = @'
import hashlib,importlib.metadata as m,importlib.util,json,sys
from pathlib import Path
root=Path(sys.argv[1]);data=json.loads((root/'third_party/polish-tools-sources.json').read_text(encoding='utf-8'))
import jiwer,rapidfuzz
assert m.version('jiwer')=='4.0.0' and m.version('rapidfuzz')=='3.14.6'
assets=Path(importlib.util.find_spec('faster_whisper').origin).parent/'assets'
for folder,rows in [(assets,data['silero']['files']),(root/'third_party/threejs',data['three']['files'])]:
    for row in rows:
        assert hashlib.sha256((folder/row['filename']).read_bytes()).hexdigest()==row['sha256'],row['filename']+' differs from the tested version'
assert (root/'extension/com.opencut.panel/node_modules/playwright').is_dir(),'Install the panel development dependencies for local carousel rendering'
print('JiWER, RapidFuzz, bundled Silero ONNX and Three.js hashes verified')
'@
    & $runtimePython -c $verify $projectRoot
    if ($LASTEXITCODE -ne 0) { throw 'Optional tools verification failed.' }
    if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw 'Node.js is required for the carousel renderer.' }
    if (-not (Test-Path -LiteralPath 'C:/Program Files/Google/Chrome/Application/chrome.exe' -PathType Leaf)) { throw 'The tested carousel renderer requires local Google Chrome.' }
} finally { $env:PYTHONUTF8 = $savedEncoding }
