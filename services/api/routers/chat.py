import logging

from fastapi import APIRouter, HTTPException

from services.api.openai_service import generate_answer
from services.api.schemas import ChatRequest, ChatResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/api/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    question = request.question.strip()

    if not question:
        raise HTTPException(
            status_code=422,
            detail="Wpisz pytanie.",
        )

    try:
        answer = generate_answer(question)
    except Exception as exc:
        logger.error("OpenAI request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail="Nie udało się uzyskać odpowiedzi OpenAI.",
        ) from exc

    return ChatResponse(answer=answer)