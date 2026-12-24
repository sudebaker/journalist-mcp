# Phase 2 — procurement and public funding research

The existing procurement pipeline already supports three contract datasets.
Keep the original `MCP_TOOLSET=procurement` (ten offline/read-only tools)
unchanged. A distinct optional `MCP_TOOLSET=procurement-research` exposes those
ten plus `borme_search`, `bdns_search` and [`procurement_company_dossier`](expediente-mcp.md). It does not expose
`journalist_investigate`, broad crawlers, general forensic tools or database
writers. The two added searches make bounded live requests to official sources;
they are not an offline database. Existing OSINT toolsets are unchanged.

## Stage 1 — ordinary contracts, bounded acquisition

The official registry distinguishes these publication channels:

| Dataset | Source |
|---|---|
| placsp_minor | [Minor contracts](https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/ContratosMenores.aspx) — already imported in the pilot |
| placsp_profiles | [Hosted contract profiles, excluding minors](https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/LicitacionesContratante.aspx) |
| placsp_aggregated | [Aggregated publication, excluding minors](https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/LicitacionesAgregacion.aspx) |

Use the same installed procurement schema and archive storage. Do not
reimport the minor dataset. Start with **January 2025** in each of the two new
datasets, at national import scope, sequentially. The publication month is
not the award date. Use the existing operator writer credential only for the
import; the MCP keeps its distinct read-only credential. From the repository:

```bash
export PYTHONPATH=tools
python -m procurement plan placsp_profiles 2025-01
python -m procurement plan placsp_aggregated 2025-01
# Existing authorized writer credential and archive directory; do not print DSNs.
python -m procurement ingest placsp_profiles 2025-01 --download --archive-dir "$ARCHIVE_DIR" --deadline 900
python -m procurement ingest placsp_aggregated 2025-01 --download --archive-dir "$ARCHIVE_DIR" --deadline 900
```

Record download and ingest status, rows/warnings, size, SHA-256 and source URL.
If an official package is not available, mark unavailable; do not manufacture
coverage or silently substitute a different package. Keep datasets separate.
After import, run coverage/search and concentration/anomalies for ES412 with
the exact imported period and 2025 award-date range. Validate a small number
of source versions by evidence. Do not sum metrics from different datasets:
publication channels can overlap, and identity across records is not yet a
deduplicated contract population. Split detection is intentionally limited
to the existing minor-contract dataset.

## Stage 2 — compare a small sample of providers

Run a parallel, authenticated experimental MCP on an unused internal port
with `MCP_TOOLSET=procurement-research`, the existing read-only database role
and the same network restrictions. Do not switch production or edit Aristeo.
Use direct MCP calls:

1. Discover the thirteen tools in the updated server. No investigator built-in or broad fetcher.
2. Select up to three legal-entity suppliers with an exact published tax
   identifier and legal name from procurement evidence. Keep the candidate
   selection deterministic and recorded.
3. Query BDNS concessions through `bdns_search` with that exact NIF/CIF and
   explicit dates (use the [official SNPSAP API documentation](https://www.infosubvenciones.es/bdnstrans/doc/swagger)).
   Preserve concession code, record ID, date, reported amount, authority,
   source URL and retrieval time. A fiscal-ID query records the filter used,
   not an independently proven identity if the response masks the identifier.
   Distinguish no results from errors and capped samples from totals. The BDNS name mode uses a free-text description query: do not infer beneficiary identity from it.
4. Query `borme_search` by the exact published company name, never by tax
   identifier, in a short explicit date range (start with one week; expand
   only if relevant). The [BOE BORME API](https://www.boe.es/datosabiertos/documentos/APIsumarioBORME.pdf)
   returns daily publication summaries. Preserve publication document ID,
   official URL, date and registered acts. A name match is a candidate, not
   a confirmed fiscal identity.
5. Produce one table per supplier with the three source scopes independently:
   contracts, subsidies and candidate corporate acts. Do not add awarded net
   contract amounts and grant amounts into a single metric. Do not infer
   ownership, wrongdoing, or confirmed connections from a shared name alone.

This is a new bounded pilot, not another replay of all twelve minor packages.
Document errors, scope, limit/truncation, reference IDs and evidence links.
Do not publish personal identifiers in CI logs or exported aggregate results.
Only expand the monthly acquisition or build deterministic cross-source
aggregation after reviewing real evidence from the two new datasets.
