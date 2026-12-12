# Voice Studio — klient webowy

Interfejs React komunikuje się z lokalnym FastAPI na `http://127.0.0.1:8000`. Obsługuje TTS przez VoxCPM2, próbki głosu WAV/MP3/FLAC, nagranie z mikrofonu, status modelu oraz odtwarzanie i pobieranie wyniku. Seed-VC jest oznaczony jako przyszła funkcja.

## Wymagania

- Node.js 20.19+ lub 22.12+ (wymaganie Vite 6)
- npm 10+

## Uruchomienie

```powershell
npm ci
npm run dev
```

API musi działać przed generowaniem. Polecenie `npm run build` tworzy produkcyjny build w `dist/`, a `npm run preview` uruchamia lokalny podgląd tego buildu. CORS API dopuszcza jedynie adres Vite `http://127.0.0.1:5173`.

Wybrana próbka jest trzymana w pamięci karty i wysyłana tylko do lokalnego API przy generowaniu. Mikrofon jest dostępny w bezpiecznym kontekście przeglądarki; nagranie jest konwertowane do mono WAV w przeglądarce.
