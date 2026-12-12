"""Download only the Seed-VC assets pinned in configs/models.lock.yaml."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

import yaml
from huggingface_hub import snapshot_download


PATTERNS = {
    "seed_vc": [
        "DiT_seed_v2_uvit_whisper_small_wavenet_bigvgan_pruned.pth",
        "config_dit_mel_seed_uvit_whisper_small_wavenet.yml",
    ],
    "whisper_small": [
        "config.json", "model.safetensors", "preprocessor_config.json", "vocab.json",
        "merges.txt", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json",
        "added_tokens.json",
    ],
    "bigvgan": ["config.json", "bigvgan_generator.pt"],
    "campplus": ["campplus_cn_common.bin"],
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lockfile", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()

    lock: dict[str, Any] = yaml.safe_load(args.lockfile.read_text(encoding="utf-8"))
    checkpoints = lock["models"]["seed_vc"]["checkpoints"]
    args.destination.mkdir(parents=True, exist_ok=True)
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

    for name, patterns in PATTERNS.items():
        spec = checkpoints[name]
        target = args.destination / name
        print(f"Pobieranie {spec['repo_id']} ({spec['revision']}) -> {name}", flush=True)
        snapshot_download(
            repo_id=spec["repo_id"],
            revision=spec["revision"],
            local_dir=target,
            allow_patterns=patterns,
            max_workers=4,
        )

    print(f"Przypięte zasoby Seed-VC zapisano poza repozytorium: {args.destination}")


if __name__ == "__main__":
    main()
