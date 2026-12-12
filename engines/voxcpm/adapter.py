"""Small, local-only adapter around the official VoxCPM2 Python package."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


class ModelNotInstalledError(RuntimeError):
    """Raised when the model snapshot is not available on this machine."""


class VoxCPMAdapter:
    """Loads VoxCPM2 once and exposes text-to-speech generation."""

    def __init__(self, model_dir: Path | None = None) -> None:
        default_data_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "VoiceStudio"
        self.model_dir = model_dir or Path(
            os.environ.get("VOICE_STUDIO_MODEL_DIR", default_data_dir / "models" / "VoxCPM2")
        )
        self.model: Any | None = None
        self.device = "unknown"
        self.sample_rate = 48_000

    def load(self) -> None:
        if not self.model_dir.is_dir() or not (self.model_dir / "config.json").is_file():
            raise ModelNotInstalledError(
                "Brak lokalnego modelu VoxCPM2. Pobierz go poleceniem scripts/download-models.ps1."
            )

        try:
            import torch
            from voxcpm import VoxCPM
        except ImportError as exc:
            raise RuntimeError(
                "Brakuje zależności VoxCPM2. Uruchom ponownie scripts/setup.ps1."
            ) from exc

        if torch.cuda.is_available():
            self.device = "cuda"
        elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            self.device = "mps"
        else:
            self.device = "cpu"

        self.model = VoxCPM.from_pretrained(
            str(self.model_dir),
            local_files_only=True,
            load_denoiser=False,
            optimize=False,
            device=self.device,
        )
        self.sample_rate = int(self.model.tts_model.sample_rate)

    def generate(self, text: str, reference_wav_path: str | None = None) -> Any:
        if self.model is None:
            raise RuntimeError("Model nie został załadowany.")
        kwargs: dict[str, Any] = {
            "text": text,
            "cfg_value": 2.0,
            "inference_timesteps": 10,
            "normalize": False,
            "denoise": False,
        }
        if reference_wav_path is not None:
            kwargs["reference_wav_path"] = reference_wav_path
        return self.model.generate(**kwargs)

    def unload(self) -> None:
        """Release the model before another engine takes ownership of the GPU."""
        self.model = None
        try:
            import gc
            import torch

            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass
