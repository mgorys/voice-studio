"""Long-lived protocol worker running only in the dedicated Seed-VC venv."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import traceback
from pathlib import Path
from types import SimpleNamespace
from typing import Any

PROTOCOL_OUT = sys.stdout
sys.stdout = sys.stderr


def send(payload: dict[str, Any]) -> None:
    PROTOCOL_OUT.write(json.dumps(payload, ensure_ascii=False) + "\n")
    PROTOCOL_OUT.flush()


def safe_error(exc: Exception, converting: bool = False) -> str:
    message = str(exc).lower()
    if isinstance(exc, ModuleNotFoundError):
        package = exc.name or "wymaganego pakietu"
        return f"Brakuje pakietu {package} w środowisku Seed-VC. Uruchom scripts/setup-seedvc.ps1."
    if "out of memory" in message or "not enough memory" in message:
        return "Za mało pamięci GPU dla Seed-VC. Zamknij aplikacje korzystające z GPU i spróbuj ponownie."
    if "minimum 5 gb" in message:
        return "Seed-VC wymaga co najmniej 5 GB wolnej pamięci GPU."
    if "cuda" in message and ("not available" in message or "driver" in message):
        return "Seed-VC wymaga dostępnego GPU NVIDIA z CUDA 12.4."
    if converting:
        return "Konwersja Seed-VC nie powiodła się. Sprawdź nagrania i pamięć GPU."
    return "Nie udało się załadować Seed-VC. Sprawdź scripts/doctor.ps1."


class _DiscardedPreview:
    """The upstream Gradio preview MP3 is unused by this WAV-only web API."""

    def __init__(self, *_: Any, **__: Any) -> None:
        pass

    def export(self, *_: Any, **__: Any) -> io.BytesIO:
        return io.BytesIO()


def load_seedvc() -> tuple[Any, str]:
    import torch
    import yaml

    if not torch.cuda.is_available():
        raise RuntimeError("Seed-VC wymaga dostępnego GPU NVIDIA CUDA 12.4; tryb CPU nie jest obsługiwany.")
    free_vram, _ = torch.cuda.mem_get_info()
    if free_vram < 5 * 1024**3:
        raise RuntimeError("Za mało wolnej pamięci GPU dla Seed-VC; wymagane jest minimum 5 GB wolnego VRAM.")

    upstream = Path(os.environ["VOICE_STUDIO_SEEDVC_UPSTREAM"])
    models = Path(os.environ["VOICE_STUDIO_SEEDVC_MODELS"])
    sys.path.insert(0, str(upstream))
    import app_vc

    device = torch.device("cuda")
    app_vc.device = device
    app_vc.AudioSegment = _DiscardedPreview

    source_config = models / "seed_vc" / "config_dit_mel_seed_uvit_whisper_small_wavenet.yml"
    with source_config.open("r", encoding="utf-8") as handle:
        config = yaml.safe_load(handle)
    config["model_params"]["speech_tokenizer"]["name"] = str(models / "whisper_small")
    config["model_params"]["vocoder"]["name"] = str(models / "bigvgan")

    # app_vc uses its upstream loader for CAMPPlus. Resolve it to the pinned,
    # pre-downloaded artifact so worker startup never contacts a model hub.
    campplus_file = models / "campplus" / "campplus_cn_common.bin"

    def pinned_campplus(repo_id: str, model_filename: str, config_filename: str | None = None):
        if repo_id == "funasr/campplus" and model_filename == "campplus_cn_common.bin":
            return str(campplus_file)
        raise RuntimeError("Seed-VC zażądał nieprzypiętego zasobu modelu.")

    app_vc.load_custom_model_from_hf = pinned_campplus
    with tempfile.TemporaryDirectory(prefix="voice-studio-seedvc-config-") as temporary:
        runtime_config = Path(temporary) / "seed-vc-config.yml"
        runtime_config.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
        args = SimpleNamespace(
            checkpoint=str(models / "seed_vc" / "DiT_seed_v2_uvit_whisper_small_wavenet_bigvgan_pruned.pth"),
            config=str(runtime_config),
            fp16=device.type == "cuda",
        )
        (
            app_vc.model,
            app_vc.semantic_fn,
            app_vc.vocoder_fn,
            app_vc.campplus_model,
            app_vc.to_mel,
            app_vc.mel_fn_args,
        ) = app_vc.load_models(args)
    app_vc.max_context_window = app_vc.sr // app_vc.hop_length * 30
    app_vc.overlap_wave_len = app_vc.overlap_frame_len * app_vc.hop_length
    return app_vc, device.type


def convert(app_vc: Any, command: dict[str, Any]) -> None:
    import soundfile as sf

    final_audio: tuple[int, Any] | None = None
    # Official app_vc.voice_conversion uses these positional arguments and
    # yields (preview_mp3, final_(sample_rate, waveform)) at completion.
    for _, result in app_vc.voice_conversion(
        command["source"], command["target"], diffusion_steps=25,
        length_adjust=1.0, inference_cfg_rate=0.7,
    ):
        if result is not None:
            final_audio = result
    if final_audio is None:
        raise RuntimeError("Seed-VC nie zwrócił końcowego audio.")
    sample_rate, waveform = final_audio
    output = Path(command["output"])
    output.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(output), waveform, int(sample_rate), format="WAV", subtype="PCM_16")


def main() -> None:
    try:
        app_vc, device = load_seedvc()
        send({"ok": True, "device": device, "sample_rate": 22_050})
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        send({"ok": False, "error": safe_error(exc)})
        return

    for line in sys.stdin:
        try:
            command = json.loads(line)
            if command.get("action") == "shutdown":
                import gc
                import torch

                del app_vc
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                send({"ok": True, "stopped": True})
                return
            if command.get("action") != "convert":
                send({"ok": False, "error": "Nieznana komenda Seed-VC."})
                continue
            convert(app_vc, command)
            send({"ok": True, "sample_rate": int(app_vc.sr)})
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            send({"ok": False, "error": safe_error(exc, converting=True)})


if __name__ == "__main__":
    main()
