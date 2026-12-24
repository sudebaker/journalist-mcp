# Expediente empresarial

La CLI y la herramienta [procurement_company_dossier](expediente-mcp.md) comparten el mismo recopilador determinista. La CLI admite ventanas y plazos más amplios. La herramienta solo se anuncia en el perfil de investigación.

## Operator CLI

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
corruption or any fault. The [documented corporate events](expediente-mcp.md#actos-societarios-de-la-sección-a)
remain scoped to a notice. Current roles and links between people or companies
require further evidence.

For Aristeo, the same investigation can be performed using its existing
procurement_supplier_profile, procurement_evidence, bdns_search and borme_search
tools. The operator CLI is an independent reproducible baseline and does not
require changing Aristeo.
