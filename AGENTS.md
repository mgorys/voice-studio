# AGENTS.md

## Cel projektu

Voice Studio to lokalna aplikacja do pracy z mową. Udostępnia dwa tryby:

- TTS z użyciem VoxCPM,
- konwersję głosu z użyciem Seed-VC.

Przetwarzanie audio i modeli odbywa się lokalnie. Nie wysyłaj nagrań ani próbek głosu do usług zewnętrznych, chyba że użytkownik wyraźnie zleci taką zmianę.

## Struktura repozytorium

- `apps/web/` — interfejs React i TypeScript.
- `services/api/` — lokalne API, które obsługuje żądania UI i zarządza pracą silników.
- `engines/voxcpm/` — adapter aplikacji do biblioteki VoxCPM.
- `engines/seed_vc/` — adapter aplikacji do Seed-VC.
- `scripts/` — skrypty instalacji, pobierania modeli i diagnostyki.
- `configs/models.lock.yaml` — przypięte identyfikatory i rewizje modeli.
- `docs/` — dokumentacja projektu i decyzje architektoniczne.
- `.agents/skills/` — skills współdzielone w tym repozytorium.
- `.codex/agents/` — konfiguracje agentów projektowych Codexa.

Nie przenoś kodu między tymi obszarami bez uzasadnienia. Przy zmianie architektury zaktualizuj dokumentację w `docs/`.

## Zasady zależności i danych

- Nie dodawaj wag modeli, środowisk wirtualnych, cache, próbek użytkownika ani wygenerowanych nagrań do Git.
- Wagi pobieraj przez skrypty projektu, korzystając z rewizji przypiętych w `configs/models.lock.yaml`.
- Nie pobieraj bezwarunkowo najnowszej wersji modelu ani zależności.
- Trzymaj zależności VoxCPM i Seed-VC w osobnych Python environments, o ile dokumentacja nie uzasadnia innego rozwiązania.
- Przed dodaniem zależności produkcyjnej sprawdź, czy istniejące biblioteki nie wystarczą.
- Zachowuj informacje o licencjach i źródłach w `THIRD_PARTY_NOTICES.md` lub właściwej dokumentacji.

## Styl kodu

- TypeScript i TSX: używaj stylu istniejącego w projekcie, typów dla granic API i małych komponentów.
- Python: stosuj konwencje PEP 8 i dodawaj adnotacje typów w publicznych interfejsach.
- Obsługuj błędy zrozumiałymi komunikatami; nie ukrywaj wyjątków bez uzasadnienia.
- Nie zapisuj sekretów, tokenów ani lokalnych ścieżek użytkownika w kodzie lub konfiguracji wersjonowanej.

## Sprawdzanie zmian

- Przed uruchomieniem komend sprawdź `README.md` i skrypty projektu.
- Po zmianach uruchom odpowiednie dostępne sprawdzenia, na przykład typecheck, lint, testy lub build.
- Jeśli potrzebna komenda jeszcze nie istnieje, zgłoś to zamiast udawać, że sprawdzenie się odbyło.
- W podsumowaniu wymień zmienione obszary i sprawdzenia, które faktycznie zostały uruchomione.

## Dokumentacja i decyzje

- Aktualizuj `README.md` lub `docs/setup-windows.md`, jeśli zmienia się instalacja albo uruchamianie.
- Istotne decyzje o architekturze zapisuj w `docs/adr/` wraz z powodem i rozważonymi opcjami.
- Nie dodawaj do repozytorium plików audio użytkownika jako przykładów bez sprawdzenia ich pochodzenia i zgody na publikację.
