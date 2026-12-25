"""Optional, local-only comparisons of section A paragraphs with dossier evidence."""
from collections import Counter, defaultdict

from .analytics import day
from .corporate_events import registration
from .query import integer

FIELDS = {"temporal_days", "temporal_basis", "temporal_direction", "temporal_anchor"}
MAX_PAIRS = 20
MAX_PARAGRAPHS = 32


def options(raw):
    if not FIELDS.intersection(raw):
        return None
    try:
        days = integer(raw, "temporal_days", None, 0, 366)
    except ValueError:
        raise ValueError("Indica temporal_days entero de 0 a 366. Omite todos los campos temporal_* para desactivar.") from None
    result = {"days": days}
    for key, allowed in (("basis", ("publication", "registration")),
                         ("direction", ("both", "before", "after")),
                         ("anchor", ("both", "award", "grant"))):
        value = raw.get("temporal_" + key, allowed[0])
        if value not in allowed:
            raise ValueError(f"Usa temporal_{key} entre {', '.join(allowed)}.")
        result[key] = value
    if days == 0 and result["direction"] != "both":
        raise ValueError("Para temporal_days=0 usa temporal_direction=both u omite la dirección.")
    return result


def anchors(timeline, anchor, omitted):
    groups = defaultdict(list)
    for i, event in enumerate(timeline):
        ref = event["reference"]
        if event["type"] == "contract_award" and anchor in ("both", "award"):
            if not ref.get("source_id") or not ref.get("version_sha256") or not ref.get("result_index"):
                omitted["incomplete_award_reference"] += 1
                continue
            key = ("award", ref["source_id"], ref["result_index"])
            version = ref["version_sha256"]
        elif event["type"] == "grant" and anchor in ("both", "grant"):
            if event["identity_match"] != "explicit_fiscal_id_in_record":
                omitted["beneficiary_id_unconfirmed"] += 1
                continue
            if not ref.get("codConcesion") or not ref.get("record_lookup_url"):
                omitted["incomplete_grant_reference"] += 1
                continue
            key = ("grant", ref["codConcesion"])
            version = ref.get("bdns_id")
        else:
            continue
        groups[key].append((i, version, day(event["date"])))
    for key, entries in groups.items():
        if len({(version, dt) for _, version, dt in entries}) > 1:
            omitted["conflicting_" + key[0]] += 1
            continue
        dt = entries[0][2]
        if dt is None:
            omitted["invalid_" + key[0] + "_date"] += 1
            continue
        yield dt, dict(type=key[0], date=dt.isoformat(),
                       identity_match=timeline[entries[0][0]]["identity_match"],
                       evidence=[f"/timeline_sample/{i}" for i, _, _ in entries])


def paragraphs(timeline, basis, omitted, conflicts):
    for i, event in enumerate(timeline):
        if event["type"] != "corporate_publication":
            continue
        ref = event["reference"]
        if (ref.get("identificador"), ref.get("numero_anuncio")) in conflicts:
            continue
        acts = (event["record"].get("metadata") or {}).get("actos")
        if (ref.get("seccion") != "A" or not ref.get("identificador") or not ref.get("numero_anuncio")
                or not isinstance(acts, list) or not acts):
            omitted["missing_section_a_evidence"] += 1
            continue
        published = day(event["date"])
        seen = set()
        for index, raw in enumerate(acts[:MAX_PARAGRAPHS]):
            text = " ".join(raw.split()) if isinstance(raw, str) else ""
            if not text:
                omitted["empty_paragraph"] += 1
                continue
            if text in seen:
                continue
            seen.add(text)
            reg = registration(text.partition("Datos registrales.")[2], event["date"]) or {}
            registered = day(reg.get("registration_date"))
            dt = registered if basis == "registration" else published
            if dt is None:
                omitted["missing_or_ambiguous_" + basis + "_date"] += 1
                continue
            yield dt, dict(evidence=f"/timeline_sample/{i}", act_index=index,
                           publication_date=event["date"], registration_date=reg.get("registration_date"),
                           identity_match="name_candidate")
        omitted["paragraph_limit"] += max(0, len(acts) - MAX_PARAGRAPHS)


def compare(result, selection):
    timeline = result["timeline_sample"]
    omitted = Counter()
    points = list(anchors(timeline, selection["anchor"], omitted))
    sources = result["sources"]
    borme = next(s for s in sources if s["tool"] == "borme_search")
    data = borme["data"] or {}
    start = day(data.get("start") or borme["arguments"].get("date_from"))
    end = day(data.get("end") or borme["arguments"].get("date_to"))
    # The normal timeline collapses repeated notices. Check the original sample
    # for incompatible versions before using the surviving publication.
    versions = defaultdict(set)
    for record in data.get("results") or []:
        if isinstance(record, dict):
            meta = record.get("metadata") or {}
            key = (meta.get("identificador"), meta.get("numero_anuncio"))
            versions[key].add((meta.get("xml_sha256"), record.get("date"), str(meta.get("actos"))))
    conflicts = {k for k, values in versions.items() if len(values) > 1}
    if conflicts:
        omitted["conflicting_notice"] = len(conflicts)
    notices = list(paragraphs(timeline, selection["basis"], omitted, conflicts))
    coverage = []
    for s in sources:
        details = s["data"] or {}
        exclusions = details.get("exclusions")
        coverage.append(dict(source=s.get("dataset", s["tool"]), status=s["status"],
                             sample_limited=bool(s.get("sample_truncated") or s.get("result_limit_reached")),
                             missing_packages=details.get("missing_periods"),
                             excluded_dates=exclusions.get("missing_or_invalid_award_date", 0) if exclusions is not None else None,
                             ambiguous_versions=exclusions.get("ambiguous_or_undated_latest_source", 0) if exclusions is not None else None))
    days, direction = selection["days"], selection["direction"]
    candidates = []
    outside = 0
    wrong_direction = 0
    nearest = None
    edges = []
    for dt, point in points:
        low = dt.toordinal() - (0 if direction == "after" else days)
        high = dt.toordinal() + (0 if direction == "before" else days)
        if start and end and (low < start.toordinal() or high > end.toordinal()):
            edges.append(dict(anchor=point["evidence"], before_start=low < start.toordinal(),
                              after_end=high > end.toordinal()))
        for when, notice in notices:
            delta = (when - dt).days
            relation = "before" if delta < 0 else "after" if delta > 0 else "same_day"
            if direction not in ("both", relation):
                wrong_direction += 1
                continue
            distance = abs(delta)
            pair = dict(anchor=point, borme=notice, delta_days=delta, relation=relation,
                        borme_date=when.isoformat(), absolute_days=distance,
                        margin_days=days - distance, within_window=distance <= days)
            if distance <= days:
                candidates.append(pair)
            else:
                outside += 1
                if nearest is None or distance < nearest["absolute_days"]:
                    nearest = pair
    candidates.sort(key=lambda p: (abs(p["delta_days"]), p["anchor"]["date"], p["delta_days"],
                                   p["anchor"]["evidence"], p["borme"]["evidence"], p["borme"]["act_index"]))
    truncated = len(candidates) > MAX_PAIRS
    continuity = ("unknown" if not start or not end or data.get("coverage") != "requested_days_accounted"
                  else "outside_publication_range" if edges else "publication_days_accounted")
    partial = (not points or not notices or any(omitted.values()) or truncated or edges
               or continuity == "unknown" or selection["basis"] == "registration"
               or any(c["status"] != "observed" or c["sample_limited"] or c["excluded_dates"]
                      or c["ambiguous_versions"] for c in coverage))
    return dict(selection=selection, status="partial" if partial else "observed_sample",
                outcome="pairs_in_sample" if candidates else "inconclusive" if partial else "no_pairs_in_sample",
                coverage=coverage, publication_continuity=continuity, window_edges=edges,
                publication_range=[str(d) if d else None for d in (start, end)],
                omissions={k: v for k, v in omitted.items() if v}, truncated=truncated,
                excluded_by_direction=wrong_direction, excluded_by_distance=outside,
                nearest_outside_window=nearest, pairs=candidates[:MAX_PAIRS],
                interpretation="Días naturales BORME menos adjudicación o concesión. absolute_days es el mínimo de días "
                "necesario para incluir el par con esta dirección. Un límite menor lo excluye. margin_days "
                "es límite menos distancia, cero incluido y negativo excluido. "
                "BORME solo por nombre. La inscripción no fecha el acuerdo y puede publicarse más tarde. "
                "Solo muestra, sin ampliar fechas ni sumar canales. La proximidad no acredita causalidad ni irregularidad.")
