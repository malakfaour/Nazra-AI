-- Rana: frames table. Images stay on disk; the row keeps path, time, OCR text, objects, CLIP embedding.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS frames (
    id          BIGSERIAL PRIMARY KEY,
    device_id   TEXT        NOT NULL DEFAULT 'test',
    captured_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    image_path  TEXT        NOT NULL,
    thumb_path  TEXT,
    sharpness   REAL,
    ocr_text    TEXT        NOT NULL DEFAULT '',
    objects     TEXT[]      NOT NULL DEFAULT '{}',
    embedding   vector(512) NOT NULL          -- CLIP ViT-B-32, L2-normalised
);

CREATE INDEX IF NOT EXISTS frames_time_idx ON frames (captured_at DESC);
CREATE INDEX IF NOT EXISTS frames_ocr_idx  ON frames USING gin (to_tsvector('simple', ocr_text));
CREATE INDEX IF NOT EXISTS frames_emb_idx  ON frames USING hnsw (embedding vector_cosine_ops);

-- When the server stored the frame (the retention job uses this, not the phone's clock).
ALTER TABLE frames ADD COLUMN IF NOT EXISTS ingested_at TIMESTAMPTZ NOT NULL DEFAULT now();
CREATE INDEX IF NOT EXISTS frames_ingested_idx ON frames (ingested_at);
