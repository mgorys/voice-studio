param([string]$ModelDirectory)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$apiPython = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $apiPython)) { throw "Najpierw uruchom scripts/setup.ps1; pobieranie używa przypiętego huggingface_hub z .venv." }
if (-not $ModelDirectory) {
    $ModelDirectory = if ($env:VOICE_STUDIO_SEEDVC_MODEL_DIR) { $env:VOICE_STUDIO_SEEDVC_MODEL_DIR }
    elseif ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "VoiceStudio\models\SeedVC" }
    else { Join-Path $env:USERPROFILE ".local\share\VoiceStudio\models\SeedVC" }
}
$ModelDirectory = [System.IO.Path]::GetFullPath($ModelDirectory)
New-Item -ItemType Directory -Force -Path $ModelDirectory | Out-Null
& $apiPython (Join-Path $PSScriptRoot "download_seedvc.py") `
    --lockfile (Join-Path $repoRoot "configs\models.lock.yaml") `
    --destination $ModelDirectory
if ($LASTEXITCODE -ne 0) { throw "Pobieranie przypiętych modeli Seed-VC nie powiodło się." }
