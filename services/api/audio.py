import asyncio
import os
import subprocess
import tempfile
import uuid
from pathlib import Path

import soundfile as sf
from fastapi import HTTPException, UploadFile

from services.api.config import (
    ALLOWED_AUDIO,
    ALLOWED_TTS_AUDIO,
    MAX_SEED_AUDIO_BYTES,
    MIN_SEED_SECONDS,
    MAX_SEED_SECONDS,
)

def audio_extension(
    upload: UploadFile,
    allowed_types: dict[str, set[str]] = ALLOWED_TTS_AUDIO,
) -> str:
    suffix = Path(upload.filename or "").suffix.lower()
    content_type = (upload.content_type or "").lower().split(";", maxsplit=1)[0].strip()
    generic_type = content_type in {"", "application/octet-stream", "binary/octet-stream"}

    if suffix not in allowed_types or (
        not generic_type and content_type not in allowed_types[suffix]
    ):
        formats = ", ".join(extension[1:].upper() for extension in allowed_types)
        raise HTTPException(
            status_code=415,
            detail=f"Obsługiwane formaty audio: {formats}.",
        )

    return suffix

def validate_audio_signature(data: bytes, suffix: str) -> None:
    valid = {
        ".wav": len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE",
        ".flac": data.startswith(b"fLaC"),
        ".mp3": data.startswith(b"ID3") or (
            len(data) >= 2 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0
        ),
        ".m4a": len(data) >= 12 and data[4:8] == b"ftyp",
        ".opus": data.startswith(b"OggS") and b"OpusHead" in data[:256],
        ".ogg": data.startswith(b"OggS") and b"OpusHead" not in data[:256],
    }[suffix]

    if not valid:
        raise HTTPException(
            status_code=415,
            detail="Rozszerzenie pliku nie zgadza się z zawartością audio.",
        )


def safe_audio_stem(filename: str) -> str:
    stem = Path(filename).stem
    sanitized = "".join(
        character if character.isalnum() or character in "._-" else "_"
        for character in stem
    )
    return sanitized.strip("._-")[:64] or "audio"


async def save_seed_audio(
    upload: UploadFile,
    role: str,
    destination: Path,
    input_root: Path,
) -> tuple[str, Path]:
    suffix = audio_extension(upload, ALLOWED_AUDIO)
    data = await upload.read(MAX_SEED_AUDIO_BYTES + 1)

    if len(data) > MAX_SEED_AUDIO_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"{role}: plik może mieć maksymalnie 40 MB.",
        )

    try:
        validate_audio_signature(data, suffix)
    except HTTPException as exc:
        raise HTTPException(
            status_code=415,
            detail=f"{role}: {exc.detail}",
        ) from exc

    staging_root = input_root / ".staging"
    staging_root.mkdir(parents=True, exist_ok=True)

    handle = tempfile.NamedTemporaryFile(
        prefix="voice-studio-seedvc-",
        suffix=suffix,
        dir=staging_root,
        delete=False,
    )
    temporary_path = Path(handle.name)
    decoded_path: Path | None = None

    try:
        handle.write(data)
        handle.close()

        decoded_path = staging_root / f"voice-studio-seedvc-{uuid.uuid4().hex}.wav"

        def decode_audio() -> float:
            import imageio_ffmpeg

            command = [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-y", "-v", "error",
                "-i", str(temporary_path),
                "-vn", "-ac", "1",
                "-ar", "22050",
                "-c:a", "pcm_s16le",
                str(decoded_path),
            ]

            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            subprocess.run(
                command,
                capture_output=True,
                check=True,
                timeout=120,
                creationflags=flags,
            )
            return float(sf.info(str(decoded_path)).duration)

        try:
            duration = await asyncio.to_thread(decode_audio)
        except Exception as exc:
            raise HTTPException(
                status_code=415,
                detail=f"{role}: nie można zdekodować tego pliku audio.",
            ) from exc

        if duration < MIN_SEED_SECONDS - 0.05 or duration > MAX_SEED_SECONDS + 0.05:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"{role}: nagranie musi trwać od {MIN_SEED_SECONDS:g} "
                    f"do {MAX_SEED_SECONDS:g} s (wykryto {duration:.2f} s)."
                ),
            )

        destination.mkdir(parents=True, exist_ok=True)
        audio_id = uuid.uuid4().hex
        safe_stem = safe_audio_stem(upload.filename or "audio")
        stored_path = destination / f"{audio_id}_{safe_stem}.wav"
        decoded_path.replace(stored_path)

        return audio_id, stored_path

    finally:
        handle.close()
        temporary_path.unlink(missing_ok=True)
        if decoded_path is not None:
            decoded_path.unlink(missing_ok=True)