"""Optional, offline projection of the current page. References never authorize a fetch."""
import re
from urllib.parse import urlsplit


def project(tool, read, args, kinds=None):
    if not isinstance(args, dict) or "include_documents" not in args:
        return read(args)
    filters = args.copy()
    enabled = filters.pop("include_documents")
    if type(enabled) is not bool:
        raise ValueError("include_documents debe ser booleano")
    data = read(filters)
    if enabled:
        data["documentary"] = envelope(tool, data, kinds)
    return data


def reference(url):
    # Syntax only. Consumers must independently authorize destinations and redirects.
    try:
        parts = urlsplit(url) if isinstance(url, str) else None
        if (parts and parts.scheme == "https" and parts.hostname and parts.username is None
                and parts.port in (None, 443) and not re.search(r"[\s\\\x00-\x1f]", url)):
            return url
    except ValueError:
        pass
    return None


def fields(row, *names):
    return {k: row[k] for k in names if k in row}


def envelope(tool, data, kinds=None):
    items = []
    status = data.get("status", "facets")
    for path, row, ident, role, kind, url, fmt, sha, locator in sources(tool, data, kinds):
        states = [status, row.get("check_status"), row.get("source_status"), row.get("freshness")]
        withdrawn = "withdrawn" in states
        stale = any(v in ("last_good", "failed", "changed", "acquisition_failed", "review_required", "manual")
                    for v in states)
        link = None if withdrawn else reference(url)
        reason = None
        if withdrawn:
            reason = "withdrawn"
        elif kind in ("directory", "card"):
            reason = "indirect_link" if link else "no_direct_link"
        elif kind == "query":
            reason = "requires_post"
        elif not link:
            reason = "invalid_reference" if url else "not_published_in_record"
        if not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{64}", sha):
            sha = None
        dates = dict(row.get("dates") or {})
        dates.update(fields(row, "approval_conflict", "date_conflict", "card_approval"))
        if tool == "official_sources":
            dates.update(fields(data, "checked"))
        dates.update(fields(row, "signed", "decided", "report_published", "source_updated",
                            "checked_at", "accepted_at", "source_checked_at", "observed", "admitted_at",
                            "last_check", "registered"))
        if role in ("report", "erratum"):
            event = row.get("approval" if role == "report" else "report_correction") or {}
            dates.update(fields(event, "approved", "declared_session"))
        if role == "bulletin":
            dates.update(fields(row.get("resolution") or {}, "published", "decided", "publication_order"))
        if role == "resolution" and row.get("publication_conflict"):
            dates["publication_conflict"] = row["publication_conflict"]
        state = "snapshot" if sha else "reference"
        if status in ("unavailable", "not_imported", "not_loaded", "integrity_error"):
            state = "manifest_only"
        if stale:
            state = "last_good"
        publisher = row.get("issuer") or row.get("publisher") or data.get("publisher")
        if tool == "procurement_appeals" and not publisher:
            from procurement_appeals.source import BODIES
            publisher = BODIES.get(data["filters"]["tribunal"])
        if tool == "audit_reports" and "hashes" in row:
            publisher = "BOE" if role == "resolution" else "Tribunal de Cuentas"
        items.append(dict(
            record=path, id=ident, role=role, kind=kind, url=link, format=fmt,
            publisher=publisher,
            version=sha, record_version=row.get("version") or row.get("metadata_version") or data.get("catalog_version"),
            digest=dict(sha256=sha, of=role, applies_to_get=bool(sha and not reason)) if sha else None,
            locator=locator, dates=dates, verification=row.get("verification"),
            state="withdrawn" if withdrawn else state,
            original_unavailable_reason=reason, license=row.get("license"),
            checks=fields(row, "source_status", "check_status", "freshness")))
    return dict(schema="journalist.documents.v1", tool=tool, coverage=status, page_only=True,
                next_offset=data.get("next_offset"), items=items,
                limits="Referencias de esta página. No acreditan vigencia ni autorizan acceso o redistribución. "
                       "Contrasta versión y permisos. Consulta alcance, conflictos y límites del registro.")


def sources(tool, data, kinds):
    if tool == "budget_execution" and data.get("source"):
        yield ("", data, data["source"] + "/" + data["period"] + "/" + data["territory"],
               "workbook", "original", data["url"], "XLSX", data["sha256"], fields(data, "sheet", "cells"))
    if tool == "local_accounts":
        if "reference" in data:
            ref = data["reference"]
            yield ("", data, data["filters"]["year"], "archive", "original", ref["url"], "ZIP",
                   ref["sha256"], fields(ref, "member", "member_sha256", "table", "inventory"))
        for part, ref in data.get("references", {}).items():
            yield ("", data, data["province"] + "/" + part, "response", "query", ref["url"], "JSON",
                   ref["sha256"], fields(ref, "table", "form"))
    for group in ("results", "document_reviews"):
        for i, row in enumerate(data.get(group, [])):
            path = f"/{group}/{i}"
            if tool == "official_sources":
                kind = (kinds or {}).get(row["id"], "directory")
                yield (path, row, row["id"], "catalog_entry", kind, row.get("url"),
                       row.get("format") if kind == "original" else "HTML", None,
                       fields(row, "period", "resource", "gaps", "limitation"))
                if row.get("directory"):
                    yield (path, row, row["id"], "directory", "directory", row["directory"], "HTML", None, {})
            elif tool == "administrative_agreements":
                from administrative_agreements.source import replay
                number = row["number"]
                yield (path, row, number, "registry_response", "original", replay(number), "JSON",
                       row["sha256"], fields(row, "row_id"))
                primary = "desc_rrega_pdf_conveni"
                docs = row.get("documents") or {}
                for field in [primary, *sorted(set(docs) - {primary})]:
                    main = field == primary
                    yield (path, row, number, "agreement" if main else field, "original" if main else "annex",
                           docs.get(field), "PDF" if main else None, None, dict(field=field))
            elif tool == "public_entities":
                for j, ref in enumerate(row["references"]):
                    yield (path, row, row["code"], "entity" if not j else f"dictionary_{j}",
                           "original" if not j else "annex", ref["url"], "JSON", ref["sha256"], dict(index=j))
            elif tool == "procurement_appeals":
                yield (path, row, row["key"], "decision" if group == "results" else "review", "original",
                       row["url"], "PDF", row["sha256"], fields(row, "decision_page", "operative_pages", "page"))
            elif tool == "audit_reports":
                yield from audits(path, row, data.get("catalog"))


def audits(path, row, catalog):
    if "hashes" in row:
        hashes = row["hashes"]
        yield (path, row, row["number"], "report", "original", row.get("report_url"), "PDF",
               hashes.get("report"), fields(row.get("navigation", {}), "cover_page"))
        if hashes.get("card"):
            yield (path, row, row["number"], "card", "query", catalog, "HTML",
                   hashes["card"], dict(form=dict(numeroElemento=row["number"])))
        if row.get("resolution"):
            res = row["resolution"]
            yield (path, row, row["cve"], "resolution", "original", res["xml"], "XML",
                   hashes.get("resolution"), dict(cve=row["cve"]))
    elif "report" in row:
        yield (path, row, row["number"], "card", "card", row.get("card"), "HTML", None, {})
        for part in ("report", "erratum", "bulletin"):
            ref = row.get(part)
            if ref:
                yield (path, row, row["number"], part, "original" if part == "report" else "annex",
                       ref["url"], "PDF", ref["sha256"], fields(row, "year"))
    else:
        card = row.get("url_kind") == "official_card"
        yield (path, row, row["key"], "report", "card" if card else "original", row.get("url"),
               "PDF", row["sha256"], fields(row, "page", "years", "periods", "report_reference", "period_reference"))
        if not card and row.get("card"):
            yield (path, row, row["key"], "card", "card", row["card"], "HTML", None, {})
