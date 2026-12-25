CREATE SCHEMA IF NOT EXISTS bdns;
CREATE TABLE IF NOT EXISTS bdns.snapshot (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  day date NOT NULL, captured timestamptz NOT NULL DEFAULT clock_timestamp(),
  state text NOT NULL CHECK(state IN ('failed','partial','pages_read')),
  manifest jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS bdns_snapshot_day ON bdns.snapshot(day,id DESC);
-- No beneficiary or original code required to block reintroduction.
CREATE TABLE IF NOT EXISTS bdns.suppression (code_hash text PRIMARY KEY);
CREATE TABLE IF NOT EXISTS bdns.revision (
  code text NOT NULL, digest text NOT NULL, item jsonb NOT NULL,
  PRIMARY KEY(code,digest)
);
CREATE TABLE IF NOT EXISTS bdns.observation (
  snapshot bigint REFERENCES bdns.snapshot ON DELETE CASCADE,
  code text NOT NULL, digest text NOT NULL, nif text NOT NULL, page integer NOT NULL,
  PRIMARY KEY(snapshot,code),
  FOREIGN KEY(code,digest) REFERENCES bdns.revision
);
CREATE INDEX IF NOT EXISTS bdns_observation_nif ON bdns.observation(nif,snapshot);
CREATE INDEX IF NOT EXISTS bdns_observation_code ON bdns.observation(code);
CREATE OR REPLACE VIEW bdns.latest AS
 SELECT DISTINCT ON(day) id,day,captured,state,manifest
 FROM bdns.snapshot WHERE day >= make_date(extract(year from now() AT TIME ZONE 'Europe/Madrid')::int-4,1,1)
 ORDER BY day,id DESC;
CREATE OR REPLACE VIEW bdns.public_grants AS
 SELECT s.day,s.id,s.captured,o.nif,o.code,o.digest,o.page,r.item
 FROM bdns.latest s JOIN bdns.observation o ON s.id=o.snapshot
 JOIN bdns.revision r USING(code,digest)
 WHERE s.state <> 'failed' AND s.captured >= now()-interval '7 days';
