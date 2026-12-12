# Instalacja na Windows

Voice Studio uruchamia lokalne API i web UI na loopback. Wymaga Node.js 20.19+ lub 22.12+, npm 10+ oraz Windows 10/11. TTS VoxCPM2 korzysta z osobnego `.venv` i PyTorch 2.8/CUDA 12.8. Seed-VC używa osobnego `.venv-seedvc`, Pythona 3.10 i PyTorch 2.4/CUDA 12.4, zgodnie z wymaganiami upstream.

## Pierwsza instalacja TTS

W PowerShell, w katalogu repozytorium:

```powershell
.\scripts\setup.ps1
.\scripts\download-models.ps1
```

To przygotowuje i pobiera VoxCPM2; zachowuje działające, istniejące środowisko `.venv`.

## Włączenie Seed-VC

Zainstaluj Python 3.10 x64 obok wersji używanej przez VoxCPM2, jeśli jest inna. Następnie:

```powershell
.\scripts\setup-seedvc.ps1 -PythonExe 'C:\Python310\python.exe'
.\scripts\download-seedvc.ps1
```

Użyj ścieżki do swojej instalacji Pythona 3.10. Skrypt tworzy `.venv-seedvc`, pobiera źródło upstream z przypiętego commita do `%LOCALAPPDATA%\VoiceStudio\upstream\seed-vc` i instaluje PyTorch `2.4.0` z CUDA `12.4`. Checkpointy (ok. 2 GB) trafiają do `%LOCALAPPDATA%\VoiceStudio\models\SeedVC`. Nic z tych danych nie trafia do Git. Seed-VC wymaga GPU NVIDIA i co najmniej 5 GB wolnego VRAM podczas ładowania; zalecane jest GPU z 8 GB VRAM lub więcej. Seed-VC nie obsługuje CPU. VoxCPM2 ma fallback CPU, który może być znacznie wolniejszy. Aplikacja nie utrzymuje równocześnie VoxCPM2 i Seed-VC na GPU.

## Uruchomienie

Uruchom lokalne API i web UI w osobnych oknach PowerShell z katalogu repozytorium:

```powershell
& .\.venv\Scripts\python.exe -m uvicorn services.api.app:app --host 127.0.0.1 --port 8000
```

```powershell
npm --prefix apps/web run dev
```

Otwórz `http://127.0.0.1:5173`. W trybie Seed-VC kliknij **Przygotuj Seed-VC**; po zakończeniu początkowego ładowania VoxCPM2 API uruchomi osobny worker Seed-VC. Oba modele pozostają gotowe przy przełączaniu zakładek, a API kolejkuje inferencję. Lokalnie dodane próbki i nagrania są przechowywane w `inputs/voices` i `inputs/sources`; wyniki w `outputs`. Obsługiwane formaty wejściowe Seed-VC to WAV, FLAC, MP3, M4A, OPUS i OGG (1–30 s, maks. 40 MB).

## Diagnostyka

```powershell
.\scripts\doctor.ps1
& .\.venv\Scripts\python.exe -m pytest services/api/tests
npm --prefix apps/web run build
```

Doctor sprawdza oba środowiska, PyTorch/CUDA, lokalne checkpointy i wolne miejsce bez ich pobierania.

## Typowe problemy

- **Brak kodu Seed-VC:** uruchom `scripts/setup-seedvc.ps1` z Pythonem 3.10.
- **Brak checkpointów Seed-VC:** uruchom `scripts/download-seedvc.ps1`.
- **Brak pamięci GPU:** oba modele pozostają załadowane niezależnie. Zamknij aplikacje korzystające z GPU lub uruchom ponownie API z wymaganym silnikiem; API zwraca czytelny błąd OOM.
- **Seed-VC nie ładuje się:** uruchom `scripts/doctor.ps1` i sprawdź log worker-a w konsoli API. Uruchom ponownie `scripts/setup-seedvc.ps1`, jeśli PyTorch/CUDA są niekompletne.
- **Nieobsługiwane audio:** Seed-VC przyjmuje WAV, FLAC, MP3, M4A, OPUS i OGG, 1–30 s, maks. 40 MB. Dekoder upstream miksuje kanały i resampluje wejście do mono 22,05 kHz; próbka docelowa jest obcinana przez upstream do 25 s.
- **API niedostępne w przeglądarce:** użyj adresu `http://127.0.0.1:5173` i upewnij się, że API działa na `127.0.0.1:8000`.

Warunki licencji Seed-VC GPL-3.0 i konsekwencje publikacji/dystrybucji opisano w `THIRD_PARTY_NOTICES.md`.
