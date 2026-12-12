"""Parent-process bridge to the pinned Seed-VC worker environment."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger("voice_studio.seedvc")


class SeedVCError(RuntimeError):
    """A safe, user-facing Seed-VC worker error."""


class SeedVCAdapter:
    """Own one persistent worker process so its model loads only once."""

    def __init__(
        self,
        worker_python: Path | None = None,
        upstream_dir: Path | None = None,
        model_directory: Path | None = None,
    ) -> None:
        data_root = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "VoiceStudio"
        repo_root = Path(__file__).resolve().parents[2]
        self.worker_python = worker_python or Path(
            os.environ.get("VOICE_STUDIO_SEEDVC_PYTHON", repo_root / ".venv-seedvc" / "Scripts" / "python.exe")
        )
        self.upstream_dir = upstream_dir or Path(
            os.environ.get("VOICE_STUDIO_SEEDVC_UPSTREAM", data_root / "upstream" / "seed-vc")
        )
        self.model_directory = model_directory or Path(
            os.environ.get("VOICE_STUDIO_SEEDVC_MODEL_DIR", data_root / "models" / "SeedVC")
        )
        self._process: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()
        self._stderr_thread: threading.Thread | None = None

    @property
    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def load(self) -> dict[str, Any]:
        with self._lock:
            if self.is_running:
                return {"device": "cuda", "sample_rate": 22_050}
            if not self.worker_python.is_file():
                raise SeedVCError("Brakuje środowiska Seed-VC. Uruchom scripts/setup-seedvc.ps1.")
            if not (self.upstream_dir / "app_vc.py").is_file():
                raise SeedVCError("Brakuje przypiętego kodu Seed-VC. Uruchom scripts/setup-seedvc.ps1.")
            required = (
                self.model_directory / "seed_vc" / "DiT_seed_v2_uvit_whisper_small_wavenet_bigvgan_pruned.pth",
                self.model_directory / "seed_vc" / "config_dit_mel_seed_uvit_whisper_small_wavenet.yml",
                self.model_directory / "whisper_small" / "model.safetensors",
                self.model_directory / "bigvgan" / "bigvgan_generator.pt",
                self.model_directory / "campplus" / "campplus_cn_common.bin",
            )
            if any(not item.is_file() for item in required):
                raise SeedVCError("Brakuje lokalnych wag Seed-VC. Uruchom scripts/download-seedvc.ps1.")

            env = os.environ.copy()
            env.update(
                {
                    "VOICE_STUDIO_SEEDVC_UPSTREAM": str(self.upstream_dir),
                    "VOICE_STUDIO_SEEDVC_MODELS": str(self.model_directory),
                    "HF_HUB_OFFLINE": "1",
                    "TRANSFORMERS_OFFLINE": "1",
                    "HF_HUB_DISABLE_TELEMETRY": "1",
                }
            )
            self._process = subprocess.Popen(
                [str(self.worker_python), str(Path(__file__).with_name("worker.py"))],
                cwd=self.upstream_dir,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                bufsize=1,
            )
            self._stderr_thread = threading.Thread(
                target=self._drain_stderr, args=(self._process,), daemon=True
            )
            self._stderr_thread.start()
            response = self._read_response()
            if not response.get("ok"):
                self._stop_locked(terminate=True)
                raise SeedVCError(str(response.get("error") or "Nie udało się załadować Seed-VC."))
            return {"device": response.get("device", "unknown"), "sample_rate": 22_050}

    def convert(self, source_path: Path, target_path: Path, output_path: Path) -> int:
        with self._lock:
            if not self.is_running or self._process is None or self._process.stdin is None:
                raise SeedVCError("Seed-VC nie jest gotowy. Przygotuj silnik i spróbuj ponownie.")
            command = {
                "action": "convert",
                "source": str(source_path),
                "target": str(target_path),
                "output": str(output_path),
            }
            self._process.stdin.write(json.dumps(command) + "\n")
            self._process.stdin.flush()
            response = self._read_response()
            if not response.get("ok"):
                raise SeedVCError(str(response.get("error") or "Konwersja Seed-VC nie powiodła się."))
            if not output_path.is_file():
                raise SeedVCError("Seed-VC nie utworzył pliku wynikowego.")
            return int(response.get("sample_rate", 22_050))

    def close(self, terminate: bool = False) -> None:
        if terminate:
            # Cancellation must interrupt a worker blocked inside inference.
            self._stop_locked(terminate=True)
            return
        with self._lock:
            self._stop_locked(terminate=False)

    def _read_response(self, process: subprocess.Popen[str] | None = None) -> dict[str, Any]:
        process = process or self._process
        if process is None or process.stdout is None:
            raise SeedVCError("Proces Seed-VC nie odpowiada.")
        line = process.stdout.readline()
        if not line:
            raise SeedVCError("Proces Seed-VC zakończył pracę bez odpowiedzi.")
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SeedVCError("Proces Seed-VC zwrócił nieprawidłową odpowiedź.") from exc
        return value if isinstance(value, dict) else {"ok": False}

    def _stop_locked(self, terminate: bool) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        if process.poll() is None and not terminate and process.stdin is not None:
            try:
                process.stdin.write('{"action":"shutdown"}\n')
                process.stdin.flush()
                self._read_response(process)
                process.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired, SeedVCError):
                process.terminate()
        elif process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        if process.stdin:
            process.stdin.close()
        if process.stdout:
            process.stdout.close()
        if process.stderr:
            process.stderr.close()

    @staticmethod
    def _drain_stderr(process: subprocess.Popen[str]) -> None:
        if process.stderr is None:
            return
        for line in process.stderr:
            logger.info("Seed-VC worker: %s", line.rstrip())
