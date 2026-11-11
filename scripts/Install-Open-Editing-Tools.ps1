param([Parameter(Mandatory=$true)][string]$Python, [switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$runtime = (Get-Command $Python -ErrorAction Stop).Source
$requirements = Join-Path (Split-Path -Parent $PSScriptRoot) 'requirements-open-editing-tools.txt'
& $runtime -c 'import sys,cv2,numpy,click,tqdm; assert sys.prefix != sys.base_prefix, "Choose the engine virtual environment, not system Python"; assert hasattr(cv2,"TrackerCSRT_create") or hasattr(getattr(cv2,"legacy",None),"TrackerCSRT_create"), "Keep the contrib OpenCV provider required by tracking"; print("Engine dependency preflight passed")'
if ($LASTEXITCODE -ne 0) { throw 'Engine dependency preflight failed.' }
if (-not $CheckOnly) {
    & $runtime -m pip install --no-deps --only-binary=:all: --require-hashes -r $requirements
    if ($LASTEXITCODE -ne 0) { throw 'Optional editing tools installation failed.' }
}
& $runtime -c 'import scenedetect,pysubs2,cv2,platformdirs; assert scenedetect.__version__ == "0.7.2"; assert pysubs2.__version__ == "1.8.0"; assert platformdirs.__version__ == "4.13.5"; assert hasattr(cv2,"TrackerCSRT_create") or hasattr(getattr(cv2,"legacy",None),"TrackerCSRT_create"); print("PySceneDetect",scenedetect.__version__,"pysubs2",pysubs2.__version__,"tracking provider preserved")'
if ($LASTEXITCODE -ne 0) { throw 'Optional editing tools verification failed.' }
