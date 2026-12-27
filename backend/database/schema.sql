-- =====================================================================
-- RecallQ PostgreSQL schema
--
-- Idempotent: safe to run on an empty database AND on a database created
-- by earlier RecallQ versions (which had no users table, no owner columns
-- and possibly a global UNIQUE constraint on documents.document_hash).
-- Applied automatically at start-up (AUTO_MIGRATE=true) or manually with:
--     python -m database.migrate          (run inside backend/)
-- =====================================================================

-- ---------------------------------------------------------------------
-- Users
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id              SERIAL PRIMARY KEY,
    email           VARCHAR(254) NOT NULL,
    display_name    VARCHAR(80)  NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    last_login_at   TIMESTAMPTZ
);

CREATE UNIQUE INDEX IF NOT EXISTS users_email_lower_uq
    ON users (LOWER(email));

-- ---------------------------------------------------------------------
-- Documents (one row per processed file; the original file is NOT kept)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS documents (
    id                  SERIAL PRIMARY KEY,
    stored_name         VARCHAR(80)  NOT NULL UNIQUE,
    name                VARCHAR(255) NOT NULL,
    extension           VARCHAR(10)  NOT NULL,
    size                BIGINT       NOT NULL DEFAULT 0,
    document_hash       CHAR(64),
    extracted_text      TEXT         NOT NULL DEFAULT '',
    upload_time         TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    word_count          INTEGER      NOT NULL DEFAULT 0,
    char_count          INTEGER      NOT NULL DEFAULT 0,
    pages               INTEGER,
    chunk_count         INTEGER      NOT NULL DEFAULT 0,
    ocr_extracted       BOOLEAN      NOT NULL DEFAULT FALSE,
    ocr_engine          VARCHAR(50),
    privacy_protected   BOOLEAN      NOT NULL DEFAULT TRUE,
    metadata            JSONB        NOT NULL DEFAULT '{}'::jsonb
);

-- Upgrades for databases created by earlier versions.
ALTER TABLE documents
    ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id) ON DELETE CASCADE;
ALTER TABLE documents ALTER COLUMN pages DROP NOT NULL;

-- Earlier versions may have made document_hash globally unique. Duplicate
-- detection is now per user, so drop any single-column unique constraint
-- or unique index on document_hash.
DO $$
DECLARE
    item RECORD;
    hash_attnum SMALLINT;
BEGIN
    SELECT attnum INTO hash_attnum
    FROM pg_attribute
    WHERE attrelid = 'documents'::regclass
      AND attname = 'document_hash';

    FOR item IN
        SELECT con.conname
        FROM pg_constraint con
        WHERE con.conrelid = 'documents'::regclass
          AND con.contype = 'u'
          AND con.conkey = ARRAY[hash_attnum]
    LOOP
        EXECUTE format('ALTER TABLE documents DROP CONSTRAINT %I', item.conname);
    END LOOP;

    FOR item IN
        SELECT idx.relname AS index_name
        FROM pg_index ind
        JOIN pg_class idx ON idx.oid = ind.indexrelid
        WHERE ind.indrelid = 'documents'::regclass
          AND ind.indisunique
          AND NOT ind.indisprimary
          AND ind.indnatts = 1
          AND ind.indkey[0] = hash_attnum
          AND NOT EXISTS (
              SELECT 1 FROM pg_constraint c WHERE c.conindid = ind.indexrelid
          )
    LOOP
        EXECUTE format('DROP INDEX %I', item.index_name);
    END LOOP;
END $$;

-- Remove exact duplicates (same owner, same content) left by older versions
-- so the per-user unique index below can be created.
DELETE FROM documents newer
USING documents older
WHERE newer.document_hash = older.document_hash
  AND newer.user_id IS NOT DISTINCT FROM older.user_id
  AND newer.id > older.id;

CREATE UNIQUE INDEX IF NOT EXISTS documents_user_hash_uq
    ON documents (user_id, document_hash)
    WHERE document_hash IS NOT NULL;

CREATE INDEX IF NOT EXISTS documents_user_time_idx
    ON documents (user_id, upload_time DESC);

CREATE INDEX IF NOT EXISTS documents_user_name_idx
    ON documents (user_id, LOWER(name));

-- ---------------------------------------------------------------------
-- Searchable chunks
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS document_chunks (
    id              SERIAL PRIMARY KEY,
    document_id     INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index     INTEGER NOT NULL,
    chunk_text      TEXT    NOT NULL
);

ALTER TABLE document_chunks
    ADD COLUMN IF NOT EXISTS word_count INTEGER NOT NULL DEFAULT 0;

CREATE INDEX IF NOT EXISTS document_chunks_document_idx
    ON document_chunks (document_id, chunk_index);

-- ---------------------------------------------------------------------
-- Search history
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS search_history (
    id              SERIAL PRIMARY KEY,
    query           TEXT        NOT NULL,
    searched_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE search_history
    ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id) ON DELETE CASCADE;
ALTER TABLE search_history
    ADD COLUMN IF NOT EXISTS result_count INTEGER;

CREATE INDEX IF NOT EXISTS search_history_user_time_idx
    ON search_history (user_id, searched_at DESC);

-- ---------------------------------------------------------------------
-- Processing log (every upload attempt: processed / duplicate / failed)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS processing_events (
    id              SERIAL PRIMARY KEY,
    user_id         INTEGER      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    file_name       VARCHAR(255) NOT NULL,
    extension       VARCHAR(10),
    size            BIGINT,
    status          VARCHAR(20)  NOT NULL
                    CHECK (status IN ('processed', 'duplicate', 'failed')),
    message         TEXT,
    stored_name     VARCHAR(80),
    duration_ms     INTEGER,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS processing_events_user_time_idx
    ON processing_events (user_id, created_at DESC);

-- ---------------------------------------------------------------------
-- Visual Memory: CLIP image embeddings
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS document_embeddings (
    document_id     INTEGER PRIMARY KEY
                    REFERENCES documents(id) ON DELETE CASCADE,
    embedding       REAL[] NOT NULL,
    model_name      VARCHAR(100) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT document_embedding_dimension_chk
        CHECK (
            array_ndims(embedding) = 1
            AND cardinality(embedding) = 512
        )
);

-- Upgrade older databases where the embedding foreign key is missing.
-- Remove orphaned embeddings before adding the foreign key.
DELETE FROM document_embeddings e
WHERE NOT EXISTS (
    SELECT 1
    FROM documents d
    WHERE d.id = e.document_id
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'document_embeddings'::regclass
          AND confrelid = 'documents'::regclass
          AND contype = 'f'
    ) THEN
        ALTER TABLE document_embeddings
            ADD CONSTRAINT document_embeddings_document_id_fkey
            FOREIGN KEY (document_id)
            REFERENCES documents(id)
            ON DELETE CASCADE;
    END IF;
END $$;
