"""Loopback-only API for local VoxCPM2 speech generation."""

from __future__ import annotations

import asyncio
import logging
import mimetypes
import os
import re
import subprocess
import tempfile
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable

import soundfile as sf
from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

logger = logging.getLogger("voice_studio.api")

MAX_TEXT_LENGTH = 2_000
MAX_REFERENCE_BYTES = 12 * 1024 * 1024
MAX_SEED_AUDIO_BYTES = 40 * 1024 * 1024
MIN_SEED_SECONDS = 1.0
MAX_SEED_SECONDS = 30.0
SUPPORTED_SEED_AUDIO = {".wav", ".flac", ".mp3", ".m4a", ".opus", ".ogg"}
ALLOWED_AUDIO = {
    ".wav": {"audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave"},
    ".flac": {"audio/flac", "audio/x-flac"},
    ".mp3": {"audio/mpeg", "audio/mp3", "audio/x-mpeg"},
    ".m4a": {"audio/mp4", "audio/m4a", "audio/x-m4a"},
    ".opus": {"audio/opus", "audio/ogg", "audio/x-opus+ogg", "application/ogg"},
    ".ogg": {"audio/ogg", "application/ogg", "audio/vorbis"},
}
ALLOWED_TTS_AUDIO = {
    ".wav": ALLOWED_AUDIO[".wav"],
    ".flac": ALLOWED_AUDIO[".flac"],
    ".mp3": ALLOWED_AUDIO[".mp3"],
}
PROJECT_ROOT = Path(__file__).resolve().parents[2]
INPUT_ROOT = Path(os.environ.get("VOICE_STUDIO_INPUT_DIR", PROJECT_ROOT / "inputs"))
SOURCE_ROOT = INPUT_ROOT / "sources"
OUTPUT_ROOT = Path(os.environ.get("VOICE_STUDIO_OUTPUT_DIR", PROJECT_ROOT / "outputs"))
MODEL_DIR = Path(
    os.environ.get(
        "VOICE_STUDIO_MODEL_DIR",
        Path(os.environ.get("LOCALAPPDATA", Path.home())) / "VoiceStudio" / "models" / "VoxCPM2",
    )
)
SAMPLE_ROOT = Path(os.environ.get("VOICE_STUDIO_SAMPLE_DIR", INPUT_ROOT / "voices"))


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


class HealthResponse(BaseModel):
    status: str
    service: str


class ModelStatusResponse(BaseModel):
    state: str
    device: str | None
    message: str
    error: str | None


class GenerateResponse(BaseModel):
    id: str
    filename: str
    sample_rate: int
    audio_url: str
    download_url: str


def _audio_extension(upload: UploadFile, allowed_types: dict[str, set[str]] = ALLOWED_TTS_AUDIO) -> str:
    suffix = Path(upload.filename or "").suffix.lower()
    content_type = (upload.content_type or "").lower().split(";", maxsplit=1)[0].strip()
    generic_type = content_type in {"", "application/octet-stream", "binary/octet-stream"}
    if suffix not in allowed_types or (not generic_type and content_type not in allowed_types[suffix]):
        raise HTTPException(status_code=415, detail="Obsługiwane formaty audio: WAV, FLAC, MP3, M4A, OPUS i OGG.")
    return suffix


def _validate_audio_signature(data: bytes, suffix: str) -> None:
    valid = {
        ".wav": len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE",
        ".flac": data.startswith(b"fLaC"),
        ".mp3": data.startswith(b"ID3") or (len(data) >= 2 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0),
        ".m4a": len(data) >= 12 and data[4:8] == b"ftyp",
        ".opus": data.startswith(b"OggS") and b"OpusHead" in data[:256],
        ".ogg": data.startswith(b"OggS") and b"OpusHead" not in data[:256],
    }[suffix]
    if not valid:
        raise HTTPException(status_code=415, detail="Rozszerzenie pliku nie zgadza się z zawartością audio.")


def _safe_audio_stem(filename: str) -> str:
    stem = Path(filename).stem
    sanitized = "".join(character if character.isalnum() or character in "._-" else "_" for character in stem)
    return sanitized.strip("._-")[:64] or "audio"


def _sample_path(sample_id: str) -> Path | None:
    if re.fullmatch(r"[0-9a-f]{32}", sample_id) is None:
        return None
    for path in SAMPLE_ROOT.glob(f"{sample_id}_*"):
        if path.is_file() and path.suffix.lower() in SUPPORTED_SEED_AUDIO:
            return path
    return None


def create_app(runtime: ModelRuntime | None = None, seed_runtime: Any | None = None) -> FastAPI:
    model_runtime = runtime or ModelRuntime()
    from services.api.engine_manager import EngineManager, SeedRuntime

    seed_runtime = seed_runtime or SeedRuntime()
    engine_manager = EngineManager(model_runtime, seed_runtime)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        INPUT_ROOT.mkdir(parents=True, exist_ok=True)
        SOURCE_ROOT.mkdir(parents=True, exist_ok=True)
        SAMPLE_ROOT.mkdir(parents=True, exist_ok=True)
        OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
        model_runtime.start()
        try:
            yield
        finally:
            await asyncio.to_thread(engine_manager.close)

    app = FastAPI(title="Voice Studio API", version="0.1.0", lifespan=lifespan)
    app.state.model_runtime = model_runtime
    app.state.seed_runtime = seed_runtime
    app.state.engine_manager = engine_manager
    app.add_middleware(
        CORSMiddleware,
        # Vite is bound to loopback, but users commonly open its URL with either
        # hostname. Browsers treat localhost and 127.0.0.1 as distinct origins.
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.get("/api/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(status="ok", service="voice-studio-api")

    @app.get("/api/model/status", response_model=ModelStatusResponse)
    async def model_status(response: Response) -> dict[str, Any]:
        status = model_runtime.status()
        # 202 means the API is reachable but its model is still loading or busy.
        # The web client polls until a terminal state is represented by HTTP 200.
        response.status_code = 202 if status["state"] in {"loading", "generating"} else 200
        return status

    @app.post("/api/model/activate", response_model=ModelStatusResponse)
    async def activate_voxcpm() -> dict[str, Any]:
        try:
            return await asyncio.to_thread(engine_manager.activate_voxcpm)
        except Exception as exc:
            logger.exception("VoxCPM2 reactivation failed")
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/seedvc/status", response_model=ModelStatusResponse)
    async def seedvc_status(response: Response) -> dict[str, Any]:
        status = seed_runtime.status()
        response.status_code = 202 if status["state"] in {"loading", "converting"} else 200
        return status

    @app.post("/api/seedvc/activate", response_model=ModelStatusResponse)
    async def activate_seedvc() -> dict[str, Any]:
        try:
            return await asyncio.to_thread(engine_manager.activate_seedvc)
        except Exception as exc:
            logger.exception("Seed-VC activation failed")
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/tts", response_model=GenerateResponse)
    async def generate_speech(
        text: str = Form(...),
        reference_audio: UploadFile | None = File(default=None),
    ) -> GenerateResponse:
        normalized_text = text.strip()
        if not normalized_text:
            raise HTTPException(status_code=422, detail="Wpisz tekst do syntezy.")
        if len(normalized_text) > MAX_TEXT_LENGTH:
            raise HTTPException(status_code=422, detail=f"Tekst może mieć maksymalnie {MAX_TEXT_LENGTH} znaków.")
        current_state = model_runtime.status()["state"]
        if current_state == "loading":
            raise HTTPException(status_code=503, detail="Model VoxCPM2 nadal się ładuje. Spróbuj ponownie za chwilę.")
        if current_state == "error":
            raise HTTPException(status_code=503, detail=model_runtime.status()["error"])
        reference_path: str | None = None
        temp_file: tempfile.NamedTemporaryFile | None = None
        if reference_audio is not None and reference_audio.filename:
            suffix = _audio_extension(reference_audio)
            data = await reference_audio.read(MAX_REFERENCE_BYTES + 1)
            if len(data) > MAX_REFERENCE_BYTES:
                raise HTTPException(status_code=413, detail="Nagranie może mieć maksymalnie 12 MB.")
            if not data:
                raise HTTPException(status_code=422, detail="Wybrane nagranie jest puste.")
            _validate_audio_signature(data, suffix)
            temp_file = tempfile.NamedTemporaryFile(prefix="voice-studio-reference-", suffix=suffix, delete=False)
            try:
                temp_file.write(data)
                temp_file.close()
                reference_path = temp_file.name
            except Exception:
                temp_file.close()
                Path(temp_file.name).unlink(missing_ok=True)
                raise

        try:
            audio, sample_rate = await asyncio.to_thread(
                engine_manager.generate_voxcpm, normalized_text, reference_path
            )
        except RuntimeBusyError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ModelUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except Exception as exc:
            logger.exception("VoxCPM2 generation failed")
            if "out of memory" in str(exc).lower():
                raise HTTPException(
                    status_code=507,
                    detail="Za mało pamięci do wygenerowania mowy. Spróbuj krótszego tekstu lub zwolnij pamięć GPU.",
                ) from exc
            raise HTTPException(
                status_code=500,
                detail="Synteza nie powiodła się. Sprawdź tekst i nagranie, a szczegóły znajdziesz w konsoli API.",
            ) from exc
        finally:
            if temp_file is not None:
                Path(temp_file.name).unlink(missing_ok=True)

        result_id = uuid.uuid4().hex
        OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
        output_path = OUTPUT_ROOT / f"{result_id}.wav"
        try:
            await asyncio.to_thread(sf.write, str(output_path), audio, sample_rate, format="WAV")
        except Exception as exc:
            logger.exception("Saving generated WAV failed")
            raise HTTPException(status_code=500, detail="Nie udało się zapisać wygenerowanego pliku audio.") from exc

        return GenerateResponse(
            id=result_id,
            filename=f"voice-studio-{result_id}.wav",
            sample_rate=sample_rate,
            audio_url=f"/api/results/{result_id}/audio",
            download_url=f"/api/results/{result_id}/download",
        )

    async def save_seed_audio(upload: UploadFile, role: str, destination: Path) -> tuple[str, Path]:
        suffix = _audio_extension(upload, ALLOWED_AUDIO)
        data = await upload.read(MAX_SEED_AUDIO_BYTES + 1)
        if len(data) > MAX_SEED_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail=f"{role}: plik może mieć maksymalnie 40 MB.")
        try:
            _validate_audio_signature(data, suffix)
        except HTTPException as exc:
            raise HTTPException(status_code=415, detail=f"{role}: {exc.detail}") from exc

        staging_root = INPUT_ROOT / ".staging"
        staging_root.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(prefix="voice-studio-seedvc-", suffix=suffix, dir=staging_root, delete=False)
        temporary_path = Path(handle.name)
        decoded_path: Path | None = None
        try:
            handle.write(data)
            handle.close()

            decoded_path = staging_root / f"voice-studio-seedvc-{uuid.uuid4().hex}.wav"

            def decode_audio() -> float:
                import imageio_ffmpeg

                command = [
                    imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-i", str(temporary_path),
                    "-vn", "-ac", "1", "-ar", "22050", "-c:a", "pcm_s16le", str(decoded_path),
                ]
                kwargs: dict[str, Any] = {"capture_output": True, "check": True, "timeout": 120}
                if os.name == "nt":
                    kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
                subprocess.run(command, **kwargs)
                return float(sf.info(str(decoded_path)).duration)

            try:
                duration = await asyncio.to_thread(decode_audio)
            except Exception as exc:
                raise HTTPException(status_code=415, detail=f"{role}: nie można zdekodować tego pliku audio.") from exc
            # Compressed formats may report a few milliseconds of encoder padding.
            if duration < MIN_SEED_SECONDS - 0.05 or duration > MAX_SEED_SECONDS + 0.05:
                raise HTTPException(status_code=422, detail=f"{role}: nagranie musi trwać od 1 do 30 sekund (wykryto {duration:.2f} s).")

            destination.mkdir(parents=True, exist_ok=True)
            audio_id = uuid.uuid4().hex
            safe_stem = _safe_audio_stem(upload.filename or "audio")
            stored_path = destination / f"{audio_id}_{safe_stem}.wav"
            decoded_path.replace(stored_path)
            return audio_id, stored_path
        finally:
            handle.close()
            temporary_path.unlink(missing_ok=True)
            if decoded_path is not None:
                decoded_path.unlink(missing_ok=True)

    @app.get("/api/seedvc/samples")
    async def list_seedvc_samples() -> list[dict[str, str]]:
        SAMPLE_ROOT.mkdir(parents=True, exist_ok=True)
        samples: list[dict[str, str]] = []
        for path in sorted(SAMPLE_ROOT.iterdir()):
            match = re.match(r"^([0-9a-f]{32})_", path.name)
            if path.is_file() and path.suffix.lower() in SUPPORTED_SEED_AUDIO and match:
                sample_id = match.group(1)
                media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                samples.append({
                    "id": sample_id,
                    "filename": path.name[len(sample_id) + 1:],
                    "media_type": media_type,
                    "audio_url": f"/api/seedvc/samples/{sample_id}/audio",
                })
        return samples

    @app.post("/api/seedvc/samples", status_code=201)
    async def save_seedvc_sample(audio: UploadFile = File(...)) -> dict[str, str]:
        sample_id, stored_path = await save_seed_audio(audio, "Próbka głosu", SAMPLE_ROOT)
        media_type = mimetypes.guess_type(stored_path.name)[0] or "application/octet-stream"
        return {
            "id": sample_id,
            "filename": stored_path.name[len(sample_id) + 1:],
            "media_type": media_type,
            "audio_url": f"/api/seedvc/samples/{sample_id}/audio",
        }

    @app.get("/api/seedvc/samples/{sample_id}/audio")
    async def play_seedvc_sample(sample_id: str) -> FileResponse:
        path = _sample_path(sample_id)
        if path is None:
            raise HTTPException(status_code=404, detail="Nie znaleziono próbki audio.")
        return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")

    @app.post("/api/seedvc/convert", response_model=GenerateResponse)
    async def convert_voice(
        source_audio: UploadFile = File(...),
        target_sample_id: str = Form(...),
    ) -> GenerateResponse:
        if seed_runtime.status()["state"] != "ready":
            raise HTTPException(status_code=503, detail="Seed-VC nie jest gotowy. Przygotuj silnik przed konwersją.")
        source_path: Path | None = None
        target_path = _sample_path(target_sample_id)
        if target_path is None:
            raise HTTPException(status_code=404, detail="Nie znaleziono próbki głosu docelowego.")
        result_id = uuid.uuid4().hex
        output_path = OUTPUT_ROOT / f"{result_id}.wav"
        OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
        try:
            _, source_path = await save_seed_audio(source_audio, "Nagranie źródłowe", SOURCE_ROOT)
            try:
                conversion = asyncio.create_task(asyncio.to_thread(
                    engine_manager.convert_seedvc, source_path, target_path, output_path
                ))
                sample_rate = await asyncio.shield(conversion)
            except asyncio.CancelledError:
                seed_runtime.cancel()
                try:
                    await asyncio.shield(conversion)
                except Exception:
                    pass
                output_path.unlink(missing_ok=True)
                raise
            except Exception as exc:
                logger.exception("Seed-VC conversion request failed")
                raise HTTPException(status_code=500, detail=str(exc)) from exc
            if not output_path.is_file():
                raise HTTPException(status_code=500, detail="Seed-VC nie utworzył pliku wynikowego.")
            return GenerateResponse(
                id=result_id,
                filename=f"voice-studio-{result_id}.wav",
                sample_rate=sample_rate,
                audio_url=f"/api/results/{result_id}/audio",
                download_url=f"/api/results/{result_id}/download",
            )
        except HTTPException:
            output_path.unlink(missing_ok=True)
            raise

    async def result_response(result_id: str, download: bool) -> FileResponse:
        if re.fullmatch(r"[0-9a-f]{32}", result_id) is None:
            raise HTTPException(status_code=404, detail="Nie znaleziono pliku audio.")
        path = OUTPUT_ROOT / f"{result_id}.wav"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Nie znaleziono pliku audio.")
        return FileResponse(
            path,
            media_type="audio/wav",
            filename=f"voice-studio-{result_id}.wav" if download else None,
        )

    @app.get("/api/results/{result_id}/audio")
    async def play_result(result_id: str) -> FileResponse:
        return await result_response(result_id, download=False)

    @app.get("/api/results/{result_id}/download")
    async def download_result(result_id: str) -> FileResponse:
        return await result_response(result_id, download=True)

    return app


app = create_app()
