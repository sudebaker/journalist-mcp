CREATE SCHEMA IF NOT EXISTS borme;
REVOKE ALL ON SCHEMA borme FROM PUBLIC;
CREATE TABLE IF NOT EXISTS borme.files (
 url text NOT NULL, sha text NOT NULL CHECK (sha ~ '^[0-9a-f]{64}$'),
 bytes integer NOT NULL, retrieved timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(url,sha)
);
CREATE TABLE IF NOT EXISTS borme.days (
 province text NOT NULL, day date NOT NULL, parser text NOT NULL,
 status text NOT NULL CHECK(status IN ('no_issue','no_document','indexed','failed')),
 manifest jsonb NOT NULL, updated timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(province,day,parser)
);
CREATE TABLE IF NOT EXISTS borme.previous_days (
 province text NOT NULL, day date NOT NULL, parser text NOT NULL, status text NOT NULL,
 manifest jsonb NOT NULL, updated timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS borme.errors (
 province text NOT NULL, day date NOT NULL, parser text NOT NULL, reason text NOT NULL,
 manifest jsonb NOT NULL, occurred timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS borme.documents (
 cve text NOT NULL, sha text NOT NULL, parser text NOT NULL, province text NOT NULL,
 day date NOT NULL, xml text NOT NULL, pdf text NOT NULL, summary_sha text NOT NULL,
 notices integer NOT NULL, indexed timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(cve,sha,parser), FOREIGN KEY(xml,sha) REFERENCES borme.files(url,sha)
);
CREATE TABLE IF NOT EXISTS borme.headings (
 cve text NOT NULL, sha text NOT NULL, parser text NOT NULL, number text NOT NULL,
 title text NOT NULL, normalized text NOT NULL,
 PRIMARY KEY(cve,sha,parser,number),
 FOREIGN KEY(cve,sha,parser) REFERENCES borme.documents(cve,sha,parser)
);
CREATE INDEX IF NOT EXISTS borme_name ON borme.headings(normalized,parser);
CREATE INDEX IF NOT EXISTS borme_scope ON borme.documents(province,day,parser);
