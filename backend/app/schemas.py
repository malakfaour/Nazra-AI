"""Request/response models. These ARE the contract: FastAPI turns them into the OpenAPI spec."""
from typing import Literal

from pydantic import BaseModel, Field

Language = Literal["en", "ar", "fr"]


class AskResponse(BaseModel):
    transcript: str = Field(description="What Whisper heard")
    language: Language = Field(description="Language of the question and of the answer")
    answer: str = Field(description="Short spoken answer, based only on retrieved frames")
    frame_ids: list[int] = Field(description="Frames the answer was based on")
    confidence: float = Field(ge=0, le=1, description="0-1; below the threshold the answer is 'I'm not sure'")


class HealthResponse(BaseModel):
    status: Literal["ok"]
    mock: bool


class QAItem(BaseModel):
    id: int
    asked_at: str = Field(description="ISO 8601 UTC timestamp")
    transcript: str
    language: Language
    answer: str
    frame_ids: list[int]
    confidence: float


class Event(BaseModel):
    type: Literal["status", "qa"]
    stage: str = Field(description="idle | transcribing | searching | answering | done")
    ts: str
    detail: dict = {}
