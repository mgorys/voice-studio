import asyncio
import logging
import tempfile
import uuid
from pathlib import Path

import soundfile as sf
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from services.api.audio import audio_extension, validate_audio_signature
from services.api.config import MAX_TEXT_LENGTH, MAX_REFERENCE_BYTES
from services.api.engine_manager import EngineManager
from services.api.model_runtime import (
    ModelRuntime,
    ModelUnavailableError,
    RuntimeBusyError,
)
from services.api.schemas import GenerateResponse

logger = logging.getLogger(__name__)


def create_tts_router(
    model_runtime: ModelRuntime,
    engine_manager: EngineManager,
    output_root: Path,
) -> APIRouter:
    router = APIRouter()

    @router.post("/api/tts", response_model=GenerateResponse)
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
            suffix = audio_extension(reference_audio)
            data = await reference_audio.read(MAX_REFERENCE_BYTES + 1)
            if len(data) > MAX_REFERENCE_BYTES:
                raise HTTPException(status_code=413, detail="Nagranie może mieć maksymalnie 12 MB.")
            if not data:
                raise HTTPException(status_code=422, detail="Wybrane nagranie jest puste.")
            validate_audio_signature(data, suffix)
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
        output_root.mkdir(parents=True, exist_ok=True)
        output_path = output_root / f"{result_id}.wav"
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
    return router
