-- Runs once when the database volume is first created.
-- Rana owns the real schema (Alembic migrations); this only enables pgvector.
CREATE EXTENSION IF NOT EXISTS vector;
