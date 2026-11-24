"""Visual Q&A assistant backend (Malak). Run from /backend:

    uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

Docs / OpenAPI spec: http://localhost:8000/docs  and  /openapi.json
MOCK=1 (default) returns canned answers; MOCK=0 runs the real pipeline (Whisper on CPU + Gemini; set GEMINI_API_KEY).
"""
import asyncio
import logging
import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from . import history, pipeline, stt
from .config import settings
from .events import hub, now_iso
from .schemas import AskResponse, HealthResponse, QAItem

log = logging.getLogger("uvicorn.error")  # shown in the uvicorn terminal


def _preload_whisper() -> None:
    try:
        stt._get_model()
        log.info("Whisper %s loaded", settings.whisper_model)
    except Exception:  # the first question will try again and report the real error
        log.exception("Whisper preload failed")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    history.load()
    if not settings.mock and settings.whisper_preload:
        # in the background: the server answers /health at once while the model loads
        asyncio.get_running_loop().run_in_executor(None, _preload_whisper)
    yield


app = FastAPI(
    title="Nazra API",
    version="0.1.0",
    description="Ask a spoken question about what the camera recently saw.",
    lifespan=lifespan,
)
# lets browser pages (the dashboard) read /qa-history; the API has no cookies or logins
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])

MOCK_ANSWERS = {
    "en": "I'm not sure. This is a mock answer.",
    "ar": "لست متأكدًا. هذه إجابة تجريبية.",
    "fr": "Je ne suis pas sûr. Ceci est une réponse fictive.",
}
MOCK_TRANSCRIPTS = {
    "en": "What is in front of me?",
    "ar": "ماذا يوجد أمامي؟",
    "fr": "Qu'y a-t-il devant moi ?",
}


@app.get("/health", response_model=HealthResponse, tags=["system"])
async def health() -> HealthResponse:
    return HealthResponse(status="ok", mock=settings.mock)


@app.post("/ask", response_model=AskResponse, tags=["qa"])
async def ask(
    audio: Annotated[UploadFile, File(description="Short recording of the question (wav/m4a/mp3)")],
    language: Annotated[
        Literal["auto", "en", "ar", "fr"], Form(description="Spoken language, or 'auto' to detect")
    ] = "auto",
) -> AskResponse:
    """Audio in -> transcript, answer, frame ids, confidence out."""
    if settings.mock:
        await audio.read()
        lang = "en" if language == "auto" else language
        await hub.publish("status", "transcribing")
        await hub.publish("status", "searching")
        await hub.publish("status", "answering")
        result = AskResponse(
            transcript=MOCK_TRANSCRIPTS[lang],
            language=lang,
            answer=MOCK_ANSWERS[lang],
            frame_ids=[],
            confidence=0.0,
        )
    else:
        suffix = Path(audio.filename or "q.wav").suffix or ".wav"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(await audio.read())
        try:
            result = await pipeline.run(tmp.name, language)
        finally:
            os.unlink(tmp.name)

    history.add(result)
    await hub.publish("qa", "done", answer=result.answer)
    await hub.publish("status", "idle")
    return result


@app.get("/qa-history", response_model=list[QAItem], tags=["qa"])
async def qa_history(limit: int = 50) -> list[QAItem]:
    """Newest first. Used by the dashboard."""
    return history.recent(limit)


@app.websocket("/events")
async def events(ws: WebSocket) -> None:
    """Live status: {type, stage, ts, detail}. Stages: transcribing, searching, answering, idle."""
    await hub.connect(ws)
    try:
        await ws.send_json({"type": "status", "stage": "idle", "ts": now_iso(), "detail": {}})
        while True:
            await ws.receive_text()  # keep the socket open; clients don't need to send anything
    except WebSocketDisconnect:
        hub.disconnect(ws)
