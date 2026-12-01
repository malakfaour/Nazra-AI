"""Visual Q&A assistant backend (Malak). Run from /backend:

    uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

Docs / OpenAPI spec: http://localhost:8000/docs  and  /openapi.json
MOCK=1 (default) returns canned answers; MOCK=0 runs the real pipeline (Whisper on CPU + Gemini; set GEMINI_API_KEY).
"""
import asyncio
import logging
import os
import tempfile
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import camera_modes, history, memory_view, pipeline, safety, stt, tts
from .config import settings
from .events import hub, now_iso
from .schemas import AskResponse, HealthResponse, QAItem
from .vlm import VLMUnavailable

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
    camera_modes.live_sessions.sessions.clear()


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


@app.post("/transcribe", tags=["voice"])
async def transcribe_command(
    audio: Annotated[UploadFile, File()],
    language: Annotated[Literal["auto", "en", "ar"], Form()] = "auto",
) -> dict[str, str]:
    """Short foreground command transcription without search or Gemini."""
    started = time.perf_counter()
    data = await audio.read(2_000_001)
    if not data or len(data) > 2_000_000:
        raise HTTPException(413, "audio is empty or too large")
    suffix = Path(audio.filename or "command.wav").suffix or ".wav"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(data)
    try:
        text, detected, _ = await asyncio.to_thread(stt.transcribe, tmp.name,
            None if language == "auto" else language)
    finally:
        os.unlink(tmp.name)
    log.info("NAZRA_VOICE transcribe bytes=%d requested_language=%s detected_language=%s chars=%d duration=%.2fs",
             len(data), language, detected, len(text), time.perf_counter() - started)
    return {"text": text, "language": detected if detected in {"en", "ar"} else "en"}


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)
    language: Literal["en", "ar"] = "en"


@app.post("/tts", tags=["voice"], response_class=Response, responses={200: {"content": {"audio/wav": {}}}})
async def text_to_speech(req: TTSRequest) -> Response:
    """Speak an answer with Piper (runs on this laptop, so the phone needs no installed voice)."""
    if not req.text.strip():
        raise HTTPException(422, "text is empty")
    try:
        wav = await tts.synthesize(req.text, req.language)
    except tts.TTSUnavailable as e:
        raise HTTPException(e.status, e.detail) from e
    return Response(content=wav, media_type="audio/wav")


@app.post("/capture/analyze", response_model=AskResponse, tags=["camera"])
async def analyze_capture(
    image: Annotated[UploadFile, File(description="Current camera still (JPEG or PNG)")],
    language: Annotated[Literal["en", "ar"], Form()] = "en",
    question: Annotated[str | None, Form()] = None,
    question_audio: Annotated[UploadFile | None, File()] = None,
    task: Annotated[Literal["describe", "read_text"], Form()] = "describe",
) -> AskResponse:
    """Answer from this upload alone; never substitute a stored frame."""
    request_id = uuid.uuid4().hex[:8]
    started = time.perf_counter()
    data = camera_modes.normalized_image(await image.read(settings.capture_max_bytes + 1))
    normalized_at = time.perf_counter()
    spoken = (question or "").strip()
    if question_audio is not None:
        suffix = Path(question_audio.filename or "question.wav").suffix or ".wav"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(await question_audio.read())
        try:
            spoken, _, _ = await asyncio.to_thread(stt.transcribe, tmp.name, language)
        finally:
            os.unlink(tmp.name)
    transcribed_at = time.perf_counter()
    try:
        answer = await camera_modes.describe(data, language, spoken or None, task=task)
    except VLMUnavailable:
        answer = safety.unavailable(language)
    result = AskResponse(transcript=spoken, language=language, answer=answer, frame_ids=[],
                         confidence=0.0 if answer in {safety.not_sure(language), safety.unavailable(language)} else 1.0)
    answered_at = time.perf_counter()
    history.add(result)
    log.info("NAZRA_CAPTURE id=%s task=%s normalize=%.2fs stt=%.2fs gemini=%.2fs history=%.2fs total=%.2fs",
             request_id, task, normalized_at - started, transcribed_at - normalized_at,
             answered_at - transcribed_at, time.perf_counter() - answered_at, time.perf_counter() - started)
    return result


@app.post("/live/start", response_model=camera_modes.Description, tags=["camera"])
async def start_live(language: Annotated[Literal["en", "ar"], Form()] = "en"):
    return camera_modes.live_sessions.start(language)


@app.get("/live/{session_id}/next", response_model=camera_modes.Description, tags=["camera"])
async def next_live(session_id: str):
    return await camera_modes.live_sessions.next(session_id)


@app.post("/live/{session_id}/frame", response_model=camera_modes.Description, tags=["camera"])
async def live_frame(session_id: str, image: Annotated[UploadFile, File()]):
    started = time.perf_counter()
    data = camera_modes.normalized_image(await image.read(settings.capture_max_bytes + 1))
    normalized_at = time.perf_counter()
    result = await camera_modes.live_sessions.submit_frame(session_id, data)
    log.info("NAZRA_LIVE session=%s status=%s normalize=%.2fs describe=%.2fs total=%.2fs",
             session_id[:8], result.status, normalized_at - started,
             time.perf_counter() - normalized_at, time.perf_counter() - started)
    return result


@app.post("/live/{session_id}/pause", response_model=camera_modes.Description, tags=["camera"])
async def pause_live(session_id: str):
    return camera_modes.live_sessions.pause(session_id)


@app.post("/live/{session_id}/resume", response_model=camera_modes.Description, tags=["camera"])
async def resume_live(session_id: str):
    return camera_modes.live_sessions.resume(session_id)


@app.delete("/live/{session_id}", response_model=camera_modes.Description, tags=["camera"])
async def stop_live(session_id: str):
    return camera_modes.live_sessions.stop(session_id)


@app.get("/qa-history", response_model=list[QAItem], tags=["qa"])
async def qa_history(limit: int = 50) -> list[QAItem]:
    """Newest first. Used by the dashboard."""
    return history.recent(limit)


@app.get("/frames/{frame_id}/image", tags=["memory"], response_class=Response,
         responses={200: {"content": {"image/jpeg": {}}}})
async def frame_image(frame_id: int, thumb: bool = False) -> Response:
    """A stored frame (already face-blurred), so the app can show what an answer was based on."""
    try:
        data = await memory_view.frame_image(frame_id, thumb)
    except memory_view.FrameUnavailable as e:
        raise HTTPException(e.status, e.detail) from e
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=600"})


@app.get("/memory/summary", response_model=memory_view.MemorySummary, tags=["memory"])
async def memory_summary() -> memory_view.MemorySummary:
    """Home-screen card: moments remembered, latest frame, objects seen recently, questions today."""
    return await memory_view.summary()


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
