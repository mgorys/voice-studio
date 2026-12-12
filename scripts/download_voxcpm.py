"""Download the explicitly pinned VoxCPM2 snapshot into user data storage."""

from __future__ import annotations

import argparse
from pathlib import Path

from huggingface_hub import snapshot_download


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-id", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()
    snapshot_download(
        repo_id=args.repo_id,
        revision=args.revision,
        local_dir=args.destination,
    )


if __name__ == "__main__":
    main()
