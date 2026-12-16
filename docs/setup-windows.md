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

Otwórz `http://127.0.0.1:5173`. VoxCPM2 i Seed-VC ładują się automatycznie przy starcie API, kolejno, aby uniknąć nakładania się początkowego obciążenia GPU. Oba modele pozostają gotowe przy przełączaniu zakładek, a API kolejkuje inferencję. Lokalnie dodane próbki i nagrania są przechowywane w `inputs/voices` i `inputs/sources`; wyniki w `outputs`. Seed-VC przyjmuje WAV i MP3 trwające minimum 1 s. Limit rozmiaru wynosi 40 MB; nie ma limitu czasu. Pliki są konwertowane do mono 22,05 kHz WAV.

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
- **Nieobsługiwane audio:** Seed-VC przyjmuje WAV i MP3, minimum 1 s, maks. 40 MB. API dekoduje plik do mono 22,05 kHz WAV. Dłuższe nagrania źródłowe upstream przetwarza w częściach; próbka docelowa jest obcinana przez upstream do 25 s.
- **API niedostępne w przeglądarce:** użyj adresu `http://127.0.0.1:5173` i upewnij się, że API działa na `127.0.0.1:8000`.

Warunki licencji Seed-VC GPL-3.0 i konsekwencje publikacji/dystrybucji opisano w `THIRD_PARTY_NOTICES.md`.
