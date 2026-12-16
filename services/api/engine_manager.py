"""Coordinates local speech engines and serializes access to the GPU."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Callable

from engines.seed_vc.adapter import SeedVCAdapter, SeedVCError
from services.api.model_runtime import ModelRuntime

logger = logging.getLogger("voice_studio.engines")


class SeedRuntime:
    def __init__(self, adapter_factory: Callable[[], Any] | None = None) -> None:
        self._adapter_factory = adapter_factory or SeedVCAdapter
        self._adapter: Any | None = None
        self._state = "inactive"
        self._error: str | None = None
        self._device: str | None = None
        self._lock = threading.Lock()

    def status(self) -> dict[str, Any]:
        with self._lock:
            messages = {
                "inactive": "Seed-VC nie został uruchomiony.",
                "loading": "Ładuję Seed-VC na GPU. VoxCPM2 pozostaje załadowany.",
                "ready": f"Seed-VC jest gotowy ({self._device or 'urządzenie nieznane'}).",
                "converting": "Seed-VC zmienia barwę głosu, zachowując wykonanie źródła.",
                "error": self._error or "Nie udało się przygotować Seed-VC.",
            }
            return {
                "state": self._state,
                "device": self._device,
                "message": messages[self._state],
                "error": self._error if self._state == "error" else None,
            }

    def begin_loading(self) -> None:
        with self._lock:
            if self._state != "ready":
                self._state, self._error = "loading", None

    def fail_loading(self, exc: Exception) -> None:
        with self._lock:
            self._state = "error"
            self._error = _seed_error_message(exc)

    def activate(self) -> dict[str, Any]:
        with self._lock:
            if self._state == "ready":
                return self.status_unlocked()
            self._state, self._error = "loading", None
        try:
            adapter = self._adapter_factory()
            details = adapter.load()
            with self._lock:
                self._adapter = adapter
                self._device = details.get("device", "unknown") if isinstance(details, dict) else "unknown"
                self._state = "ready"
                return self.status_unlocked()
        except Exception as exc:
            logger.exception("Seed-VC initialization failed")
            with self._lock:
                self._state = "error"
                self._error = _seed_error_message(exc)
            raise SeedVCError(self._error) from exc

    def convert(self, source: Path, target: Path, output: Path) -> int:
        with self._lock:
            if self._state != "ready" or self._adapter is None:
                raise SeedVCError("Seed-VC nie jest gotowy. Sprawdź status ładowania silnika.")
            adapter = self._adapter
            self._state = "converting"
        try:
            return int(adapter.convert(source, target, output))
        except Exception as exc:
            logger.exception("Seed-VC conversion failed")
            with self._lock:
                self._state = "error"
                self._error = _seed_error_message(exc, converting=True)
                self._adapter = None
            try:
                adapter.close(terminate=True)
            except Exception:
                logger.exception("Failed to terminate Seed-VC worker after conversion error")
            raise SeedVCError(self._error) from exc
        finally:
            with self._lock:
                if self._state == "converting":
                    self._state = "ready"

    def deactivate(self) -> None:
        with self._lock:
            adapter, self._adapter = self._adapter, None
            self._state = "loading"
        try:
            if adapter is not None:
                adapter.close()
        finally:
            with self._lock:
                self._state, self._device, self._error = "inactive", None, None

    def cancel(self) -> None:
        with self._lock:
            adapter = self._adapter
            self._adapter = None
            self._state = "error"
            self._error = "Konwersja została przerwana. Uruchom ponownie API, aby ponownie załadować Seed-VC."
        if adapter is not None:
            try:
                adapter.close(terminate=True)
            except Exception:
                logger.exception("Failed to terminate cancelled Seed-VC worker")

    def close(self) -> None:
        self.deactivate()

    def status_unlocked(self) -> dict[str, Any]:
        messages = {
            "inactive": "Seed-VC nie został uruchomiony.",
            "loading": "Ładuję Seed-VC na GPU. VoxCPM2 pozostaje załadowany.",
            "ready": f"Seed-VC jest gotowy ({self._device or 'urządzenie nieznane'}).",
            "converting": "Seed-VC zmienia barwę głosu, zachowując wykonanie źródła.",
            "error": self._error or "Nie udało się przygotować Seed-VC.",
        }
        return {"state": self._state, "device": self._device,
                "message": messages[self._state],
                "error": self._error if self._state == "error" else None}


class EngineManager:
    """Manage independently loaded engines and serialize GPU inference work."""

    def __init__(self, voxcpm: ModelRuntime, seedvc: SeedRuntime) -> None:
        self.voxcpm = voxcpm
        self.seedvc = seedvc
        self._switch_lock = threading.RLock()

    def activate_seedvc(self) -> dict[str, Any]:
        with self._switch_lock:
            if self.seedvc.status()["state"] == "ready":
                return self.seedvc.status()
            # Load both models automatically at startup, in sequence, and keep
            # them resident afterwards.
            self.seedvc.begin_loading()
            try:
                self.voxcpm.wait_for_initial_load()
                return self.seedvc.activate()
            except Exception as exc:
                self.seedvc.fail_loading(exc)
                raise

    def activate_voxcpm(self) -> dict[str, Any]:
        with self._switch_lock:
            return self.voxcpm.reload()

    def generate_voxcpm(self, text: str, reference_path: str | None) -> tuple[Any, int]:
        with self._switch_lock:
            state = self.voxcpm.status()["state"]
            if state != "ready":
                raise RuntimeError("Model VoxCPM2 nie jest gotowy do syntezy.")
            return self.voxcpm.generate(text, reference_path)

    def convert_seedvc(self, source: Path, target: Path, output: Path) -> int:
        with self._switch_lock:
            if self.seedvc.status()["state"] != "ready":
                raise SeedVCError("Seed-VC nie jest gotowy. Najpierw przygotuj silnik.")
            return self.seedvc.convert(source, target, output)

    def close(self) -> None:
        with self._switch_lock:
            self.seedvc.close()
            self.voxcpm.close()


def _seed_error_message(exc: Exception, converting: bool = False) -> str:
    detail = str(exc).lower()
    if "out of memory" in detail or "cuda out of memory" in detail:
        return "Za mało pamięci GPU dla Seed-VC. Zamknij inne aplikacje korzystające z GPU i spróbuj ponownie."
    if "wymaga dostępnego gpu" in detail or "cuda" in detail and "not available" in detail:
        return "Seed-VC wymaga dostępnego GPU NVIDIA z CUDA 12.4."
    if "minimum 5 gb" in detail:
        return "Seed-VC wymaga co najmniej 5 GB wolnej pamięci GPU; VoxCPM2 pozostaje załadowany."
    if isinstance(exc, SeedVCError):
        return str(exc)
    if converting:
        return "Konwersja Seed-VC nie powiodła się. Sprawdź nagrania i pamięć GPU."
    return "Nie udało się załadować Seed-VC. Sprawdź scripts/doctor.ps1 i instalację silnika."
