param([string]$Destination = (Join-Path $PSScriptRoot '../.premiere-runtime/deepfilter'))
$ErrorActionPreference = 'Stop'
$DeepFilterDirectory = [IO.Path]::GetFullPath($Destination)
New-Item -ItemType Directory -Path $DeepFilterDirectory -Force | Out-Null
$DeepFilterBinary = Join-Path $DeepFilterDirectory 'deep-filter-0.5.6.exe'
$DeepFilterTemporary = Join-Path $DeepFilterDirectory 'download.partial'
$DeepFilterExpected = '75e11fa16445f560cb6b021521ddb89e89270d13b83089705d98776f58fd7915'
try {
    Invoke-WebRequest -Uri 'https://github.com/Rikorose/DeepFilterNet/releases/download/v0.5.6/deep-filter-0.5.6-x86_64-pc-windows-msvc.exe' -OutFile $DeepFilterTemporary
    if ((Get-FileHash -LiteralPath $DeepFilterTemporary -Algorithm SHA256).Hash.ToLowerInvariant() -ne $DeepFilterExpected) {
        throw 'DeepFilter download did not match the reviewed SHA256; installation stopped.'
    }
    Move-Item -LiteralPath $DeepFilterTemporary -Destination $DeepFilterBinary -Force
    Invoke-WebRequest -Uri 'https://raw.githubusercontent.com/Rikorose/DeepFilterNet/v0.5.6/LICENSE-MIT' -OutFile (Join-Path $DeepFilterDirectory 'LICENSE-MIT')
    Write-Output "Installed verified DeepFilterNet 0.5.6 in $DeepFilterDirectory"
} finally {
    if (Test-Path -LiteralPath $DeepFilterTemporary) { Remove-Item -LiteralPath $DeepFilterTemporary }
}
