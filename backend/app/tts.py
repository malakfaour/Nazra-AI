"""Text to speech: forwards to Rana's POST /tts on the vision service (Piper, port 8001) and returns the WAV.

Only answers that already passed the safety filter are sent here, by the app, after it has the answer text.
"""
import httpx

from .config import settings


class TTSUnavailable(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


async def synthesize(text: str, language: str, transport: httpx.AsyncBaseTransport | None = None) -> bytes:
    try:
        async with httpx.AsyncClient(base_url=settings.search_url, timeout=30, transport=transport) as client:
            r = await client.post("/tts", json={"text": text, "language": language})
    except httpx.HTTPError as e:
        raise TTSUnavailable(503, "speech service is not reachable") from e
    if r.status_code == 200:
        return r.content
    # 503 = voice file missing on the vision side; 422 = bad text. Anything else is a bad gateway.
    raise TTSUnavailable(r.status_code if r.status_code in (422, 503) else 502, "speech service could not speak this")
