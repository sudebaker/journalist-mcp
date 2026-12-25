# Public procurement – acquisition foundation (phase A)

Optional operator-side package import. No changes to the MCP protocol, no automatic
network calls at startup, and no new MCP tools exposed to Aristeo. Existing PSCP
feed selection now uses the official catalogue, including the dedicated minor-contract feed.

## Sources

| Dataset | Official channel | Format |
| --- | --- | --- |
| placsp_profiles | PLACSP 643 | CODICE/Atom ZIP |
| placsp_aggregated | PLACSP 1044 | CODICE/Atom ZIP |
| placsp_minor | PLACSP 1143 | CODICE/Atom ZIP |
| placsp_buyers | PLACSP buyer catalogue | XLSX snapshot |

Run the following from the repository root with Python 3.12 and
`deployments/requirements.txt` installed:

```sh
export PYTHONPATH=tools
python -m procurement plan placsp_profiles 2025
python -m procurement plan placsp_minor 2025-01
python -m procurement inspect placsp_profiles 2025-01 --file ./package.zip
python -m procurement inspect placsp_buyers snapshot --download
```

Planning does not access the network. A supplied file is always marked
`local_unverified`; a download uses only the fixed official URL, rejects redirects
and has explicit byte/time limits. ZIP members must be safe and bounded;
no files are extracted. XLSX rows are retained unmapped, not treated as verified
buyer identities. Download deadlines are checked between reads, with socket
timeouts. A failed download is not proof of no contracts.

## Optional storage

Provision a separate PostgreSQL database or dedicated writer role, with permissions
to install the procurement schema initially; do not reuse administrator credentials.
Configure `PROCUREMENT_DATABASE_URL` outside the repository. Explicitly initialize:

```sh
python -m procurement init-db
python -m procurement ingest placsp_profiles 2025-01 --download --archive-dir /srv/procurement/archive
```

Use a dedicated trusted archive directory; the original package is stored by SHA-256,
with existing objects checked before reuse. Alternatively specify `--bucket` for
a pre-provisioned dedicated RustFS bucket and configure
`PROCUREMENT_RUSTFS_ENDPOINT`, `PROCUREMENT_RUSTFS_ACCESS_KEY_ID`,
`PROCUREMENT_RUSTFS_SECRET_ACCESS_KEY`. HTTPS defaults for host:port;
HTTP is only for an explicitly trusted development network. The RustFS path verifies
size and SHA metadata, not a full readback; use restricted write permissions and
server-side retention/versioning where appropriate.

Each package is imported transactionally. Exact repeated imports are idempotent.
Different versions and repeated occurrences are preserved, with package digest,
member and ordinal as evidence references. Amounts are decimal strings with original
currency and tax semantics. Missing amounts and tender counts stay unknown; buyers,
winning parties and awards are separate observations. Cross-source matching, current
version selection and identity resolution are intentionally not inferred.

## Validation and remaining work

```sh
python -m unittest discover -s tests/procurement -v
```

PostgreSQL integration runs against a disposable service in CI; locally it is skipped
unless `PROCUREMENT_TEST_DATABASE_URL` explicitly names a test database.

A processed package does not prove complete publication coverage. No nationwide
backfill, recurring sync, cross-source deduplication, real workbook mapping, or
Burgos 2025 coverage has been validated yet. Next: pilot with official monthly
archives, characterize missing/changed records, validate against published originals,
then design read-only coverage/search/contract/party/evidence tools. Existing live
search parsers are not replaced in this phase.

## Burgos 2025 read-only pilot

Run `PYTHONPATH=tools python -m procurement.pilot placsp_profiles` (or
`placsp_aggregated`, `placsp_minor`, `placsp_buyers`). For a supplied official
archive add `--file path`; local provenance remains unverified. The pilot workflow
runs all four sources independently and saves aggregate JSON, not original records.
PR runs inspect January 2025 for a bounded field sample; use `--period 2025`
(default) for an annual archive, or `--period 2025-01` for a monthly archive.
The initial annual run (51377806337) downloaded the buyers snapshot (23,577
nonempty rows) but timed out on all three contract ZIPs; no coverage inferred.
It uses annual archives of updates, not a census of contracts awarded in 2025.
For geography it reports separate, overlapping signals: execution NUTS ES412,
exact province name, buyer address NUTS/name, and candidate buyer postal code
09xxx. No title or supplier address inference. Distinct IDs and versions are
per dataset; they are not cross-source contract counts. The current workbook
snapshot is not historical evidence. The report compares raw execution NUTS
against the normalizer, and measures identifier, award-date, amount and source
link presence on distinct candidate versions; these are not corruption indicators.

## Pilot hardening (parser v3)

- Bounded acquisition retries transient socket/HTTP failures up to three attempts
  with backoff, numeric Retry-After, Content-Length and size checks, no redirect,
  and a shared deadline. Partial files are discarded, not concatenated. For
  long downloads use monthly packages and `--deadline`; unavailable is not empty.
- Atom withdrawals (RFC 6721) are preserved as record_kind=withdrawal with raw
  reference/time, never as new contracts or physical deletions. The v3 ordinal
  is the position among entries and withdrawal events. Unknown feed tags are
  quantified by the pilot. Latest-state reconciliation remains a later phase.
- Buyer workbook is mapped by recognized header aliases, not column position.
  Raw rows remain available; unknown layout is explicitly unverified. ID_OC_PLAT
  matching is restricted to hosted and minor sources; aggregated identities
  cannot use that identifier globally. DIR3 unique concordance is allowed;
  NIF-only/name-only matching is deliberately not automatic. A current snapshot
  supplies candidate geography, not historical proof.
- Location signals distinguish execution, contracting authority, current
  catalogue and postal candidates. The pilot reports NUTS codes and XML tag
  counts without outputting personal contact details.
- Initial January 2025 pilot: aggregated file parsed 18,638 entries; 35,494
  unclassified XML children and no Burgos matches with the original filter.
  Profiles/minors timed out, so no complete 2025 coverage is inferred.

## Stage B: query tools (optional, read-only)

Activate the separate toolset with `MCP_TOOLSET=osint-es,procurement` and configure
`PROCUREMENT_READ_DATABASE_URL` using a dedicated read-only PostgreSQL role.
Do not pass the writer DSN to the MCP server. Grant only USAGE on schema
procurement and SELECT on its tables to that reader (provision manually).
Tools require imported packages; they never download or change databases.
`procurement_coverage` reports batch observations including local/unverified
and failed batches, never completeness; absence of a batch may also mean a
download failed before checksum creation. `procurement_search` filters by
dataset and archive period plus literal title, folder ID and/or execution NUTS.
`procurement_contract` shows version history and withdrawals by exact Atom ID.
`procurement_party` matches published scheme and identifier (buyer/winner),
without identity inference. `procurement_evidence` returns the archive digest,
source URL, member and event ordinal for an exact version. All query results
default to official processed packages and current parser version, return
bounded pages, and explicitly mark unknown coverage; local imports are opt-in.
Archive period means publication/update package, not award date.

The January minor pilot (run 51381564722) parsed 48,163 entries and 152 withdrawals.
215 Burgos candidates (214 exact execution NUTS ES412), all with buyer/winner
identifiers, award amounts and source links; 71 had an award date in 2025.
This is not a census of contracts awarded in Burgos during 2025. Hosted profiles
timed out even at 420 seconds. The next PR pilot attempts February 2025 for
hosted profiles with a 900-second budget and explicit transfer progress on
failure; the other sources retain January. Historical coverage remains unknown.

## Stage C: conservative analytical tools

The opt-in procurement toolset also includes five deterministic, read-only
analytic tools with a required single dataset, 1–12 exact archive periods and
an explicit award-date interval. Annual/month overlap in the same year is rejected.
All results report imported/missing periods and unknown publication completeness.
For selected source IDs, choose the latest observed version in the selected
published packages *before* applying filters; exclude undated/tied conflicting
versions and latest withdrawals. Never infer current state beyond those packages.
Do not aggregate across sources or map suppliers by names; only exact published
NIF/CIF/VAT identifiers. Single-winner, unambiguous single-award/lot observations
with exact nonnegative EUR tax-exclusive awards and valid award dates only.
Exclusions are counted, but count units may be sources or result observations
as indicated by their keys. Lot metadata comes from that lot, not whole-project
budget or geography. No currency conversion. Broad scopes over 10,000 latest
rows fail without partial metrics.

#### Revisión de etiquetas fiscales en PLACSP

El perfil y el expediente conservan el par publicado en
`WinningParty/PartyIdentification/ID` (atributo `schemeName` y valor).
La [Orden EHA/451/2008, arts. 2 y 3](https://www.boe.es/buscar/act.php?id=BOE-A-2008-3580)
define el NIF y las formas jurídicas. No se ha acreditado una equivalencia
universal de las etiquetas CIF y NIF en los paquetes de contratación.
La dirección de ejecución tampoco acredita el país fiscal del adjudicatario.

Para sociedades A y B con siete dígitos de serie distintos en conjunto de
0000000 y control numérico válido, `procurement_supplier_profile` consulta
también el mismo literal bajo la otra etiqueta en el mismo canal y ámbito.
Es una pista documental. El control no demuestra asignación ni titularidad.
Otros formatos, VAT, prefijos internacionales y nombres no activan la revisión.
La búsqueda exacta de partes, sus cursores y los rankings siguen independientes.

* `metric`, `analysis_status`, recuentos principales y población de la referencia
  siguen el filtro estricto. Un adjudicatario con valores NIF y CIF contradictorios
  se excluye del perfil. La misma observación con ambas etiquetas y valor idéntico
  solo figura en el resultado estricto.
* `scheme_review` identifica la etiqueta buscada y el valor. `candidates` cuenta
  observaciones elegibles con ese único par y muestra hasta cinco referencias
  dentro del límite pedido. Consultar `procurement_evidence` con canal, períodos,
  source_id y version_sha256 y comprobar result_index. `strict_replay` consulta
  la otra etiqueta de manera estricta y puede incluir observaciones compartidas.
  No sumar consultas ni canales. La huella del resultado incluye la revisión.
* `conflict` y `excluded` requieren revisión. `unavailable` indica fallo, límite
  o cambio de manifiesto en la lectura auxiliar (800 ms por sentencia).
  `none_eligible` solo describe la selección disponible. Sin paquetes no se
  ejecuta la revisión. Comprobar siempre los períodos ausentes.
* En el expediente, `needs_review` y `found_with_review` remiten a la fuente
  parcial. Los candidatos no generan relaciones ni eventos de identidad exacta.
  Un resultado vacío con paquetes pendientes es `inconclusive`.

#### Herramientas analíticas

* procurement_supplier_profile: exact identifier history, attributable net totals,
  and bounded version/lot/result references.
* procurement_concentration: shares and HHI (0–10,000) only across eligible
  observed award amounts, not the underlying market or a measure of corruption.
* procurement_split_detection: hosted minor channel only, exact buyer platform
  identifier, same supplier, single exact CPV and contract type. At least two
  distinct sources with a single unambiguous non-lot award each below a user-set
  decimal threshold in a rolling time window; aggregate reaches threshold.
  Windows may overlap. No automatic statutory limit or legal conclusion.
* procurement_price_comparison: same exact execution NUTS, single exact CPV and
  type, at least five distinct source IDs. Quartiles compare total awarded
  amounts, not unit prices or overruns; scope, quantities and quality may differ.
* procurement_anomalies: explicitly reported one tender (not zero/unknown) and
  award above a uniquely comparable reported net budget for the same project/lot.
  Reports availability denominators and evidence references, not risk scores.

The original February hosted profile request failed after three URL errors before
receiving bytes (run 51386587997). January minor import and query integration
passed (48,315 events, 214 exact ES412 versions); hosted profiles remain unverified.

## Annual monthly backfill (operator)

Run the monthly packages in one dedicated PostgreSQL database per installation.
Each import remains transactional, preserves full national source events (including
withdrawals and older versions), archives the original ZIP by SHA-256, and reports
success/failure separately. Filtering Burgos before storage would lose withdrawals
and changes of geography across months. There is no cross-source merge.

```sh
export PYTHONPATH=tools
# Set PROCUREMENT_DATABASE_URL to your dedicated writer database first.
python -m procurement init-db
python -m procurement.backfill placsp_minor 2025 --archive-dir /srv/procurement/archive
python -m procurement.backfill placsp_aggregated 2025 --archive-dir /srv/procurement/archive
python -m procurement.backfill placsp_profiles 2025 --archive-dir /srv/procurement/archive
# Retry selected months without changing the annual report scope:
python -m procurement.backfill placsp_profiles 2025 --month 2 --month 3 --archive-dir /srv/procurement/archive
```

Each line is a machine-readable progress event; the final annual report reconciles
the latest observed versions across all processed monthly packages before applying
the 2025 award-date and exact ES412 filter. Missing periods and failed attempts
are explicit. Repeated identical packages are idempotent; changed packages retain
their versions. Do not mix annual and monthly packages in a single analysis.
The archive directory and database must have sufficient disk space for national
records and original ZIPs; keep them private and backed up. Coverage is unknown
even when all 12 months were successfully processed. Late publications outside
2025 are not captured by this report. The buyer catalogue remains a current
snapshot, not a historical census.

The dedicated backfill workflow runs on disposable PostgreSQL services with no
production credentials, keeps only aggregate NDJSON artifacts, and does not
persist the database after job termination. A failed month does not stop the
remaining imports. The operator CLI is used to persist real data on the intended
server. A query timeout or scope cap yields a failed report, not a partial
statistic. No individual suppliers, suspicion signals or raw archives are uploaded.

### Structured analytical references (v1)

All five analytical tools preserve their existing response fields and add
`applied_filters` (effective public argument names, explicit null for absent
optional filters and defaults), `currency: EUR`, `tax_basis: excluded`, and
`analysis_reference`. Never infer the geography from the dataset name; use
`applied_filters.execution_nuts`. A null NUTS is not proof of national coverage.

The reference contains:

- `reference_id`: SHA-256 of the entire reference object, excluding this ID;
  cite this identifier for aggregate claims, together with the actual filters.
- `replay`: exact tool and normalized arguments (omits absent optional filters).
- `official_archives`: **all** successfully processed official archives for the
  requested periods and current parser, including URL, period, SHA-256 and size.
  The manifest and selected rows are read in one repeatable-read, read-only snapshot.
- `candidate_versions_sha256`: hash of all selected latest candidate
  [source_id, version_sha256] pairs, including excluded candidates.
- `eligible_observations_sha256`: hash of the complete eligible award reference
  list, after exclusions, not only the displayed sample. Lists are sorted by
  source_id, version_sha256, result_index; each object is the existing evidence
  tuple with lot_id, award_date and net_eur. For split screening, these are the
  pre-screen eligible observations, not the set of flagged windows.
- `result_sha256`: hash of the response excluding analysis_reference.
- `covers`: JSON Pointer paths covered by this aggregate reference (including
  descendants); sample document references remain in their existing metric fields.
- `document_lookup`: call procurement_evidence with the stated dataset and
  the sample's exact source_id and version_sha256 to obtain archive/member/ordinal.
  An Atom source ID is not necessarily a navigable contract URL.

Canonical hashes use Python JSON encoding with UTF-8, no ASCII escaping, sorted
keys, compact separators and no non-finite numbers. The schema and calculation
method have explicit version identifiers. These are integrity/replay identifiers,
not digital signatures or permanent server-side handles. Save the structured
response and its manifest, not just the ID. Replaying against a changed archive
set can change the reference; compare the manifest and hashes or restore the
same archived inputs. No database migration or write permission is needed.

An empty sample or insufficient sample still has a reference; it does not prove
absence of contracts or anomalies. A reference verifies provenance, not factual
accuracy or legal misconduct. Clients must still preserve and validate citations
during report generation; Journalist-MCP cannot force an external LLM to cite.

`threshold_eur` accepts a positive JSON number or decimal string; strings
remain supported and preferred when exact decimal precision beyond JSON/Go
floating-point representation matters. Equivalent decimal thresholds are
normalized. Dataset values are explicitly described and invalid values rejected.

### One-call annual coverage and compatible period inputs

All ten procurement tools accept `periods` (1–12 exact published package
identifiers) or the legacy `period` (one identifier). Supply one, not both.
Coverage/search/party and all analytics require one of these arguments; contract
and evidence may omit both to search all observed periods. The Python boundary
validates this conditional requirement, since the current Go manifest bridge
only exposes top-level required fields. Multi-period queries use parameterized
SQL and existing version/occurrence protections. For normal searches and
analytics, YYYY still means the exact annual archive, not all its months.

Coverage is the sole deliberate exception: a single year request inspects the
annual archive and the elapsed monthly packages. E.g.
`{"dataset":"placsp_minor","periods":["2025"]}` inspects 13 package identifiers.
Its `coverage_summary` is calculated from ALL matching batch metadata in the
same repeatable-read, read-only snapshot as the paginated detail rows. The
summary includes current-parser official processed/failed/processing counts,
local processed counts, other parser counts, and missing expected packages;
local/old parser/failed batches never satisfy official availability.

Use `recommended_analysis_periods` unchanged in analytical tools. Coverage
prefers the full monthly list when all months are available; otherwise uses the
exact annual archive if officially processed, or the monthly list (including
missing months) to preserve explicit limitations. Never mix overlapping annual
and monthly archives of the same year. `archive_import_status` describes
import availability only; `coverage_status` remains unknown. The buyer registry
snapshot is not contract coverage and has no recommended analytic scope.
Batch detail pagination does not affect the summary. No repeated monthly
coverage calls are needed; use analytical tools and then document evidence.

Thresholds also accept decimal comma strings with 1–2 fractional digits,
e.g. `"15000,00"`. Ambiguous thousands grouping (`"15,000"`) and mixed
separators (`"15.000,00"`) are rejected. Numeric and dot-decimal behavior is
unchanged. No migration, cache, persistent session, LLM or agent is added.

### Analysis availability: unavailable is not zero

The analytical reference format is now `procurement-analysis-reference-v2`.
The analytical method and parser are unchanged; the reference schema gains
nullable population fields and binds the availability/interpretation fields.
Keep old v1 responses together with their original hashes and code revision;
v2 reference IDs will differ even when the underlying figures are identical.

All five analytics explicitly distinguish:

- `analysis_available: false`, `analysis_status: no_imported_period`,
  `archive_import_status: none`: no requested official archive has been
  processed with the current parser. The metric, observations, source counts,
  exclusions, and population reference counts/hashes are **null**. There is no
  calculation, not a calculation of zero. The result is a successful query
  about data availability, not a completed analysis. Its integrity reference
  documents the unavailable scope, and `next_step` gives a coverage query.
  If that query reveals monthly archives, explicitly retry using
  `recommended_analysis_periods`; the original analytic query is never
  silently broadened to include different packages.
- `analysis_available: true`, `analysis_status: no_eligible_awards`: imported
  input exists but no observations satisfy the analytical conditions. Zero
  counts are meaningful for this observed scope only.
- `analysis_available: true`, `analysis_status: observed_sample`: eligible
  observations are available. Individual metrics may remain unavailable
  (e.g. insufficient price-comparison sample).
- `archive_import_status: partial` means some requested archive packages
  are missing. Results describe imported inputs only, even when counts are
  zero; missing input must never be treated as evidence of absence.
  `all_requested_packages_processed` still does not establish real-world
  coverage.

The `interpretation` field states the relevant limitation explicitly.
No database migration, new permissions or changes to the client are needed.


### Paging and selected-month exit status

Search and party return up to 50 **record versions** per call (also capped by
response bytes), not a census of awards. Follow `next_arguments` exactly while
`has_more` is true; it contains the same canonical filters and an opaque keyset
cursor ordered by update time, source ID and version hash. Legacy `offset` is
supported up to 10,000; cursors can continue beyond that bound. Do not mix a
cursor with nonzero offset or change filters. Each call is read-only and has
its own transaction; freeze imports during a census if consistent pagination
is needed. Count/aggregate awards with the version-aware analytical tools, not
by summing search rows. Coverage, contract and evidence retain bounded offset
pagination and report the offset limit explicitly.

Prefer `periods` for every procurement call, copying
`recommended_analysis_periods` from coverage; singular `period` remains
supported. An explicit monthly backfill subset returns zero when its requested
months succeeded (including `already_processed`); the annual report still
marks absent months as partial and includes `attempted_status` and
`missing_attempted_periods`. Full-year runs still require all 12 months.

BORME normalizes accents, spacing, punctuation and recognized terminal corporate
forms for candidate retrieval only. Original names and documents are retained;
name matches, including token-boundary partial matches, do not establish NIF
identity. A zero result is limited to the requested dates and successful search.

## Descubrir sociedades por adjudicaciones municipales y concesiones

`procurement_company_discovery` solo se registra al seleccionar
`MCP_TOOLSET=procurement-research`. Requiere un lector de contratación
(`PROCUREMENT_READ_DATABASE_URL`) y la salida HTTPS que ya usa `bdns_search`.
No requiere BORME ni un modelo. Los clientes con lista cerrada de nombres
deben habilitar la herramienta expresamente tras desplegarla.

Ejemplo de argumentos para una página de un mes. Consultar primero
`procurement_coverage` para elegir hasta doce paquetes disponibles de publicación.
Las fechas de adjudicación y concesión comparten el intervalo inclusivo indicado
(hasta 367 días), independiente de los paquetes.

```json
{
  "datasets": ["placsp_minor", "placsp_profiles"],
  "periods": ["2025-01"],
  "buyer_postal_province": "09",
  "execution_nuts": "ES412",
  "date_from": "2025-01-01",
  "date_to": "2025-01-31",
  "min_authorities": 2,
  "limit": 3
}
```

- Los dos filtros territoriales son obligatorios. La sede se aproxima con la
  dirección postal española publicada por el comprador. La ejecución exige el
  código NUTS 3 exacto del proyecto o lote. Ninguno ubica la empresa o la ayuda.
- Se exige jerarquía Ayuntamientos, mención expresa de Ayuntamiento en el
  órgano y un único NIF de corporación local con formato P. Se excluyen
  menciones de entidad local menor y junta vecinal. Hay falsos negativos
  posibles por idioma, abreviaturas o direcciones incompletas. Se cuentan
  NIF distintos, aunque varias concejalías o canales compartan uno.
- Se aplican las exclusiones de las analíticas de adjudicación y la última
  versión observada de cada fuente en cada canal. Solo se admiten sociedades
  A/B con control válido y un único par NIF publicado. No se unen etiquetas
  CIF, VAT o nombres. El umbral admite de 2 a 10 ayuntamientos.
- Se ordena por número de ayuntamientos descendente y NIF ascendente. Cada
  página contrasta entre 1 y 5 empresas en serie. Pasar `next_cursor` como
  `cursor` conservando filtros. Se recalcula la selección local y se rechaza
  el cursor si cambia la selección o la cobertura. El cursor no congela BDNS.
- Cada empresa conserva una referencia por canal y ayuntamiento para los diez
  primeros ayuntamientos. Una misma fuente, versión y resultado conserva la
  lista de canales sin duplicar la cita. Usar `procurement_evidence` con uno de
  esos canales, los períodos, source_id y version_sha256 y comprobar result_index.
  No sumar canales ni extrapolar contratos únicos.
- BDNS admite un NIF por búsqueda. Solo `explicit_fiscal_match` acredita el
  cruce observado con el número explícito en el beneficiario de una concesión
  nacional consultada por fecha. Verificar codConcesion y record_lookup_url.
  La concesión no acredita pago ni irregularidad. Se ignoran las bases y
  las coincidencias nominales. Se revisan hasta cinco registros por empresa.
  `no_match_in_sample`, `unconfirmed`, `unavailable`, `not_queried` y
  `limit_reached` impiden concluir ausencia. Revisar también los paquetes
  ausentes por canal. La cobertura de publicación sigue siendo desconocida.
- Lector SQL en transacción de solo lectura, máximo 10.000 versiones por canal
  y 2,5 s por sentencia. El exceso deja el canal indisponible. Presupuesto
  compartido de 23 s, 4 s por consulta BDNS y corte MCP de 28 s.
  Para enriquecer una sociedad concreta después, usar el expediente y tratar
  la publicación BORME por nombre solo como candidata.

## Comparación temporal opcional en procurement_company_dossier

Para preguntar qué párrafos mercantiles se inscribieron en los 30 días previos
a una adjudicación, añadir estos campos a una consulta normal del expediente.

```json
{
  "temporal_days": 30,
  "temporal_basis": "registration",
  "temporal_direction": "before",
  "temporal_anchor": "award"
}
```

Sin campos temporales se mantiene la respuesta habitual. El cálculo usa solo
la muestra ya recuperada. No añade descargas, amplía fechas ni sigue páginas.
Se mantienen los límites de 1 a 5 resultados por fuente o canal, 367 días de
adjudicación y concesión, hasta 366 días de publicación en archivo o 3 en línea,
23 segundos de presupuesto compartido y 256.000 bytes de respuesta.

- `temporal_days` activa la comparación. Entero de 0 a 366, límite inclusivo.
  `delta_days` es la fecha BORME elegida menos la fecha de adjudicación o
  concesión en días naturales. `before` exige signo negativo, `after` positivo
  y `both` (predeterminado) admite también el mismo día. Para 0 usar `both`.
- `temporal_basis` admite `publication` por defecto o `registration` para la
  inscripción explícita del párrafo de sección A. No se deduce la fecha del
  acuerdo societario. Las fechas ausentes, inválidas o ambiguas se omiten de
  la comparación que las necesite. No se sustituyen por otras fechas.
- `temporal_anchor` selecciona `award`, `grant` o `both` por defecto. Se
  comparan adjudicaciones del filtro fiscal exacto y concesiones con el
  identificador explícito en el beneficiario y referencia individual. Las
  variantes fiscales separadas y las coincidencias de texto quedan fuera.
  BORME mantiene siempre el carácter de candidato nominal.
- En `temporal_comparison.pairs`, resolver cada `evidence` desde la raíz de
  la respuesta. Citar source_id, versión, resultado y canal de adjudicación,
  o código y URL de consulta de concesión. Para BORME citar CVE, anuncio,
  URL original y `record.metadata.actos[act_index]` (índice desde cero).
  Varios cargos de un párrafo no generan pares adicionales. Las referencias
  coincidentes conservan sus canales sin sumar importes. Versiones o fechas
  contradictorias para la misma clave quedan en `omissions`.
- Se revisan los primeros 32 párrafos por anuncio y se muestran hasta 20 pares
  por menor distancia absoluta, fecha de referencia, diferencia con signo,
  punteros de evidencia e índice. Comprobar `truncated`, `omissions`, `coverage`
  y `window_edges`. Si el resultado no cabe, se descarta primero la comparación
  con aviso de presupuesto. Una muestra vacía o incompleta no prueba ausencia.
- `publication_continuity` solo describe días de publicación contabilizados.
  Una inscripción puede publicarse después del corte, por lo que la comparación
  por inscripción siempre es parcial. Si la ventana cruza los límites disponibles
  haría falta consultar más publicaciones para cubrirla. El sistema no lo hace
  automáticamente. Proximidad temporal no acredita identidad, vigencia,
  causalidad, pago ni irregularidad.

### Cómo interpretar la guía del expediente

La respuesta textual y la estructurada contienen el mismo JSON. Cuando cabe
en el presupuesto, `reading_guide` distingue las siguientes referencias.

- `fiscal_filter` refleja los argumentos recibidos por el servidor. Si se omite
  el esquema, `requested_scheme` queda en null y `effective_scheme` toma NIF
  por compatibilidad. El dígito de control no permite deducir la etiqueta
  usada por el publicador. Respetar la etiqueta expresada por el usuario.
- Cada canal PLACSP indica el filtro estricto y, si hay observaciones elegibles,
  el par publicado. Los candidatos de `scheme_review` quedan fuera de la
  cronología y de las comparaciones. No sumarlos ni confirmar identidad.
- BDNS usa un parámetro común nifCif. La presencia explícita del número en el
  beneficiario no acredita una etiqueta. Un identificador empresarial diferente
  o varios incompatibles impiden usar la concesión como referencia temporal.
- En archivo BORME, `registry_province` conserva código solicitado, devuelto y
  nombre según el [catálogo del INE](https://www.ine.es/daco/daco42/codmun/cod_provincia.htm)
  incluido localmente. Ante discrepancia del código se rechaza la fuente.
  No deducir provincia registral del territorio del concedente ni de la ejecución.

En `temporal_comparison`, `absolute_days` es la distancia mínima que debe admitir
la ventana con esa dirección. `margin_days` resta esa distancia al límite.
Cero incluye el par. Un margen negativo lo excluye. Primero se cuentan los
descartes por dirección y después por distancia. `nearest_outside_window`
muestra como máximo un ejemplo excluido por distancia, separado de `pairs`.
Los recuentos se refieren solo a la muestra comparable.

## Incremental monthly ZIPs (operator only)

Run the idempotent migration once with the schema owner on the target database.
The dedicated operator needs SELECT and INSERT on procurement.package_check and
USAGE on its identity sequence where required. No MCP grants are needed. Keep
the existing writer DSN outside the repository and use a private, persistent
local archive. The one-off ingest command and RustFS path remain separate.

```sh
export PYTHONPATH=tools
python -m procurement init-db
python -m procurement.backfill placsp_minor 2025 --month 1 --archive-dir "$ARCHIVE" --mode refresh
python -m procurement.backfill placsp_minor 2025 --month 1 --archive-dir "$ARCHIVE" --mode replay
```

Repeat --month for selected publication packages. Omitting it requests January
through the current month for an open year, or all twelve months for a past year.
The monthly URL may change in place, including corrections to closed months.
Choose the months to revisit explicitly. No schedule or historical sweep is installed.

* **refresh** (default) uses the last successfully checked official batch at the
  catalogue URL. A strong ETag and available archived object permit If-None-Match.
  Only a 304 echoing that strong tag plus a local SHA-256 and length check yields
  revalidated. An ambiguous 304 consumes an attempt and triggers an unconditional
  GET within the remaining budget. Weak ETags, Last-Modified alone (second precision),
  size, URL and pre-migration batches cannot establish byte equality. Expect full
  transfer and SHA comparison in those cases. A 200 is downloaded even for unchanged
  content. Inspect download.bytes_received for the final attempt and attempt_failures
  separately for earlier transfers. archive_bytes is object size.
* **replay** uses the latest successfully checked official object, falling back to
  the latest processed official batch before the first successful check. It verifies
  the local bytes without HTTP. Missing or corrupt originals fail closed. Investigate
  and recover damaged files from trusted backup before retrying. local_unverified
  batches never seed replay. A new parser version creates its own batch. An existing
  processed batch skips XML parsing, including after a full identical download.
* **month_result** separates batch status from freshness. verified applies to this
  successful remote check only, not_checked to local replay and unknown to failure.
  content_changed compares SHA with the preceding good version when comparable.
  On failure inspect previous_sha256 and previous_checked_at. A competing operator
  gets PACKAGE_BUSY. Checks are append-only and successful ones commit with the
  batch. Failures leave earlier objects and batches in place. Inspect the operator
  output for errors before acquisition or when the database cannot record a check.

The annual report queries historical observations in one channel, including
previously imported months outside this invocation. It does not attest that every
package is fresh or represent a replacement snapshot. requested_periods concern
publication, award_from and award_to filter award dates independently. Coverage
remains unknown even with all packages present. Never add overlapping channels,
monthly totals or revisions as distinct awards.

A limited probe of the official minor-contract January 2025 URL returned 200
with a strong ETag and then 304 with the same ETag on conditional GET. HEAD
disconnected. No response body was consumed by the probe. This observation
does not guarantee validator support for other periods or channels. The automated
operator tests use a loopback HTTP server, synthetic ZIPs and a disposable
PROCUREMENT_TEST_DATABASE_URL.

## Read-only monthly inventory

Keep the existing single-package `plan DATASET PERIOD` for catalogue URL planning
without a database. To inspect local holdings, use the operator connection
(`PROCUREMENT_DATABASE_URL`, SELECT on procurement.batch and procurement.package_check)
and the private archive directory. Do not expand the MCP reader's privileges.
The inventory uses a read-only repeatable-read snapshot, closes it before reading
files and never writes a package check.

```sh
export PYTHONPATH=tools
python -m procurement plan placsp_profiles 2025-01 --through 2025-12 \
  --also placsp_minor --also placsp_aggregated --archive-dir "$ARCHIVE" --catalogue --human
```

Use 1–24 inclusive publication months in the catalogue calendar. Omit --human
for JSON and --catalogue for offline operation. With --catalogue, only the
official HTML documentation for each selected channel is requested. Links are
compared against the reviewed monthly URL, never followed. A listing confirms
a published link only. A missing link or unavailable page does not prove absence.
No ZIP is transferred or parsed. SHA verification reads the selected original
from disk. Run during a quiet interval as the filesystem is outside the DB snapshot.

* Inspect state and official_batches alongside local_unverified. A processed
  official version may coexist with failed attempts, other parser versions
  or an unverified copy. Archive integrity and replay refer to the same
  last good official object selected by backfill.
* Check last_attempt, last_attempt_at and last_verified_at independently.
  A failed attempt leaves the previous verification date intact. No check
  history means unknown freshness, even for a closed year. A conditional GET
  may still transfer a full ZIP. estimated_full_download_bytes is a historical
  local size, null when unknown. Never extrapolate a missing month's size.
* For one approved month, choose one of the following commands. Refresh checks
  the origin or acquires a missing published package. Replay works offline for
  verified originals and parses only when required by the parser version.
  Resolve blocked, repair_archive, review and confirm_listing states first.
  Re-run the plan afterwards. Do not add results across channels or interpret
  publication coverage as coverage of awards made in the same year.

```sh
python -m procurement.backfill placsp_aggregated 2025 --month 2 --mode refresh --archive-dir "$ARCHIVE"
python -m procurement.backfill placsp_aggregated 2025 --month 2 --mode replay --archive-dir "$ARCHIVE"
```

## Preserved annual PLACSP downloads

For a trusted operator with a preserved official acquisition receipt only.
Use the ordinary local import for any untrusted file. A checksum cannot establish
origin by itself. Obtain the log digest independently from the controlled
acquisition record, never from an untrusted uploader. Retain the original log
and command output privately with the archive. This is an operator trust
boundary, not a digital signature or a public upload interface.

```sh
PYTHONPATH=tools python -m procurement.annual placsp_profiles YYYY \
  --original "$ZIP" --log "$LOG" --trusted-log-sha256 "$TRUSTED_DIGEST" \
  --archive-dir "$ARCHIVE"
```

The bounded NDJSON log must contain a unique ordered started/received pair
for the selected dataset. Both include dataset, event and timezone-aware time.
The start includes the exact catalogue URL. Receipt fields are size, sha256
and validation with outcome downloaded and a strong etag. The operator checks
the staged bytes before any admission. No HTTP, migration, local batch update
or new remote validation timestamp. Offline admission rejects a conflicting
processed official annual hash. Retry with identical inputs after rollback.
An unreferenced immutable ZIP can remain after parse failure.

Only this explicit annual path allows 20 GiB total expansion, with 2 GiB
compressed, 4096 DEFLATE Atom members, 64 MiB per member and 64:1 maximum
expansion per member. No encrypted entries or streaming data descriptors.
A bounded preflight independently counts inflated bytes and verifies CRC,
then the existing safe Atom parser processes one member at a time. The two
passes trade CPU for integrity without extracting XML to disk. Progress is
uncommitted until the final batch result. Check coverage with period YYYY.
Do not combine monthly and annual packages or conflate publication and award dates.
