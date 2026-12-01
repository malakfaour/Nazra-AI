"""Vision / ingestion API (Rana), port 8001.

Run from /vision with the venv active and Postgres up:
    uvicorn api:create_app --factory --host 0.0.0.0 --port 8001

POST /ingest/frame          image + timestamp + device id -> filter, OCR, labels, CLIP, store
POST /search                text + optional time range + k -> frames with a 0-1 hybrid score
GET  /frames/{id}/image     the stored JPEG (?thumb=1 for the thumbnail)
GET  /frames                recent frames for the dashboard timeline
POST /tts                   {text, language: en|ar} -> audio/wav (Supertonic or Piper, runs on this laptop)
GET  /health
"""
import io
import logging
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from PIL import Image, ImageOps, UnidentifiedImageError

from pydantic import BaseModel, Field
from typing import Literal

import face_blur
from frame_filter import FrameFilter
from retention import start_background
from search import rank
from tts import TTSUnavailable, make_tts

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger("uvicorn.error")


class SearchRequest(BaseModel):
    text: str = ""
    start: str | None = None
    end: str | None = None
    k: int = Field(3, ge=1, le=20)
    # Optional extra (Malak's "now" questions): "recent" returns the newest frames instead of ranking.
    order: Literal["score", "recent", "relevant_recent"] = "score"
    # Optional: the question as spoken (e.g. Arabic). "text" (English) is used for CLIP, "text_original" is also
    # matched against the OCR text. Missing or equal to "text": nothing changes.
    text_original: str | None = None


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)
    language: str = "en"


def _parse_time(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(422, f"timestamp is not ISO 8601: {value!r}")
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _frame_json(f: dict) -> dict:
    return {"id": f["id"], "timestamp": f["captured_at"].isoformat(), "ocr_text": f["ocr_text"],
            "saved_at": f["ingested_at"].isoformat() if f.get("ingested_at") else None,
            "objects": f["objects"], "image_url": f"/frames/{f['id']}/image",
            "thumb_url": f"/frames/{f['id']}/image?thumb=1"}


def create_app(analyzer=None, store=None, storage_dir: Path | None = None, tts=None) -> FastAPI:
    load_dotenv(ROOT / ".env")
    max_side = int(os.getenv("FRAME_JPEG_MAX_SIDE", "960"))
    storage = Path(storage_dir) if storage_dir else (ROOT / os.getenv("FRAME_STORAGE_DIR", "./data/frames")).resolve()
    storage.mkdir(parents=True, exist_ok=True)
    n_candidates = int(os.getenv("SEARCH_CANDIDATES", "300"))

    if analyzer is None:
        from analyzer import Analyzer
        analyzer = Analyzer()
    if store is None:
        from store import PgStore
        store = PgStore()

    if tts is None:
        tts = make_tts()

    filters: dict[str, FrameFilter] = {}
    busy = threading.Lock()  # one frame at a time; skip instead of queueing if the CPU is behind

    @asynccontextmanager
    async def lifespan(_app):
        if hasattr(analyzer, "warmup"):
            analyzer.warmup()  # load models at start so the first frame is not slow
        if hasattr(tts, "warmup"):
            log.info("NAZRA_TTS voices loaded: %s", tts.warmup() or "none (see README: voices)")
        stop = start_background(store, float(os.getenv("FRAME_RETENTION_HOURS", "4")), storage,
                                float(os.getenv("RETENTION_INTERVAL_S", "300")))
        try:
            yield
        finally:
            stop.set()

    app = FastAPI(title="Nazra vision", lifespan=lifespan)
    # The dashboard (a different port or a file) reads /frames and the images from the browser.
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/tts")
    def text_to_speech(req: TTSRequest):
        if not req.text.strip():
            raise HTTPException(422, "text is empty")
        started = time.perf_counter()
        try:
            wav = tts.synthesize(req.text, req.language)
            log.info("NAZRA_TTS language=%s chars=%d bytes=%d seconds=%.2f", req.language, len(req.text), len(wav),
                     time.perf_counter() - started)
        except TTSUnavailable as e:
            log.error("NAZRA_TTS unavailable: %s", e)
            raise HTTPException(503, str(e))
        return Response(wav, media_type="audio/wav")

    @app.post("/ingest/frame")
    def ingest_frame(image: UploadFile = File(...), timestamp: str | None = Form(None),
                     device_id: str = Form("phone")):
        started = time.perf_counter()
        captured_at = _parse_time(timestamp)
        age_s = (datetime.now(timezone.utc) - captured_at.astimezone(timezone.utc)).total_seconds()
        try:
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(image.file.read()))).convert("RGB")
        except (UnidentifiedImageError, OSError):
            raise HTTPException(400, "image is not a readable picture")
        img.thumbnail((max_side, max_side))
        # Privacy: blur faces before the frame is filtered, analysed or written to disk, so no
        # stored JPEG, thumbnail, OCR or CLIP input ever holds an unblurred face. Fail closed.
        try:
            img, faces = face_blur.blur_faces(img)
        except face_blur.FaceBlurUnavailable as e:
            log.error("NAZRA_PRIVACY frame dropped: %s", e)
            return {"stored": False, "reason": "privacy", "frame_id": None, "ocr_text": "", "objects": []}
        if faces:
            log.info("NAZRA_PRIVACY blurred_faces=%d", faces)

        if not busy.acquire(blocking=False):
            log.info("NAZRA_MEMORY_INGEST status=busy age_s=%.1f total_s=%.2f", age_s, time.perf_counter() - started)
            return {"stored": False, "reason": "busy", "frame_id": None, "ocr_text": "", "objects": []}
        try:
            frame_filter = filters.setdefault(device_id, FrameFilter())
            decision = frame_filter.check(img, remember=False)
            if not decision.keep:
                log.info("NAZRA_MEMORY_INGEST status=%s age_s=%.1f total_s=%.2f",
                         decision.reason, age_s, time.perf_counter() - started)
                return {"stored": False, "reason": decision.reason, "frame_id": None,
                        "ocr_text": "", "objects": []}

            name = f"{captured_at.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"
            path, thumb_path = storage / f"{name}.jpg", storage / f"{name}_thumb.jpg"
            try:
                img.save(path, "JPEG", quality=85)
                thumb = img.copy()
                thumb.thumbnail((240, 240))
                thumb.save(thumb_path, "JPEG", quality=80)
                saved_at = time.perf_counter()

                ocr_text = analyzer.ocr(img)
                embedding, objects = analyzer.embed_and_label(img)
                analyzed_at = time.perf_counter()
                frame_id = store.insert(device_id, captured_at, str(path), str(thumb_path),
                                        decision.sharpness, ocr_text, objects, embedding)
            except Exception:
                path.unlink(missing_ok=True)
                thumb_path.unlink(missing_ok=True)
                log.exception("NAZRA_MEMORY_INGEST status=failed age_s=%.1f total_s=%.2f",
                              age_s, time.perf_counter() - started)
                raise
            frame_filter.remember(img)
            log.info("NAZRA_MEMORY_INGEST status=stored id=%d age_s=%.1f save_s=%.2f analyze_s=%.2f db_s=%.2f total_s=%.2f",
                     frame_id, age_s, saved_at - started, analyzed_at - saved_at,
                     time.perf_counter() - analyzed_at, time.perf_counter() - started)
            return {"stored": True, "reason": "ok", "frame_id": frame_id,
                    "ocr_text": ocr_text, "objects": objects}
        finally:
            busy.release()

    @app.get("/frames/{frame_id}/image")
    def frame_image(frame_id: int, thumb: bool = False):
        f = store.get(frame_id)
        path = f and (f["thumb_path"] if thumb and f["thumb_path"] else f["image_path"])
        if not path or not Path(path).is_file():
            raise HTTPException(404, "frame not found (it may have been deleted by the retention job)")
        return FileResponse(path, media_type="image/jpeg")

    @app.post("/search")
    def search(req: SearchRequest):
        start = _parse_time(req.start) if req.start else None
        end = _parse_time(req.end) if req.end else None
        if req.order == "recent" or not req.text.strip():
            # "what is in front of me now": newest frames, no meaningful score
            rows = [{**f, "score": 1.0} for f in store.list(start, end, req.k)]
        elif req.order == "relevant_recent":
            query_emb = analyzer.embed_text(req.text)
            semantic = store.candidates(query_emb, start, end, n_candidates)
            recent = store.recent_candidates(query_emb, start, end, n_candidates)
            by_id = {f["id"]: f for f in semantic + recent}
            # Keep recall broad here: the visual verifier decides whether an object
            # is actually present, and CLIP may find an unlabelled laptop below 0.45.
            min_score = float(os.getenv("MEMORY_RELEVANCE_MIN_SCORE", "0.25"))
            rows = [f for f in rank(list(by_id.values()), req.text, req.text_original)
                    if f["score"] >= min_score]
            rows.sort(key=lambda f: (f["captured_at"], f["id"]), reverse=True)
            rows = rows[:req.k]
        else:
            cands = store.candidates(analyzer.embed_text(req.text), start, end, n_candidates)
            rows = rank(cands, req.text, req.text_original)[:req.k]
        return {"frames": [{"id": f["id"], "timestamp": f["captured_at"].isoformat(), "score": f["score"],
                            "ocr_text": f["ocr_text"], "objects": f["objects"],
                            "image_url": f"/frames/{f['id']}/image"} for f in rows]}

    @app.get("/frames")
    def list_frames(start: str | None = None, end: str | None = None,
                    limit: int = Query(50, ge=1, le=500)):
        s = _parse_time(start) if start else None
        e = _parse_time(end) if end else None
        return {"frames": [_frame_json(f) for f in store.list(s, e, limit)]}

    return app
