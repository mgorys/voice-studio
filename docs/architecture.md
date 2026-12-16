# Architektura Voice Studio

## Przepływ

```text
React + TypeScript (127.0.0.1:5173)
    │ HTTP, multipart/form-data; CORS ograniczony do lokalnego web UI
    ▼
FastAPI (127.0.0.1:8000)
    ├── /api/health
    ├── /api/model/status, /api/model/activate
    ├── /api/tts
    ├── /api/seedvc/status, /api/seedvc/convert
    └── /api/results/{id}/audio|download
       ├── VoxCPM2 adapter w procesie API, `.venv`
       └── Seed-VC worker w oddzielnym procesie, `.venv-seedvc`
```

Klient TypeScript w `apps/web/src/api.ts` jest jedyną granicą HTTP w UI. API waliduje pliki przesłane przez multipart. Biblioteka próbek docelowych trafia do ignorowanego `inputs/voices`, źródła konwersji do `inputs/sources`, a wyniki WAV do `outputs`. Katalogi można zmienić zmiennymi `VOICE_STUDIO_INPUT_DIR` i `VOICE_STUDIO_OUTPUT_DIR`. API nie przyjmuje ścieżek z requestów i udostępnia pliki wynikowe wyłącznie po losowym 32-znakowym ID.

## Silniki i pamięć GPU

VoxCPM2 i Seed-VC ładują się automatycznie podczas startu API. Seed-VC działa w osobnym procesie z własnym Pythonem/PyTorch i rozpoczyna ładowanie po zakończeniu początkowego ładowania VoxCPM2. Oba modele pozostają w pamięci, niezależnie od aktywnej zakładki. Manager serializuje inferencję, by silniki nie korzystały jednocześnie z GPU. Błąd ładowania Seed-VC nie zatrzymuje API ani VoxCPM2; przy zamykaniu API proces Seed-VC jest zamykany.

Statusy VoxCPM2 i Seed-VC są udostępniane osobnymi endpointami. API zwraca `202 Accepted` w czasie ładowania/konwersji i `200 OK` dla statusów końcowych. Web UI odpytuje status do pierwszej odpowiedzi `200`.

## Seed-VC: implementacja i audio

Projekt wykorzystuje oficjalny, zarchiwizowany kod `Plachtaa/seed-vc` z przypiętego commita `51383efd921027683c89e5348211d93ff12ac2a8`; kod jest pobierany poza Git. Worker używa upstream `app_vc.load_models()` i `app_vc.voice_conversion()` z wariantu offline speech VC, bez trenowania i bez transkrypcji. Checkpointy wraz z rewizjami znajdują się w `configs/models.lock.yaml`.

API przyjmuje WAV i MP3 o rozmiarze do 40 MB; wymaga minimum 1 s nagrania i nie nakłada limitu czasu. FFmpeg dekoduje pliki do mono PCM WAV 22,05 kHz przed zapisaniem w `inputs/voices` lub `inputs/sources`. Upstream dzieli długie nagrania źródłowe na części i obcina próbkę docelową do 25 s. Nie kopiujemy źródła upstream do repo; w workerze pomijamy nieużywany strumieniowy podgląd MP3 i zapisujemy końcowy WAV.

## Zależności i pamięć

- `apps/web/`: React, TypeScript, Vite; bez Electron i ciężkiej biblioteki UI.
- `services/api/`: FastAPI na loopback; walidacja, status i wspólny magazyn wyników.
- `engines/voxcpm/`: adapter VoxCPM2.
- `engines/seed_vc/`: bridge procesu oraz worker ładowany w osobnym środowisku.
- `configs/models.lock.yaml`: przypięte commity źródeł i checkpointów.

VoxCPM2 używa PyTorch 2.8/CUDA 12.8; Seed-VC używa Pythona 3.10, PyTorch 2.4/CUDA 12.4. Procesy mają osobne środowiska, lecz modele mogą zajmować GPU równocześnie. Seed-VC wymaga minimum 5 GB wolnego VRAM podczas ładowania, a oba modele potrzebują dodatkowej pamięci na inferencję. API szereguje ich pracę; jeśli GPU zabraknie pamięci, Seed-VC zgłasza błąd i VoxCPM2 pozostaje załadowany. Seed-VC nie obsługuje CPU. VoxCPM2 może skorzystać z CPU, ale synteza będzie znacznie wolniejsza.

Seed-VC upstream i jego checkpoint są na GPL-3.0. Pełne źródła, licencje pozostałych checkpointów oraz uwagi o publikacji i dystrybucji opisuje `THIRD_PARTY_NOTICES.md`.

API nasłuchuje wyłącznie na `127.0.0.1`; CORS dopuszcza `http://127.0.0.1:5173` i `http://localhost:5173`. Nie wystawiaj API na interfejs sieciowy.
