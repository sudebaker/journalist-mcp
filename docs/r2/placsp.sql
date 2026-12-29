-- Ejecutar con un lector de ensayos. Solo metadatos de lote y un localizador por versión.
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = '6s';
SELECT b.dataset_id, b.period, b.source_url, b.archive_sha256, b.archive_size, b.parser_version,
       b.batch_id, b.status, b.rows_seen, b.rows_warned,
       b.observed_at AT TIME ZONE 'UTC' AS observed_utc, o.member, o.ordinal, o.content_sha256,
       c.outcome, c.checked_at AT TIME ZONE 'UTC' AS check_utc, c.batch_id AS checked_batch
FROM procurement.batch b
LEFT JOIN LATERAL (
    SELECT member, ordinal, content_sha256 FROM procurement.occurrence
    WHERE batch_id = b.batch_id ORDER BY member, ordinal LIMIT 1
) o ON true
LEFT JOIN LATERAL (
    SELECT outcome, checked_at, batch_id FROM procurement.package_check
    WHERE dataset_id = b.dataset_id AND period = b.period AND source_url = b.source_url
    ORDER BY check_id DESC LIMIT 1
) c ON true
WHERE b.dataset_id IN ('placsp_minor','placsp_profiles') AND b.acquisition_mode='official'
ORDER BY b.dataset_id, b.period, b.batch_id;
COMMIT;
