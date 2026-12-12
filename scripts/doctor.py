"""Read-only environment and local model diagnostics."""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", required=True, type=Path)
    parser.add_argument("--model-directory", required=True, type=Path)
    parser.add_argument("--seed-python", required=True, type=Path)
    parser.add_argument("--seed-upstream", required=True, type=Path)
    parser.add_argument("--seed-model-directory", required=True, type=Path)
    args = parser.parse_args()

    print("Voice Studio — diagnostyka")
    print(f"Python: {sys.version.split()[0]}")
    modules = ("fastapi", "uvicorn", "voxcpm", "torch", "soundfile", "huggingface_hub")
    for name in modules:
        available = importlib.util.find_spec(name) is not None
        print(f"  {name}: {'dostępny' if available else 'brak'}")
    if importlib.util.find_spec("torch") is not None:
        import torch

        print(f"  PyTorch: {torch.__version__}")
        print(f"  CUDA dostępna: {torch.cuda.is_available()}")
        if torch.cuda.is_available():
            print(f"  GPU: {torch.cuda.get_device_name(0)}")

    if (args.model_directory / "config.json").is_file():
        print("Model VoxCPM2: dostępny lokalnie")
    else:
        print("Model VoxCPM2: brak lokalnych wag; uruchom scripts/download-models.ps1.")

    vite = args.repo_root / "apps" / "web" / "node_modules" / "vite" / "bin" / "vite.js"
    print(f"Zależności web: {'dostępne' if vite.is_file() else 'brak'}")

    seed_python = args.seed_python
    print(f"Seed-VC Python 3.10: {'dostępny' if seed_python.is_file() else 'brak (.venv-seedvc)'}")
    marker = args.seed_upstream / ".voice-studio-revision"
    print(f"Przypięty kod Seed-VC: {'dostępny' if marker.is_file() else 'brak (uruchom scripts/setup-seedvc.ps1)'}")
    seed_files = (
        args.seed_model_directory / "seed_vc" / "DiT_seed_v2_uvit_whisper_small_wavenet_bigvgan_pruned.pth",
        args.seed_model_directory / "whisper_small" / "model.safetensors",
        args.seed_model_directory / "bigvgan" / "bigvgan_generator.pt",
        args.seed_model_directory / "campplus" / "campplus_cn_common.bin",
    )
    print(f"Checkpointy Seed-VC: {'dostępne' if all(path.is_file() for path in seed_files) else 'brak (uruchom scripts/download-seedvc.ps1)'}")
    required_gb = 3.0
    usage = shutil.disk_usage(args.seed_model_directory.parent if args.seed_model_directory.parent.exists() else args.repo_root)
    print(f"Wolne miejsce dla modeli Seed-VC: {usage.free / (1024 ** 3):.1f} GB (zalecane co najmniej {required_gb:.0f} GB)")
    if seed_python.is_file():
        probe = subprocess.run(
            [str(seed_python), "-c", "import importlib.util,json,torch; print(json.dumps({'torch':torch.__version__,'cuda':torch.cuda.is_available(),'gpu':torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,'dac':importlib.util.find_spec('dac') is not None}))"],
            capture_output=True,
            text=True,
            check=False,
        )
        if probe.returncode == 0:
            try:
                result = json.loads(probe.stdout.strip().splitlines()[-1])
                print(f"  Seed-VC PyTorch: {result['torch']}; CUDA: {result['cuda']}; GPU: {result['gpu'] or 'brak'}")
                print(f"  descript-audio-codec (dac): {'dostępny' if result['dac'] else 'brak; uruchom scripts/setup-seedvc.ps1'}")
            except (json.JSONDecodeError, KeyError, IndexError):
                print("  Seed-VC PyTorch: nie udało się odczytać diagnostyki.")
        else:
            print("  Seed-VC PyTorch/CUDA: zależności niekompletne.")


if __name__ == "__main__":
    main()
