param(
    [string]$PythonExe = "python",
    [ValidateSet("cpu", "cu128")]
    [string]$TorchVariant = "cu128"
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$venvPath = Join-Path $repoRoot ".venv"
$venvPython = Join-Path $venvPath "Scripts\python.exe"

$pythonVersion = & $PythonExe -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')"
if ($LASTEXITCODE -ne 0) { throw "Nie można uruchomić Pythona: $PythonExe" }
$versionParts = $pythonVersion.Split('.') | ForEach-Object { [int]$_ }
if ($versionParts[0] -ne 3 -or $versionParts[1] -lt 10 -or $versionParts[1] -ge 13) {
    throw "VoxCPM wymaga Pythona 3.10–3.12; znaleziono $pythonVersion. Użyj -PythonExe z poprawną instalacją."
}

if (-not (Test-Path $venvPython)) {
    & $PythonExe -m venv $venvPath
    if ($LASTEXITCODE -ne 0) { throw "Nie udało się utworzyć środowiska Python." }
}

& $venvPython -m pip install --upgrade "pip==24.3.1" "setuptools==75.8.0" "wheel==0.45.1"
if ($LASTEXITCODE -ne 0) { throw "Nie udało się przygotować pip." }

Push-Location (Join-Path $repoRoot "apps\web")
try {
    npm ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw "Instalacja zależności web nie powiodła się." }
} finally {
    Pop-Location
}

& $venvPython -m pip install -r (Join-Path $repoRoot "services\api\requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Instalacja zależności API nie powiodła się." }

$torchIndex = if ($TorchVariant -eq "cu128") { "https://download.pytorch.org/whl/cu128" } else { "https://download.pytorch.org/whl/cpu" }
& $venvPython -m pip install --index-url $torchIndex "torch==2.8.0" "torchaudio==2.8.0"
if ($LASTEXITCODE -ne 0) { throw "Instalacja przypiętego PyTorch ($TorchVariant) nie powiodła się." }

& $venvPython -m pip install -r (Join-Path $repoRoot "engines\voxcpm\requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Instalacja przypiętych zależności VoxCPM2 nie powiodła się." }

Write-Host "Gotowe. Wagi modelu nie zostały pobrane. Uruchom scripts/download-models.ps1 osobno."
