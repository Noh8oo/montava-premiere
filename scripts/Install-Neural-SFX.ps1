param([switch]$CommercialRegistrationConfirmed,[switch]$RightsHolderPermissionReported,[switch]$CheckOnly,[string]$LocalAssets='',[string]$Python='python',[string]$LocalDependencies='')
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$NeuralRoot=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$NeuralManifest=Get-Content -LiteralPath (Join-Path $NeuralRoot 'third_party/neural-sfx-assets.json') -Raw | ConvertFrom-Json
$NeuralDestination=Join-Path $NeuralRoot '.premiere-runtime/stable-audio-3-small-sfx'
function Get-NeuralSha256([string]$Path) {
    $hash=[Security.Cryptography.SHA256]::Create()
    try {
        $stream=[IO.File]::OpenRead($Path)
        try { return [BitConverter]::ToString($hash.ComputeHash($stream)).Replace('-','').ToLowerInvariant() }
        finally { $stream.Dispose() }
    } finally { $hash.Dispose() }
}
if (!$CheckOnly -and !$CommercialRegistrationConfirmed -and !$RightsHolderPermissionReported) {
    throw 'Read the bundled Stability AI Community License and complete its required commercial registration at https://stability.ai/community-license, then use -CommercialRegistrationConfirmed. If the rights holder separately authorized your use, -RightsHolderPermissionReported records that statement instead. Neither flag registers an account or independently verifies permission.'
}
if (!$CheckOnly) { New-Item -ItemType Directory -Path $NeuralDestination -Force | Out-Null }
foreach ($NeuralAsset in $NeuralManifest.files) {
    if ($NeuralAsset.file -notmatch '^models/(?:tflite/[a-z0-9-]+/[a-z0-9_]+\.tflite|tokenizer\.model)$') {throw 'Invalid asset manifest filename'}
    $NeuralTarget=Join-Path $NeuralDestination $NeuralAsset.file
    $NeuralValid=(Test-Path -LiteralPath $NeuralTarget -PathType Leaf) -and
        ((Get-Item -LiteralPath $NeuralTarget).Length -eq $NeuralAsset.size) -and
        ((Get-NeuralSha256 $NeuralTarget) -eq $NeuralAsset.sha256)
    if ($NeuralValid) { continue }
    if (!$CheckOnly) {
        New-Item -ItemType Directory -Path (Split-Path -Parent $NeuralTarget) -Force | Out-Null
        $NeuralPartial=$NeuralTarget+'.partial'
        try {
            if ($LocalAssets) {
                $NeuralLocal=Join-Path ([IO.Path]::GetFullPath($LocalAssets)) $NeuralAsset.file
                Copy-Item -LiteralPath $NeuralLocal -Destination $NeuralPartial
            } else {Invoke-WebRequest -UseBasicParsing -Uri $NeuralAsset.url -OutFile $NeuralPartial}
            if ((Get-Item -LiteralPath $NeuralPartial).Length -ne $NeuralAsset.size -or (Get-NeuralSha256 $NeuralPartial) -ne $NeuralAsset.sha256) {throw ('Neural audio asset verification failed: '+$NeuralAsset.file)}
            if (Test-Path -LiteralPath $NeuralTarget -PathType Leaf) {
                $NeuralBackup=$NeuralPartial+'.previous'
                [IO.File]::Replace($NeuralPartial,$NeuralTarget,$NeuralBackup)
                Remove-Item -LiteralPath $NeuralBackup
            } else {
                Move-Item -LiteralPath $NeuralPartial -Destination $NeuralTarget
            }
        } finally {if (Test-Path -LiteralPath $NeuralPartial) {Remove-Item -LiteralPath $NeuralPartial}}
    } else {throw ('Missing or changed asset: '+$NeuralAsset.file)}
}
$NeuralDeps=Join-Path $NeuralDestination 'deps'
if (!$CheckOnly) {
    if ($LocalDependencies) {
        New-Item -ItemType Directory -Path $NeuralDeps -Force | Out-Null
        Get-ChildItem -LiteralPath $LocalDependencies | Copy-Item -Destination $NeuralDeps -Recurse -Force
    } else {
        & $Python -m pip install --disable-pip-version-check --target $NeuralDeps 'ai-edge-litert==2.3.0' 'numpy>=1.24' 'sentencepiece>=0.2'
        if ($LASTEXITCODE) { throw 'Small-SFX Python dependencies could not be installed.' }
    }
}
foreach ($Module in @('ai_edge_litert','numpy','sentencepiece')) {
    if (!(Test-Path -LiteralPath (Join-Path $NeuralDeps $Module) -PathType Container)) { throw "Missing dependency: $Module" }
}
$NeuralReceipt=Join-Path $NeuralDestination 'installation.json'
if (!$CheckOnly) {
    @{model=$NeuralManifest.repo;revision=$NeuralManifest.revision;commercial_registration_self_confirmed=[bool]$CommercialRegistrationConfirmed;rights_holder_permission_user_reported=[bool]$RightsHolderPermissionReported;installed_utc=[DateTime]::UtcNow.ToString('o')} | ConvertTo-Json | Set-Content -LiteralPath $NeuralReceipt -Encoding UTF8
}
Write-Output 'Verified optional local sound assets. Powered by Stability AI. No API balance is required.'

