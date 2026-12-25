CREATE SCHEMA IF NOT EXISTS ads;
CREATE TABLE IF NOT EXISTS ads.report (
  catalog text, digest text, adapter text, source jsonb NOT NULL, stats jsonb NOT NULL,
  PRIMARY KEY(catalog,digest,adapter)
);
CREATE TABLE IF NOT EXISTS ads.card (
  catalog text, digest text, adapter text, ordinal integer, data jsonb NOT NULL,
  PRIMARY KEY(catalog,digest,adapter,ordinal),
  FOREIGN KEY(catalog,digest,adapter) REFERENCES ads.report
);
CREATE TABLE IF NOT EXISTS ads.current_report (
  catalog text PRIMARY KEY, digest text NOT NULL, adapter text NOT NULL,
  FOREIGN KEY(catalog,digest,adapter) REFERENCES ads.report
);
CREATE OR REPLACE VIEW ads.published AS
 SELECT catalog,digest,adapter,source,stats,ordinal,data
 FROM ads.current_report JOIN ads.report USING(catalog,digest,adapter)
 JOIN ads.card USING(catalog,digest,adapter);
