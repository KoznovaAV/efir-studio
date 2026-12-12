#requires -Version 7.0
[CmdletBinding()]
param([string]$Project, [ValidateSet('silero-cpu', 'piper-cpu')][string]$VoiceEngine)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'ai-common.ps1')
Set-EfirAiEnvironment
$silero = Join-Path $EfRoot '.efir-local/tts-research'
$env:EFIR_SILERO_PYTHON = Join-Path $silero 'silero-venv/Scripts/python.exe'
$env:EFIR_SILERO_MODEL = Join-Path $silero 'silero/v5_cis_base_nostress.pt'
if ($VoiceEngine) {
    $env:EFIR_TTS = $VoiceEngine
} elseif (!$env:EFIR_TTS -and (Test-Path -LiteralPath $env:EFIR_SILERO_PYTHON) -and
    (Test-Path -LiteralPath $env:EFIR_SILERO_MODEL)) {
    $env:EFIR_TTS = 'silero-cpu'
}
$launched = !(Get-EfirOllamaProcess)
$projectArgs = @()
if ($Project) { $projectArgs += (Resolve-Path -LiteralPath $Project).Path }
Push-Location -LiteralPath $EfRoot
try {
    & (Join-Path $PSScriptRoot 'start-ai.ps1') | Out-Null
    & (Join-Path $PSScriptRoot 'check-ai.ps1') | Out-Null
    python -m efir desktop @projectArgs
    if ($LASTEXITCODE) { throw "EFIR Studio завершилась с кодом $LASTEXITCODE." }
} finally {
    if ($launched) { & (Join-Path $PSScriptRoot 'stop-ai.ps1') }
    Pop-Location
}
