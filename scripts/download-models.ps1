param([string]$ModelDirectory)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) { throw "Najpierw uruchom scripts/setup.ps1." }

$lockPath = Join-Path $repoRoot "configs\models.lock.yaml"
$lockContent = Get-Content -LiteralPath $lockPath -Raw -Encoding utf8
$repoMatch = [regex]::Match($lockContent, '(?m)^    repo_id: "([^"]+)"\r?$')
$revisionMatch = [regex]::Match($lockContent, '(?m)^    revision: "([0-9a-f]{40})"\r?$')
if (-not $repoMatch.Success -or -not $revisionMatch.Success) {
    throw "Nie można odczytać przypiętego repozytorium i rewizji z configs/models.lock.yaml."
}

if (-not $ModelDirectory) {
    if ($env:VOICE_STUDIO_MODEL_DIR) {
        $ModelDirectory = $env:VOICE_STUDIO_MODEL_DIR
    } elseif ($env:LOCALAPPDATA) {
        $ModelDirectory = Join-Path $env:LOCALAPPDATA "VoiceStudio\models\VoxCPM2"
    } else {
        $ModelDirectory = Join-Path $env:USERPROFILE ".local\share\VoiceStudio\models\VoxCPM2"
    }
}
$ModelDirectory = [System.IO.Path]::GetFullPath($ModelDirectory)
New-Item -ItemType Directory -Force -Path $ModelDirectory | Out-Null
$env:VOICE_STUDIO_MODEL_DIR = $ModelDirectory

& $venvPython (Join-Path $PSScriptRoot "download_voxcpm.py") `
    --repo-id $repoMatch.Groups[1].Value `
    --revision $revisionMatch.Groups[1].Value `
    --destination $ModelDirectory
if ($LASTEXITCODE -ne 0) { throw "Pobieranie VoxCPM2 nie powiodło się." }
Write-Host "Model został zapisany poza repozytorium: $ModelDirectory"
