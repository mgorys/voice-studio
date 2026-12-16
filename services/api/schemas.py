from pydantic import BaseModel

class HealthResponse(BaseModel):
    status: str
    service: str


class ModelStatusResponse(BaseModel):
    state: str
    device: str | None
    message: str
    error: str | None


class GenerateResponse(BaseModel):
    id: str
    filename: str
    sample_rate: int
    audio_url: str
    download_url: str