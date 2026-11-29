"""Postgres access for frames (Rana). Connects per call; the load is a few frames per minute."""
import os
from datetime import datetime
from pathlib import Path

import numpy as np
import psycopg
from pgvector.psycopg import register_vector

_COLS = "id, captured_at, image_path, thumb_path, ocr_text, objects, ingested_at"


def _row(r) -> dict:
    return {"id": r[0], "captured_at": r[1], "image_path": r[2], "thumb_path": r[3],
            "ocr_text": r[4], "objects": list(r[5]), "ingested_at": r[6]}


class PgStore:
    def __init__(self):
        self._dsn = dict(
            host=os.getenv("POSTGRES_HOST", "localhost"),
            port=os.getenv("POSTGRES_PORT", "5432"),
            dbname=os.getenv("POSTGRES_DB", "worlddescriber"),
            user=os.getenv("POSTGRES_USER", "wd"),
            password=os.getenv("POSTGRES_PASSWORD", "change_me"),
        )
        with self._connect(vector=False) as conn:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())

    def _connect(self, vector: bool = True):
        conn = psycopg.connect(autocommit=True, **self._dsn)
        if vector:
            register_vector(conn)
        return conn

    def insert(self, device_id: str, captured_at: datetime, image_path: str, thumb_path: str,
               sharpness: float, ocr_text: str, objects: list[str], embedding: np.ndarray) -> int:
        with self._connect() as conn:
            return conn.execute(
                "INSERT INTO frames (device_id, captured_at, image_path, thumb_path, sharpness, "
                "ocr_text, objects, embedding) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                (device_id, captured_at, image_path, thumb_path, sharpness, ocr_text, objects, embedding),
            ).fetchone()[0]

    def get(self, frame_id: int) -> dict | None:
        with self._connect(vector=False) as conn:
            r = conn.execute(f"SELECT {_COLS} FROM frames WHERE id = %s", (frame_id,)).fetchone()
        return _row(r) if r else None

    def candidates(self, query_emb: np.ndarray, start: datetime | None, end: datetime | None,
                   limit: int) -> list[dict]:
        """Frames in the time range, closest to the query embedding first, each with its cosine 'sim'."""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_COLS}, 1 - (embedding <=> %s) FROM frames "
                "WHERE (%s::timestamptz IS NULL OR captured_at >= %s) "
                "AND (%s::timestamptz IS NULL OR captured_at <= %s) "
                "ORDER BY embedding <=> %s LIMIT %s",
                (query_emb, start, start, end, end, query_emb, limit),
            ).fetchall()
        return [{**_row(r), "sim": float(r[7])} for r in rows]

    def recent_candidates(self, query_emb: np.ndarray, start: datetime | None, end: datetime | None,
                          limit: int) -> list[dict]:
        """Score recent rows as well as semantic nearest neighbours, before ranking."""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_COLS}, 1 - (embedding <=> %s) FROM frames "
                "WHERE (%s::timestamptz IS NULL OR captured_at >= %s) "
                "AND (%s::timestamptz IS NULL OR captured_at <= %s) "
                "ORDER BY captured_at DESC LIMIT %s",
                (query_emb, start, start, end, end, limit),
            ).fetchall()
        return [{**_row(r), "sim": float(r[7])} for r in rows]

    def delete_older_than(self, cutoff: datetime) -> list[tuple[str, str | None]]:
        """Delete frames stored before `cutoff`; return their (image_path, thumb_path) so files can go too."""
        with self._connect(vector=False) as conn:
            rows = conn.execute(
                "DELETE FROM frames WHERE ingested_at < %s RETURNING image_path, thumb_path", (cutoff,)
            ).fetchall()
        return [(r[0], r[1]) for r in rows]

    def list(self, start: datetime | None, end: datetime | None, limit: int) -> list[dict]:
        with self._connect(vector=False) as conn:
            rows = conn.execute(
                f"SELECT {_COLS} FROM frames WHERE (%s::timestamptz IS NULL OR captured_at >= %s) "
                "AND (%s::timestamptz IS NULL OR captured_at <= %s) ORDER BY captured_at DESC LIMIT %s",
                (start, start, end, end, limit),
            ).fetchall()
        return [_row(r) for r in rows]
