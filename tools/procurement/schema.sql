-- Explicit operator migration. Separate schema; no automatic server startup change.
CREATE SCHEMA IF NOT EXISTS procurement;
CREATE TABLE IF NOT EXISTS procurement.dataset (
    dataset_id text PRIMARY KEY, source_kind text NOT NULL, documentation text NOT NULL,
    first_year integer NOT NULL
);
CREATE TABLE IF NOT EXISTS procurement.batch (
    batch_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dataset_id text NOT NULL REFERENCES procurement.dataset(dataset_id),
    period text NOT NULL, source_url text NOT NULL,
    archive_sha256 text NOT NULL, archive_size bigint NOT NULL CHECK(archive_size > 0),
    archive_locator text NOT NULL, parser_version text NOT NULL,
    acquisition_mode text NOT NULL CHECK(acquisition_mode IN ('official','local_unverified')),
    observed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    status text NOT NULL CHECK(status IN ('processing','processed','failed')),
    rows_seen bigint NOT NULL DEFAULT 0, rows_warned bigint NOT NULL DEFAULT 0,
    error_kind text,
    UNIQUE(dataset_id, period, archive_sha256, parser_version, acquisition_mode)
);
CREATE TABLE IF NOT EXISTS procurement.record_version (
    dataset_id text NOT NULL REFERENCES procurement.dataset(dataset_id),
    source_id text NOT NULL, content_sha256 text NOT NULL, parser_version text NOT NULL,
    source_updated_at timestamptz, folder_id text, status_code text,
    payload jsonb NOT NULL,
    PRIMARY KEY (dataset_id, source_id, content_sha256, parser_version)
);
CREATE TABLE IF NOT EXISTS procurement.occurrence (
    batch_id bigint NOT NULL REFERENCES procurement.batch(batch_id),
    member text NOT NULL, ordinal integer NOT NULL CHECK(ordinal > 0),
    dataset_id text NOT NULL, source_id text NOT NULL, content_sha256 text NOT NULL,
    parser_version text NOT NULL,
    PRIMARY KEY(batch_id, member, ordinal),
    FOREIGN KEY(dataset_id, source_id, content_sha256, parser_version)
      REFERENCES procurement.record_version(dataset_id, source_id, content_sha256, parser_version)
);
CREATE INDEX IF NOT EXISTS procurement_record_updated_idx ON procurement.record_version(dataset_id, source_updated_at);
CREATE INDEX IF NOT EXISTS procurement_record_folder_idx ON procurement.record_version(dataset_id, folder_id);
CREATE INDEX IF NOT EXISTS procurement_occurrence_version_idx ON procurement.occurrence(dataset_id, source_id, content_sha256, parser_version);
-- No canonical party merge or current-version inference in Phase A.
-- No SELECT grants to the server role are installed automatically.
CREATE INDEX IF NOT EXISTS procurement_record_payload_idx ON procurement.record_version USING gin(payload jsonb_path_ops);

-- Append only. An unsuccessful refresh never replaces an earlier validation.
CREATE TABLE IF NOT EXISTS procurement.package_check (
    check_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dataset_id text NOT NULL, period text NOT NULL, source_url text NOT NULL,
    checked_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    batch_id bigint REFERENCES procurement.batch(batch_id),
    outcome text NOT NULL CHECK(outcome IN ('downloaded','revalidated','failed')),
    strong_etag text,
    CHECK ((outcome = 'failed') = (batch_id IS NULL))
);
CREATE INDEX IF NOT EXISTS package_check_latest_idx
    ON procurement.package_check(dataset_id, period, check_id DESC);

-- Reviewed annual PLACSP corrections form a chain. Existing batches are immutable.
-- Only hashes of private supporting documents are exposed to batch readers.
ALTER TABLE procurement.batch
    ADD COLUMN IF NOT EXISTS supersedes_batch_id bigint REFERENCES procurement.batch(batch_id),
    ADD COLUMN IF NOT EXISTS review_sha256 text,
    ADD COLUMN IF NOT EXISTS receipt_sha256 text,
    ADD COLUMN IF NOT EXISTS evidence_sha256 text,
    ADD COLUMN IF NOT EXISTS accepted_at timestamptz;
CREATE UNIQUE INDEX IF NOT EXISTS procurement_annual_successor_idx
    ON procurement.batch(supersedes_batch_id) WHERE supersedes_batch_id IS NOT NULL;
