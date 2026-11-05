"""Tiny pub/sub hub behind WS /events. The dashboard and the app listen; /ask publishes."""
from datetime import datetime, timezone

from fastapi import WebSocket


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class EventHub:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def publish(self, type_: str, stage: str, **detail) -> None:
        msg = {"type": type_, "stage": stage, "ts": now_iso(), "detail": detail}
        for ws in list(self._clients):
            try:
                await ws.send_json(msg)
            except Exception:
                self.disconnect(ws)


hub = EventHub()
