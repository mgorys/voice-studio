param([string]$PythonExe)

$ErrorActionPreference = "Continue"
$repoRoot = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not $PythonExe) {
    $PythonExe = if (Test-Path $venvPython) { $venvPython } else { "python" }
}

if ($env:VOICE_STUDIO_MODEL_DIR) {
    $modelDirectory = $env:VOICE_STUDIO_MODEL_DIR
} elseif ($env:LOCALAPPDATA) {
    $modelDirectory = Join-Path $env:LOCALAPPDATA "VoiceStudio\models\VoxCPM2"
} else {
    $modelDirectory = Join-Path $env:USERPROFILE ".local\share\VoiceStudio\models\VoxCPM2"
}
$seedPython = Join-Path $repoRoot ".venv-seedvc\Scripts\python.exe"
$seedUpstream = if ($env:LOCALAPPDATA) {
    Join-Path $env:LOCALAPPDATA "VoiceStudio\upstream\seed-vc"
} else {
    Join-Path $env:USERPROFILE ".local\share\VoiceStudio\upstream\seed-vc"
}
$seedModels = if ($env:VOICE_STUDIO_SEEDVC_MODEL_DIR) {
    $env:VOICE_STUDIO_SEEDVC_MODEL_DIR
} elseif ($env:LOCALAPPDATA) {
    Join-Path $env:LOCALAPPDATA "VoiceStudio\models\SeedVC"
} else {
    Join-Path $env:USERPROFILE ".local\share\VoiceStudio\models\SeedVC"
}

& $PythonExe (Join-Path $PSScriptRoot "doctor.py") `
    --repo-root $repoRoot `
    --model-directory $modelDirectory `
    --seed-python $seedPython `
    --seed-upstream $seedUpstream `
    --seed-model-directory $seedModels
if ($LASTEXITCODE -ne 0) { Write-Warning "Diagnostics failed." }
