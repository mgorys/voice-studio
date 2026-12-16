import os
from pathlib import Path

# Limity
MAX_TEXT_LENGTH = 2_000
MAX_REFERENCE_BYTES = 12 * 1024 * 1024
MAX_SEED_AUDIO_BYTES = 40 * 1024 * 1024
MIN_SEED_SECONDS = 1.0
MAX_SEED_SECONDS = 60.0

# Formaty audio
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

INPUT_ROOT = Path(
    os.environ.get("VOICE_STUDIO_INPUT_DIR", PROJECT_ROOT / "inputs")
)
SOURCE_ROOT = INPUT_ROOT / "sources"

OUTPUT_ROOT = Path(
    os.environ.get("VOICE_STUDIO_OUTPUT_DIR", PROJECT_ROOT / "outputs")
)

SAMPLE_ROOT = Path(
    os.environ.get("VOICE_STUDIO_SAMPLE_DIR", INPUT_ROOT / "voices")
)

MODEL_DIR = Path(
    os.environ.get(
        "VOICE_STUDIO_MODEL_DIR",
        Path(os.environ.get("LOCALAPPDATA", Path.home()))
        / "VoiceStudio" / "models" / "VoxCPM2",
    )
)