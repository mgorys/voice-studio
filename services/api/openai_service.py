import os

from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(ENV_PATH)


def generate_answer(question: str) -> str:
    client = OpenAI()

    response = client.responses.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
        instructions="Odpowiadaj po polsku, jasno i zwięźle. "
                     "Twoja odpowiedź będzie odczytywana na głos.",
        input=question,
    )

    return response.output_text