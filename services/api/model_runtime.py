import threading
from typing import Any, Callable
import logging

from services.api.config import MODEL_DIR
logger = logging.getLogger(__name__)

def _friendly_model_error(exc: Exception) -> str:
    from engines.voxcpm.adapter import ModelNotInstalledError

    if isinstance(exc, ModelNotInstalledError):
        return str(exc)
    message = str(exc).lower()
    if "out of memory" in message or "not enough memory" in message:
        return "Za mało pamięci, aby załadować VoxCPM2. Zamknij inne aplikacje lub użyj GPU z większą pamięcią."
    if "cuda" in message and ("driver" in message or "available" in message):
        return "Nie można uruchomić CUDA. Zainstaluj zgodny sterownik GPU lub użyj środowiska CPU."
    if "no module named" in message or "missing dependencies" in message:
        return "Brakuje zależności VoxCPM2. Uruchom ponownie scripts/setup.ps1."
    return "Nie udało się załadować VoxCPM2. Sprawdź scripts/doctor.ps1 i komunikat w konsoli API."


class RuntimeBusyError(RuntimeError):
    """Another inference request currently owns the model."""

class ModelUnavailableError(RuntimeError):
    """The model is not loaded and cannot accept generation requests."""

class ModelRuntime:
    """Loads one adapter in the background and serializes inference calls."""

    def __init__(self, adapter_factory: Callable[[], Any] | None = None) -> None:
        self._adapter_factory = adapter_factory or self._default_adapter_factory
        self._adapter: Any | None = None
        self._state = "loading"
        self._error: str | None = None
        self._device: str | None = None
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._load_done = threading.Event()

    @staticmethod
    def _default_adapter_factory() -> Any:
        from engines.voxcpm.adapter import VoxCPMAdapter

        return VoxCPMAdapter(MODEL_DIR)

    def start(self) -> None:
        with self._state_lock:
            if self._thread is not None:
                return
            self._load_done.clear()
            self._thread = threading.Thread(target=self._load, name="voxcpm-loader", daemon=True)
            self._thread.start()

    def _load(self) -> None:
        try:
            adapter = self._adapter_factory()
            adapter.load()
            with self._state_lock:
                self._adapter = adapter
                self._device = getattr(adapter, "device", "unknown")
                self._state = "ready"
                self._error = None
        except Exception as exc:  # Keep the API alive so the UI can report setup problems.
            logger.exception("VoxCPM2 initialization failed")
            with self._state_lock:
                self._state = "error"
                self._error = _friendly_model_error(exc)
        finally:
            self._load_done.set()

    def reload(self) -> dict[str, Any]:
        """Retry loading VoxCPM2 without changing Seed-VC's lifetime."""
        with self._state_lock:
            ready = self._state == "ready" and self._adapter is not None
            if not ready:
                self._state = "loading"
                self._error = None
                self._device = None
        if ready:
            return self.status()
        self._load_done.clear()
        self._load()
        return self.status()

    def wait_for_initial_load(self, timeout: float = 600) -> dict[str, Any]:
        """Avoid loading both GPU models at once during the initial startup."""
        if not self._load_done.wait(timeout=timeout):
            raise RuntimeError("Ładowanie VoxCPM2 trwa zbyt długo; Seed-VC nie został jeszcze uruchomiony.")
        return self.status()

    def close(self) -> None:
        """Release VoxCPM2 when the API process is shutting down."""
        if self._thread is not None and not self._load_done.wait(timeout=600):
            logger.warning("Timed out waiting for VoxCPM2 to finish loading during shutdown")
            return
        with self._lock:
            with self._state_lock:
                adapter, self._adapter = self._adapter, None
                self._state, self._error = "inactive", None
                self._device = None
            if adapter is not None and hasattr(adapter, "unload"):
                adapter.unload()

    def status(self) -> dict[str, Any]:
        with self._state_lock:
            message = {
                "loading": "Ładowanie VoxCPM2 — może potrwać kilka minut.",
                "ready": "VoxCPM2 jest gotowy do syntezy.",
                "generating": "Trwa generowanie mowy.",
                "error": self._error or "Nie udało się przygotować modelu.",
                "inactive": "VoxCPM2 jest wyłączony.",
            }[self._state]
            if self._state == "ready" and self._device == "cpu":
                message = "Model działa na CPU. Synteza może być znacznie wolniejsza niż na GPU."
            return {
                "state": self._state,
                "device": self._device,
                "message": message,
                "error": self._error if self._state == "error" else None,
            }

    def generate(self, text: str, reference_wav_path: str | None) -> tuple[Any, int]:
        if not self._lock.acquire(blocking=False):
            raise RuntimeBusyError("Trwa już inna synteza. Poczekaj na jej zakończenie.")
        try:
            with self._state_lock:
                if self._state != "ready" or self._adapter is None:
                    raise ModelUnavailableError("Model nie jest gotowy. Sprawdź jego status i konfigurację.")
                adapter = self._adapter
                self._state = "generating"
            try:
                audio = adapter.generate(text, reference_wav_path)
                return audio, int(adapter.sample_rate)
            finally:
                with self._state_lock:
                    self._state = "ready"
        finally:
            self._lock.release()