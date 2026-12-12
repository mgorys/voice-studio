from __future__ import annotations

import io
import json
from pathlib import Path

from engines.seed_vc.adapter import SeedVCAdapter
from engines.seed_vc.worker import safe_error


class FakeStdin:
    def __init__(self) -> None:
        self.commands: list[dict[str, str]] = []
        self.stdout: FakeStdout | None = None

    def write(self, value: str) -> int:
        command = json.loads(value)
        self.commands.append(command)
        if command.get("action") == "convert":
            Path(command["output"]).write_bytes(b"mock wav")
        return len(value)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        pass


class FakeStdout:
    def __init__(self) -> None:
        self.responses = iter([
            '{"ok":true,"device":"cuda"}\n',
            '{"ok":true,"sample_rate":22050}\n',
            '{"ok":true}\n',
        ])

    def readline(self) -> str:
        return next(self.responses, "")

    def close(self) -> None:
        pass


class FakeProcess:
    def __init__(self) -> None:
        self.stdin = FakeStdin()
        self.stdout = FakeStdout()
        self.stderr = io.StringIO("")
        self.returncode = None

    def poll(self) -> int | None:
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        self.returncode = 0
        return 0

    def terminate(self) -> None:
        self.returncode = 0

    def kill(self) -> None:
        self.returncode = -9


def test_adapter_uses_persistent_worker_protocol_without_gpu(tmp_path: Path, monkeypatch) -> None:
    worker_python = tmp_path / "python.exe"
    worker_python.touch()
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    (upstream / "app_vc.py").touch()
    models = tmp_path / "models"
    for relative in (
        "seed_vc/DiT_seed_v2_uvit_whisper_small_wavenet_bigvgan_pruned.pth",
        "seed_vc/config_dit_mel_seed_uvit_whisper_small_wavenet.yml",
        "whisper_small/model.safetensors",
        "bigvgan/bigvgan_generator.pt",
        "campplus/campplus_cn_common.bin",
    ):
        asset = models / relative
        asset.parent.mkdir(parents=True, exist_ok=True)
        asset.touch()

    process = FakeProcess()
    monkeypatch.setattr("engines.seed_vc.adapter.subprocess.Popen", lambda *a, **k: process)
    adapter = SeedVCAdapter(worker_python, upstream, models)
    assert adapter.load() == {"device": "cuda", "sample_rate": 22_050}
    source, target, output = tmp_path / "source.wav", tmp_path / "target.wav", tmp_path / "result.wav"
    source.touch()
    target.touch()
    assert adapter.convert(source, target, output) == 22_050
    assert output.read_bytes() == b"mock wav"
    adapter.close()
    assert [command["action"] for command in process.stdin.commands] == ["convert", "shutdown"]


def test_missing_seedvc_dependency_is_reported_with_setup_hint() -> None:
    error = ModuleNotFoundError("No module named 'dac'", name="dac")
    assert safe_error(error) == (
        "Brakuje pakietu dac w środowisku Seed-VC. Uruchom scripts/setup-seedvc.ps1."
    )
