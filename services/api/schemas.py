from pydantic import BaseModel
from pydantic import Field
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

class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)

class ChatResponse(BaseModel):
    answer: str