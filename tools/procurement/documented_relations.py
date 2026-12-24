"""Document-scoped statements. A display name never identifies a shared entity."""
import re

# A suffix is only a hint about the published wording, never a verified legal identity.
CORPORATE_SUFFIX = re.compile(
    r"(?:^|[ ,])(?:S\.?L\.?(?:U\.?)?|S\.?A\.?(?:U\.?)?|SOCIEDAD (?:LIMITADA|AN[ÓO]NIMA)(?: UNIPERSONAL)?)$",
    re.I,
)
MAX_RELATIONS = 40


def statements(timeline, scheme, identifier):
    for index, event in enumerate(timeline):
        pointer = f"/timeline_sample/{index}"
        reference = event["reference"]
        if event["type"] == "contract_award":
            buyer = reference.get("buyer")
            if not buyer or not buyer.get("identifiers"):
                continue
            yield {"kind": "contract_award", "evidence": pointer,
                   "subject": {"identity": "published_buyer_identifier", **buyer},
                   "object": {"identity": "exact_published_identifier", "scheme": scheme,
                              "identifier": identifier}}
        elif event["type"] == "grant":
            meta = event["record"].get("metadata") or {}
            levels = {k: meta[k] for k in ("nivel1", "nivel2", "nivel3") if meta.get(k)}
            if not levels or not (reference.get("bdns_id") or reference.get("codConcesion")):
                continue
            # The beneficiary filter is not proof of the beneficiary's identity.
            beneficiary = {"identity": "unresolved"}
            if event["identity_match"] == "explicit_fiscal_id_in_record":
                beneficiary.update(identity="explicit_fiscal_id_in_record", scheme=scheme,
                                   identifier=identifier)
            yield {"kind": "grant_record", "evidence": pointer,
                   "subject": {"identity": "unresolved", "published_authority_levels": levels},
                   "object": beneficiary}
        elif event["type"] == "corporate_publication":
            details = event.get("corporate_events") or {}
            for position, mention in enumerate(details.get("events", [])):
                name = mention.get("published_name")
                if not name or not mention.get("role") or not CORPORATE_SUFFIX.search(name):
                    continue
                if mention["kind"] not in {"sole_shareholder_declaration", "appointment",
                                            "reappointment", "cessation", "revocation"}:
                    continue
                registry = mention.get("registry")
                yield {"kind": mention["kind"], "role": mention["role"],
                       "evidence": pointer, "event_index": position, "act_index": mention["act_index"],
                       "document": reference["identificador"], "notice": reference["numero_anuncio"],
                       "subject": {"published_name": event["record"].get("title"),
                                   "identity": "registry_mention" if registry else "unresolved",
                                   "registry": registry, "match_to_query": "name_candidate"},
                       "object": {"published_name": name, "identity": "unresolved",
                                  "basis": "corporate_suffix_only"}}


def project(timeline, scheme, identifier):
    result = {"scope": "sample_only", "current_status": "unverified",
              "truncated": any(e.get("corporate_events", {}).get("truncated") for e in timeline),
              "items": []}
    for statement in statements(timeline, scheme, identifier):
        if len(result["items"]) >= MAX_RELATIONS:
            result["truncated"] = True
            break
        result["items"].append(statement)
    return result
