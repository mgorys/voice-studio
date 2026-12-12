param([string]$PythonExe = "python")

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$pythonVersion = & $PythonExe -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($LASTEXITCODE -ne 0) { throw "Nie można uruchomić Pythona: $PythonExe" }
if ($pythonVersion -ne "3.10") {
    throw "Seed-VC w tym projekcie wymaga Pythona 3.10; znaleziono $pythonVersion. Użyj -PythonExe z Pythonem 3.10."
}

$lockContent = Get-Content -LiteralPath (Join-Path $repoRoot "configs\models.lock.yaml") -Raw -Encoding utf8
$commitMatch = [regex]::Match($lockContent, '(?m)^    source_revision: "([0-9a-f]{40})"\r?$')
if (-not $commitMatch.Success) { throw "Brak przypiętego commita Seed-VC w configs/models.lock.yaml." }
$seedCommit = $commitMatch.Groups[1].Value
$seedRoot = if ($env:LOCALAPPDATA) {
    Join-Path $env:LOCALAPPDATA "VoiceStudio\upstream\seed-vc"
} else {
    Join-Path $env:USERPROFILE ".local\share\VoiceStudio\upstream\seed-vc"
}
$revisionMarker = Join-Path $seedRoot ".voice-studio-revision"
if (Test-Path $seedRoot) {
    if (-not (Test-Path $revisionMarker) -or (Get-Content -LiteralPath $revisionMarker -Raw).Trim() -ne $seedCommit) {
        throw "Katalog upstream Seed-VC już istnieje i nie ma oczekiwanej rewizji. Zachowuję jego zawartość: $seedRoot"
    }
} else {
    $parent = Split-Path -Parent $seedRoot
    New-Item -ItemType Directory -Force -Path $parent | Out-Null
    $archive = Join-Path $env:TEMP ("seed-vc-$seedCommit.zip")
    $extractRoot = Join-Path $env:TEMP ("voice-studio-seedvc-$seedCommit")
    $sourceUrl = "https://codeload.github.com/Plachtaa/seed-vc/zip/$seedCommit"
    Invoke-WebRequest -Uri $sourceUrl -OutFile $archive
    Expand-Archive -LiteralPath $archive -DestinationPath $extractRoot -Force
    $unpacked = Join-Path $extractRoot "seed-vc-$seedCommit"
    if (-not (Test-Path (Join-Path $unpacked "app_vc.py"))) { throw "Nieprawidłowe archiwum Seed-VC." }
    Move-Item -LiteralPath $unpacked -Destination $seedRoot
    Set-Content -LiteralPath $revisionMarker -Value $seedCommit -Encoding ascii
    Remove-Item -LiteralPath $archive -Force
    $resolvedTemp = [System.IO.Path]::GetFullPath($extractRoot)
    $resolvedTempPrefix = [System.IO.Path]::GetFullPath($env:TEMP).TrimEnd('\') + '\'
    if (-not $resolvedTemp.StartsWith($resolvedTempPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Odmowa usunięcia katalogu tymczasowego poza TEMP."
    }
    Remove-Item -LiteralPath $resolvedTemp -Recurse -Force
}

$venv = Join-Path $repoRoot ".venv-seedvc"
$seedPython = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $seedPython)) {
    & $PythonExe -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw "Nie udało się utworzyć środowiska Seed-VC." }
}
& $seedPython -m pip install --upgrade "pip==24.3.1" "setuptools==75.8.0" "wheel==0.45.1"
if ($LASTEXITCODE -ne 0) { throw "Nie udało się przygotować pip Seed-VC." }
$torchIndex = "https://download.pytorch.org/whl/cu124"
& $seedPython -m pip install --index-url $torchIndex "torch==2.4.0" "torchvision==0.19.0" "torchaudio==2.4.0"
if ($LASTEXITCODE -ne 0) { throw "Instalacja PyTorch 2.4.0 CUDA 12.4 dla Seed-VC nie powiodła się." }
& $seedPython -m pip install -r (Join-Path $repoRoot "engines\seed_vc\requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Instalacja zależności Seed-VC nie powiodła się." }

Write-Host "Seed-VC przygotowany w osobnym środowisku. Wagi pobiera scripts/download-seedvc.ps1."
