"""Shared local BDNS scope for the two bounded company tools."""
from collections import Counter
import os
import time

from .analytics import canonical_sha256, corporate_number
from .query import RecoverableQueryError

NOTE = ("BDNS local · Origen de los datos: Intervención General de la Administración del Estado. "
        "Journalist-MCP excluye nombres y personas físicas. Solo NIF A/B exactos. "
        "Sin revalidación remota. Una muestra sin coincidencias no descarta ayudas. "
        "Alta y concesión no acreditan publicación ni pago.")


def route(raw):
    mode = raw.get("bdns_mode", "local" if os.getenv("BDNS_READ_DSN") else "online")
    if mode not in ("online", "local"):
        raise RecoverableQueryError("bdns_mode must be local or online")
    return mode


def batch(numbers, start, end, limit, deadline, page=None):
    """Return one shared coverage description, never repeat a remote query."""
    scope = dict(mode="local", date_from=start, date_to=end, remote_checked=False, note=NOTE)
    if not numbers or time.monotonic() + 4.5 > deadline:
        return dict(scope, coverage="not_queried", reason="deadline" if numbers else "no_candidates"), {}
    if page and len(numbers) > 10000:
        return dict(scope, coverage="not_queried", reason="candidate_budget"), {}
    if not all(corporate_number(n) for n in numbers):
        return dict(scope, coverage="not_queried", reason="outside_corporate_scope"), {}
    if not os.getenv("BDNS_READ_DSN"):
        return dict(scope, coverage="unavailable", reason="reader_missing"), {}
    try:
        from bdns.local import lookup_many
        from bdns_search.main import _item_to_evidence
        args = (numbers, start, end, limit, _item_to_evidence)
        if page:
            data, counts, versions = lookup_many(*args, page)
        else:
            data = lookup_many(*args)
        sample = next(iter(data.values()))["structured_content"]
        days = sample["days"]
        scope.update(coverage=sample["coverage"], missing_days=sample["missing_days"],
                     mixed_scope_days=sum(bool(d.get("mixed")) for d in days.values()),
                     impact_region_ids=sorted({d["impact_region_id"] for d in days.values()
                                               if d.get("impact_region_id")}),
                     day_states=dict(Counter(v["state"] for v in days.values())),
                     days=dict(list(days.items())[:10]), days_truncated=len(days) > 10,
                     days_sha256=canonical_sha256(days), terms=sample["terms"], endpoint=sample["endpoint"])
        if "capture_health" in sample:
            scope["capture_health"] = sample["capture_health"]
        if page and sample["coverage"] in ("partial", "pages_read"):
            scope.update(checked_companies=len(numbers), matched_companies=len(counts),
                         matched_grants=sum(counts.values()), matches_sha256=canonical_sha256(versions),
                         remaining_matches=max(0, len(counts)-sum(page)))
        return scope, {n: {key: data[n]["structured_content"][key] for key in ("results", "truncated")}
                       for n in data}
    except ValueError:
        return dict(scope, coverage="not_queried", reason="invalid_local_window"), {}
    except Exception:
        return dict(scope, coverage="unavailable", reason="read_failed_or_timeout"), {}
