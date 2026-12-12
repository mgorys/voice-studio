# Voice Studio

Lokalna aplikacja webowa do syntezy polskiej mowy w VoxCPM2 oraz konwersji barwy głosu nagrania w Seed-VC. Audio i modele są przetwarzane lokalnie przez API dostępne na `127.0.0.1`.

## Wymagania

- Windows 10/11, Node.js 20.19+ lub 22.12+ i npm 10+.
- Python 3.10 x64 dla środowiska Seed-VC; VoxCPM2 korzysta z osobnego `.venv`.
- GPU NVIDIA z CUDA. Seed-VC wymaga CUDA 12.4, PyTorch 2.4.0 i co najmniej 5 GB wolnej pamięci GPU w chwili ładowania. Silniki można załadować niezależnie; po przygotowaniu oba pozostają w pamięci, a API kolejkuje ich użycie. Seed-VC nie ma wspieranego fallbacku CPU.

## Pierwsza instalacja

W PowerShell, w katalogu repozytorium:

```powershell
.\scripts\setup.ps1 -PythonExe 'C:\Python310\python.exe'
.\scripts\download-models.ps1
.\scripts\setup-seedvc.ps1 -PythonExe 'C:\Python310\python.exe'
.\scripts\download-seedvc.ps1
```

Wskaż własną instalację Pythona 3.10 w `-PythonExe`. Skrypty pobierają przypięty kod i modele do katalogów poza repozytorium. Nie dodawaj checkpointów, próbek ani wyników do Git. Szczegóły instalacji i typowe problemy: [docs/setup-windows.md](docs/setup-windows.md).

## Uruchomienie

Uruchom API i klienta web w dwóch oknach PowerShell:

```powershell
& .\.venv\Scripts\python.exe -m uvicorn services.api.app:app --host 127.0.0.1 --port 8000
```

```powershell
npm --prefix apps/web run dev
```

Otwórz `http://127.0.0.1:5173`. VoxCPM2 ładuje się przy starcie API. W zakładce Seed-VC wybierz nagranie źródłowe i docelową próbkę, a następnie naciśnij **Przygotuj Seed-VC**. Oba modele pozostają załadowane przy przełączaniu zakładek; API szeregowo wykonuje inferencję na GPU. Seed-VC przyjmuje WAV, FLAC, MP3, M4A, OPUS i OGG o długości 1–30 s. Pliki głosowe trafiają do `inputs/voices`, nagrania źródłowe do `inputs/sources`, a wygenerowane wyniki do `outputs`.

## Sprawdzenia i diagnostyka

```powershell
.\scripts\doctor.ps1
& .\.venv\Scripts\python.exe -m pytest services/api/tests engines/seed_vc/tests
npm --prefix apps/web run build
```

Architektura i zarządzanie GPU są opisane w [docs/architecture.md](docs/architecture.md). Seed-VC upstream oraz jego checkpoint są objęte GPL-3.0; przed publikacją lub dystrybucją sprawdź konsekwencje licencyjne opisane w [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
