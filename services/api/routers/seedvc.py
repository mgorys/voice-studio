import asyncio
import logging
import mimetypes
import re
from typing import Any
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse

from services.api.audio import save_seed_audio
from services.api.config import ALLOWED_AUDIO
from services.api.engine_manager import EngineManager, SeedRuntime
from services.api.schemas import GenerateResponse, ModelStatusResponse

logger = logging.getLogger(__name__)


def _sample_path(sample_id: str, sample_root: Path) -> Path | None:
    if re.fullmatch(r"[0-9a-f]{32}", sample_id) is None:
        return None

    for path in sample_root.glob(f"{sample_id}_*"):
        if path.is_file() and path.suffix.lower() in ALLOWED_AUDIO:
            return path

    return None


def create_seedvc_router(
    seed_runtime: SeedRuntime,
    engine_manager: EngineManager,
    input_root: Path,
    source_root: Path,
    sample_root: Path,
    output_root: Path,
) -> APIRouter:
    router = APIRouter()

    @router.get("/api/seedvc/status", response_model=ModelStatusResponse)
    async def seedvc_status(response: Response) -> dict[str, Any]:
        status = seed_runtime.status()
        response.status_code = 202 if status["state"] in {"loading", "converting"} else 200
        return status

    @router.post("/api/seedvc/activate", response_model=ModelStatusResponse)
    async def activate_seedvc() -> dict[str, Any]:
        try:
            return await asyncio.to_thread(engine_manager.activate_seedvc)
        except Exception as exc:
            logger.exception("Seed-VC activation failed")
            raise HTTPException(status_code=503, detail=str(exc)) from exc


    @router.get("/api/seedvc/samples")
    async def list_seedvc_samples() -> list[dict[str, str]]:
        sample_root.mkdir(parents=True, exist_ok=True)
        samples: list[dict[str, str]] = []
        for path in sorted(sample_root.iterdir()):
            match = re.match(r"^([0-9a-f]{32})_", path.name)
            if path.is_file() and path.suffix.lower() in ALLOWED_AUDIO and match:
                sample_id = match.group(1)
                media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                samples.append({
                    "id": sample_id,
                    "filename": path.name[len(sample_id) + 1:],
                    "media_type": media_type,
                    "audio_url": f"/api/seedvc/samples/{sample_id}/audio",
                })
        return samples

    @router.post("/api/seedvc/samples", status_code=201)
    async def save_seedvc_sample(audio: UploadFile = File(...)) -> dict[str, str]:
        sample_id, stored_path = await save_seed_audio(audio, "Próbka głosu", sample_root, input_root)
        media_type = mimetypes.guess_type(stored_path.name)[0] or "application/octet-stream"
        return {
            "id": sample_id,
            "filename": stored_path.name[len(sample_id) + 1:],
            "media_type": media_type,
            "audio_url": f"/api/seedvc/samples/{sample_id}/audio",
        }

    @router.get("/api/seedvc/samples/{sample_id}/audio")
    async def play_seedvc_sample(sample_id: str) -> FileResponse:
        path = _sample_path(sample_id)
        if path is None:
            raise HTTPException(status_code=404, detail="Nie znaleziono próbki audio.")
        return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")

    @router.post("/api/seedvc/convert", response_model=GenerateResponse)
    async def convert_voice(
        source_audio: UploadFile = File(...),
        target_sample_id: str = Form(...),
    ) -> GenerateResponse:
        if seed_runtime.status()["state"] != "ready":
            raise HTTPException(status_code=503, detail="Seed-VC nie jest gotowy. Przygotuj silnik przed konwersją.")
        target_path = _sample_path(target_sample_id)
        if target_path is None:
            raise HTTPException(status_code=404, detail="Nie znaleziono próbki głosu docelowego.")
        result_id = uuid.uuid4().hex
        output_path = output_root / f"{result_id}.wav"
        output_root.mkdir(parents=True, exist_ok=True)
        try:
            _, source_path = await save_seed_audio(source_audio, "Nagranie źródłowe", source_root, input_root)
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
    return router
