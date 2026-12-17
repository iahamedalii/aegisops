-- AegisOps PostgreSQL Initialization Script
-- Runs automatically once when the Postgres data volume is first created.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
