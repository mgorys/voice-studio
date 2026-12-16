"""Loopback-only API for local VoxCPM2 speech generation."""

from __future__ import annotations
import asyncio
import logging
import re

from typing import Any
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, File, Form, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from services.api.engine_manager import EngineManager, SeedRuntime
from services.api.model_runtime import ModelRuntime
from services.api.routers.tts import create_tts_router
logger = logging.getLogger("voice_studio.api")

from services.api.config import (
    INPUT_ROOT,
    SOURCE_ROOT,
    OUTPUT_ROOT,
    SAMPLE_ROOT,
)
from services.api.schemas import (
    HealthResponse,
    ModelStatusResponse,
)
from services.api.routers.seedvc import create_seedvc_router
from services.api.routers.chat import router as chat_router

def create_app(runtime: ModelRuntime | None = None, seed_runtime: Any | None = None) -> FastAPI:
    model_runtime = runtime or ModelRuntime()

    seed_runtime = seed_runtime or SeedRuntime()
    engine_manager = EngineManager(model_runtime, seed_runtime)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        INPUT_ROOT.mkdir(parents=True, exist_ok=True)
        SOURCE_ROOT.mkdir(parents=True, exist_ok=True)
        SAMPLE_ROOT.mkdir(parents=True, exist_ok=True)
        OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
        model_runtime.start()
        seed_runtime.begin_loading()

        async def load_seedvc_at_startup() -> None:
            try:
                await asyncio.to_thread(engine_manager.activate_seedvc)
            except Exception:
                logger.exception("Automatic Seed-VC initialization failed")

        seed_load_task = asyncio.create_task(load_seedvc_at_startup())
        try:
            yield
        finally:
            await seed_load_task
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
    app.include_router(
        create_tts_router(model_runtime, engine_manager, OUTPUT_ROOT)
    )
    app.include_router(chat_router)
    app.include_router(
        create_seedvc_router(
            seed_runtime=seed_runtime,
            engine_manager=engine_manager,
            input_root=INPUT_ROOT,
            source_root=SOURCE_ROOT,
            sample_root=SAMPLE_ROOT,
            output_root=OUTPUT_ROOT,
        )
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


    def result_response(result_id: str, download: bool) -> FileResponse:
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
        return result_response(result_id, download=False)

    @app.get("/api/results/{result_id}/download")
    async def download_result(result_id: str) -> FileResponse:
        return result_response(result_id, download=True)

    return app


app = create_app()
