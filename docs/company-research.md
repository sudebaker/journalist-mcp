# Company research dossier (operator pilot)

This is the first deterministic cross-source company investigation workflow.
It composes the existing tools, without an LLM, without adding an MCP tool or
changing the procurement-research allowlist, and without modifying Aristeo.
It uses only the configured procurement reader and the existing public-source
tools. No DB writes, schema changes, downloads of procurement archives, or
automatic entity merges.

Run from the Journalist-MCP checkout using the existing read-only configuration.
Replace the placeholder identity with a legal entity and its published name:

```sh
PYTHONPATH=tools python -m procurement.company_research \
  --identifier B12345678 --name 'EMPRESA DE EJEMPLO SL' \
  --dataset placsp_minor --dataset placsp_profiles \
  --periods 2025-01 2025-02 \
  --award-from 2025-01-01 --award-to 2025-12-31 \
  --borme-from 2025-01-01 --borme-to 2025-01-07 \
  --execution-nuts ES412 --limit 10 > company-dossier.json
```

Omit --dataset to query all three procurement datasets separately. Periods are
exact imported packages, not automatic year expansion. Geographical NUTS applies
only to contracts. BDNS is queried nationally by exact identifier and the award
date window; BORME is queried nationally by the provided company name with its
own explicit date window (1–90 days; start small). Each search is bounded by the
result limit and existing tool timeouts. A timeout does not erase the other
source results. Partial dossiers are emitted with exit status 1.

The JSON preserves per-dataset analytical references, exact period coverage and
filters, individual contract evidence replay arguments, BDNS record IDs and
URLs, BORME publication references and raw acts (when returned), and a sample
chronology. It does not create a combined financial total. Distinguish:
- exact published procurement identifier;
- explicit fiscal ID in the returned BDNS record vs an ID-query result alone;
- BORME candidate by name, never automatically confirmed by NIF.

Zero matches are not proof of absence. A bounded list is not a census, and a
source failure is not a zero result. A BORME person named in an act is not
automatically an identified individual or a proven link to another company.
Before publication, retrieve the original documents, validate dates and
identities, and distinguish contracts from grants. The workflow does not claim
corruption or any fault. This pilot neither extracts administrator roles into a
canonical graph nor infers relations; those are the next planned step after
reviewing document-level evidence.

For Aristeo, the same investigation can be performed using its existing
procurement_supplier_profile, procurement_evidence, bdns_search and borme_search
tools. The operator CLI is an independent reproducible baseline and does not
require changing Aristeo.
