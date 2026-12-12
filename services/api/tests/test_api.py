from __future__ import annotations

import time
import tempfile
import io
import subprocess
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from services.api import app as api_module
from services.api.app import ModelRuntime, create_app
from services.api.engine_manager import SeedRuntime


class FakeAdapter:
    device = "cpu"
    sample_rate = 16_000

    def load(self) -> None:
        return None

    def generate(self, text: str, reference_wav_path: str | None = None) -> np.ndarray:
        assert text
        if reference_wav_path is not None:
            assert Path(reference_wav_path).is_file()
        return np.zeros(1600, dtype=np.float32)


class BrokenAdapter(FakeAdapter):
    def load(self) -> None:
        raise RuntimeError("model load failed")


class FakeSeedAdapter:
    def load(self) -> dict[str, str]:
        return {"device": "mock-cuda"}

    def convert(self, source: Path, target: Path, output: Path) -> int:
        assert source.is_file() and target.is_file()
        import soundfile as sf

        sf.write(output, np.zeros(2205, dtype=np.float32), 22_050, format="WAV")
        return 22_050

    def close(self, terminate: bool = False) -> None:
        return None


def make_seed_wav(duration: float = 1.0, sample_rate: int = 22_050, channels: int = 1) -> bytes:
    import soundfile as sf

    buffer = io.BytesIO()
    frames = int(duration * sample_rate)
    audio = np.zeros(frames, dtype=np.float32) if channels == 1 else np.zeros((frames, channels), dtype=np.float32)
    sf.write(buffer, audio, sample_rate, format="WAV")
    return buffer.getvalue()


def make_seed_mp3(tmp_path: Path) -> bytes:
    import imageio_ffmpeg

    source = tmp_path / "source.wav"
    target = tmp_path / "source.mp3"
    source.write_bytes(make_seed_wav())
    subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-i", str(source), "-c:a", "libmp3lame", str(target)],
        check=True,
        capture_output=True,
        timeout=30,
    )
    return target.read_bytes()


def wait_for_state(runtime: ModelRuntime, state: str) -> None:
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if runtime.status()["state"] == state:
            return
        time.sleep(0.01)
    raise AssertionError(f"runtime did not reach {state}: {runtime.status()}")


def wait_for_seed_ready(client: TestClient) -> None:
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        response = client.get("/api/seedvc/status")
        if response.json()["state"] == "ready":
            return
        if response.json()["state"] == "error":
            raise AssertionError(response.json()["error"])
        time.sleep(0.01)
    raise AssertionError(f"Seed-VC nie osiągnął stanu ready: {client.get('/api/seedvc/status').json()}")


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(api_module, "INPUT_ROOT", tmp_path / "inputs")
    monkeypatch.setattr(api_module, "SOURCE_ROOT", tmp_path / "inputs" / "sources")
    monkeypatch.setattr(api_module, "SAMPLE_ROOT", tmp_path / "inputs" / "voices")
    monkeypatch.setattr(api_module, "OUTPUT_ROOT", tmp_path / "outputs")
    runtime = ModelRuntime(adapter_factory=FakeAdapter)
    app = create_app(runtime, SeedRuntime(adapter_factory=FakeSeedAdapter))
    with TestClient(app) as test_client:
        wait_for_state(runtime, "ready")
        wait_for_seed_ready(test_client)
        yield test_client


def test_health_and_loaded_model_status(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok", "service": "voice-studio-api"}
    status = client.get("/api/model/status").json()
    assert status["state"] == "ready"
    assert status["device"] == "cpu"


def test_model_loading_status_returns_202_until_terminal_state() -> None:
    runtime = ModelRuntime(adapter_factory=FakeAdapter)
    runtime.start = lambda: None  # type: ignore[method-assign]
    runtime._load_done.set()
    with TestClient(create_app(runtime, SeedRuntime(adapter_factory=FakeSeedAdapter))) as client:
        response = client.get("/api/model/status")
        assert response.status_code == 202
        assert response.json()["state"] == "loading"


def test_seedvc_loads_automatically_and_converts_audio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_module, "INPUT_ROOT", tmp_path / "inputs")
    monkeypatch.setattr(api_module, "SOURCE_ROOT", tmp_path / "inputs" / "sources")
    monkeypatch.setattr(api_module, "SAMPLE_ROOT", tmp_path / "inputs" / "voices")
    monkeypatch.setattr(api_module, "OUTPUT_ROOT", tmp_path / "outputs")
    runtime = ModelRuntime(adapter_factory=FakeAdapter)
    seed = SeedRuntime(adapter_factory=FakeSeedAdapter)
    with TestClient(create_app(runtime, seed)) as client:
        wait_for_state(runtime, "ready")
        wait_for_seed_ready(client)
        assert client.get("/api/seedvc/status").json()["state"] == "ready"

        sample = client.post("/api/seedvc/samples", files={"audio": ("target.wav", make_seed_wav(), "audio/wav")})
        assert sample.status_code == 201
        assert runtime.status()["state"] == "ready"
        converted = client.post("/api/seedvc/convert", data={"target_sample_id": sample.json()["id"]}, files={
            "source_audio": ("source.wav", make_seed_wav(), "audio/wav"),
        })
        assert converted.status_code == 200, converted.text
        result = converted.json()
        assert result["sample_rate"] == 22_050
        assert client.get(result["audio_url"]).content.startswith(b"RIFF")
        assert client.get(result["download_url"]).status_code == 200
        long_source = client.post("/api/seedvc/convert", data={"target_sample_id": sample.json()["id"]}, files={
            "source_audio": ("long-source.wav", make_seed_wav(31.0), "audio/wav"),
        })
        assert long_source.status_code == 200, long_source.text


def test_seedvc_rejects_bad_audio_before_inference(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_module, "OUTPUT_ROOT", tmp_path / "outputs")
    seed = SeedRuntime(adapter_factory=FakeSeedAdapter)
    with TestClient(create_app(ModelRuntime(adapter_factory=FakeAdapter), seed)) as client:
        wait_for_seed_ready(client)
        sample = client.post("/api/seedvc/samples", files={"audio": ("target.wav", make_seed_wav(), "audio/wav")}).json()
        bad_type = client.post("/api/seedvc/convert", files={
            "source_audio": ("source.mp3", b"NOTMP3", "audio/mpeg"),
        }, data={"target_sample_id": sample["id"]})
        assert bad_type.status_code == 415
        bad_duration = client.post("/api/seedvc/convert", files={
            "source_audio": ("source.wav", make_seed_wav(0.5), "audio/wav"),
        }, data={"target_sample_id": sample["id"]})
        assert bad_duration.status_code == 422


def test_seedvc_sample_library_stores_audio_outside_outputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_module, "INPUT_ROOT", tmp_path / "inputs")
    monkeypatch.setattr(api_module, "SAMPLE_ROOT", tmp_path / "samples")
    with TestClient(create_app(ModelRuntime(adapter_factory=FakeAdapter), SeedRuntime(adapter_factory=FakeSeedAdapter))) as client:
        response = client.post("/api/seedvc/samples", files={
            "audio": ("voice.wav", make_seed_wav(), "audio/wav"),
        })
        assert response.status_code == 201
        sample = response.json()
        assert sample["filename"] == "voice.wav"
        listing = client.get("/api/seedvc/samples")
        assert listing.json() == [sample]
        assert client.get(sample["audio_url"]).content.startswith(b"RIFF")
        assert not list((tmp_path / "outputs").glob("*.wav"))


def test_seedvc_accepts_multichannel_wav_and_persists_inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_module, "INPUT_ROOT", tmp_path / "inputs")
    monkeypatch.setattr(api_module, "SOURCE_ROOT", tmp_path / "inputs" / "sources")
    monkeypatch.setattr(api_module, "SAMPLE_ROOT", tmp_path / "inputs" / "voices")
    seed = SeedRuntime(adapter_factory=FakeSeedAdapter)
    with TestClient(create_app(ModelRuntime(adapter_factory=FakeAdapter), seed)) as client:
        import soundfile as sf

        buffer = io.BytesIO()
        sf.write(buffer, np.zeros((22_050, 4), dtype=np.float32), 22_050, format="WAV")
        wav = buffer.getvalue()
        sample = client.post("/api/seedvc/samples", files={
            "audio": ("target.wav", wav, "audio/wav"),
        })
        assert sample.status_code == 201, sample.text
        assert sample.json()["filename"] == "target.wav"
        wait_for_seed_ready(client)
        converted = client.post("/api/seedvc/convert", data={"target_sample_id": sample.json()["id"]}, files={
            "source_audio": ("source.wav", wav, "audio/wav"),
        })
        assert converted.status_code == 200, converted.text
        assert len(list((tmp_path / "inputs" / "sources").glob("*.wav"))) == 1


def test_seedvc_decodes_mp3_uploads_to_wav(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_module, "INPUT_ROOT", tmp_path / "inputs")
    monkeypatch.setattr(api_module, "SOURCE_ROOT", tmp_path / "inputs" / "sources")
    monkeypatch.setattr(api_module, "SAMPLE_ROOT", tmp_path / "inputs" / "voices")
    mp3 = make_seed_mp3(tmp_path)
    with TestClient(create_app(ModelRuntime(adapter_factory=FakeAdapter), SeedRuntime(adapter_factory=FakeSeedAdapter))) as client:
        sample = client.post("/api/seedvc/samples", files={
            "audio": ("voice.mp3", mp3, "audio/mpeg"),
        })
        assert sample.status_code == 201, sample.text
        assert sample.json()["filename"].endswith(".wav")
        assert client.get(sample.json()["audio_url"]).content.startswith(b"RIFF")


def test_cors_is_limited_to_local_vite_origin(client: TestClient) -> None:
    preflight_headers = {
        "Origin": "http://127.0.0.1:5173",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
    }
    allowed = client.options("/api/tts", headers=preflight_headers)
    assert allowed.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"

    localhost = client.options(
        "/api/tts", headers={**preflight_headers, "Origin": "http://localhost:5173"}
    )
    assert localhost.headers.get("access-control-allow-origin") == "http://localhost:5173"

    denied = client.options("/api/tts", headers={**preflight_headers, "Origin": "http://example.com"})
    assert "access-control-allow-origin" not in denied.headers


def test_synthesis_saves_and_serves_local_wav(client: TestClient) -> None:
    response = client.post("/api/tts", data={"text": "Dzień dobry, Voice Studio."})
    assert response.status_code == 200
    result = response.json()
    assert result["sample_rate"] == 16_000
    assert client.get(result["audio_url"]).headers["content-type"] == "audio/wav"
    download = client.get(result["download_url"])
    assert download.status_code == 200
    assert download.content.startswith(b"RIFF")


def test_reference_audio_is_temporary_and_accepted(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    wav = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 32
    response = client.post(
        "/api/tts",
        data={"text": "Tekst z próbką."},
        files={"reference_audio": ("voice.wav", wav, "audio/wav")},
    )
    assert response.status_code == 200
    assert response.json()["id"]
    assert not list(tmp_path.glob("voice-studio-reference-*.wav"))


def test_rejects_empty_or_too_long_text(client: TestClient) -> None:
    assert client.post("/api/tts", data={"text": "  "}).status_code == 422
    assert client.post("/api/tts", data={"text": "x" * 2001}).status_code == 422


def test_rejects_unsupported_or_misidentified_audio(client: TestClient) -> None:
    unsupported = client.post(
        "/api/tts", data={"text": "test"}, files={"reference_audio": ("voice.ogg", b"OggS", "audio/ogg")}
    )
    assert unsupported.status_code == 415
    invalid_wav = client.post(
        "/api/tts", data={"text": "test"}, files={"reference_audio": ("voice.wav", b"not wav", "audio/wav")}
    )
    assert invalid_wav.status_code == 415


def test_rejects_reference_larger_than_limit(client: TestClient) -> None:
    too_large = b"RIFF\x24\x00\x00\x00WAVE" + b"0" * (12 * 1024 * 1024)
    response = client.post(
        "/api/tts", data={"text": "test"}, files={"reference_audio": ("voice.wav", too_large, "audio/wav")}
    )
    assert response.status_code == 413


def test_model_load_error_is_visible_and_blocks_generation() -> None:
    runtime = ModelRuntime(adapter_factory=BrokenAdapter)
    with TestClient(create_app(runtime, SeedRuntime(adapter_factory=FakeSeedAdapter))) as client:
        wait_for_state(runtime, "error")
        status = client.get("/api/model/status").json()
        assert status["state"] == "error"
        assert "Nie udało się załadować" in status["error"]
        response = client.post("/api/tts", data={"text": "Nie generuj."})
        assert response.status_code == 503
        assert "C:\\" not in response.text


def test_result_id_does_not_allow_arbitrary_paths(client: TestClient) -> None:
    assert client.get("/api/results/..%2F..%2Fsecret/audio").status_code == 404
