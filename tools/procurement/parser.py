"""Canonical CODICE normalization. Exact decimal strings; raw source remains authoritative."""
from decimal import Decimal, InvalidOperation
from datetime import datetime
import hashlib
import re
from lxml import etree

NS = {
    "a": "http://www.w3.org/2005/Atom",
    "at": "http://purl.org/atompub/tombstones/1.0",
    "cbc": "urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2",
    "ext": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2",
    "bext": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonBasicComponents-2",
}

def nodes(node, path):
    return node.findall(path, NS) if node is not None else []

def first(node, path):
    return node.find(path, NS) if node is not None else None

def value(node, path):
    child = first(node, path)
    return (child.text or "").strip() or None if child is not None else None

def text(node):
    return (node.text or "").strip() or None if node is not None else None

def timestamp(raw):
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.isoformat() if dt.tzinfo else None
    except ValueError:
        return None

def party(node):
    if node is None:
        return None
    wrapped = first(node, "cac:Party")
    if wrapped is not None:
        node = wrapped
    ids = [{"scheme": i.get("schemeName"), "value": text(i)}
           for i in nodes(node, "cac:PartyIdentification/cbc:ID") if text(i)]
    # No contact details; observations are not canonical entity matches.
    return {"name": value(node, "cac:PartyName/cbc:Name") or value(node, "cac:PartyLegalEntity/cbc:RegistrationName"),
            "identifiers": ids}

def amounts(node, mapping, warnings):
    out = []
    for field, role, tax in mapping:
        for el in nodes(node, f"cbc:{field}"):
            raw = text(el)
            try:
                # Reject exponent/oversized inputs before Decimal conversion.
                if not raw or len(raw) > 80 or not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", raw):
                    raise InvalidOperation
                amount = Decimal(raw)
            except InvalidOperation:
                warnings.append(f"invalid_amount:{field}")
                continue
            currency = el.get("currencyID")
            if currency is None:
                warnings.append(f"missing_currency:{field}")
            if amount < 0:
                warnings.append(f"negative_amount:{field}")
            out.append({"kind": role, "value": str(amount), "currency": currency, "tax": tax})
    return out

BUDGET = [("EstimatedOverallContractAmount", "estimated", "unknown"),
          ("TaxExclusiveAmount", "budget", "excluded"), ("TotalAmount", "budget", "included")]
AWARD = [("TaxExclusiveAmount", "award", "excluded"), ("TaxInclusiveAmount", "award", "included"),
         ("PayableAmount", "award_reported_payable", "unknown")]

def location(node):
    address = first(node, "cac:Address")
    if address is None:
        address = node
    code = value(node, "cbc:CountrySubentityCode") or value(address, "cbc:CountrySubentityCode")
    country_code = value(address, "cac:Country/cbc:IdentificationCode")
    # Some documents nest the NUTS code in the Country name field; only accept code-shaped values.
    nested = value(address, "cac:Country/cbc:Name")
    if not code and nested and re.fullmatch(r"[A-Z]{2}[A-Z0-9]{1,3}", nested.upper()):
        code = nested
    return {"country_subentity": value(node, "cbc:CountrySubentity") or value(address, "cbc:CountrySubentity"),
            "country_subentity_code": code, "country_code": country_code,
            "city": value(address, "cbc:CityName"), "postal_zone": value(address, "cbc:PostalZone")}

def project(node, warnings):
    return {"name": value(node, "cbc:Name"), "contract_type": value(node, "cbc:TypeCode"),
            "cpv": [text(e) for e in nodes(node, "cac:RequiredCommodityClassification/cbc:ItemClassificationCode") if text(e)],
            "execution_locations": [location(loc) for loc in nodes(node, "cac:RealizedLocation")],
            "amounts": amounts(first(node, "cac:BudgetAmount"), BUDGET, warnings)}

def parse_entry(entry):
    source_id = value(entry, "a:id")
    folder = first(entry, "ext:ContractFolderStatus")
    if not source_id or folder is None:
        raise ValueError("missing Atom id or ContractFolderStatus")
    warnings = []
    updated_raw = value(entry, "a:updated")
    updated = timestamp(updated_raw)
    if updated is None:
        warnings.append("invalid_or_missing_update")
    located = first(folder, "ext:LocatedContractingParty")
    buyer_node = first(located, "cac:Party")
    buyer = party(buyer_node)
    if buyer is not None:
        buyer["location"] = location(first(buyer_node, "cac:PostalAddress"))
        buyer["parent_names"] = [text(el) for el in located.findall(".//ext:ParentLocatedParty/cac:PartyName/cbc:Name", NS) if text(el)]
    if buyer is None or not buyer["identifiers"]:
        warnings.append("missing_buyer_identifier")
    project_node = first(folder, "cac:ProcurementProject")
    result = {"record_kind": "contract", "source_id": source_id, "updated": updated, "updated_raw": updated_raw,
              "folder_id": value(folder, "cbc:ContractFolderID"), "title": value(entry, "a:title"),
              "status": value(folder, "bext:ContractFolderStatusCode"),
              "procedure": value(folder, "cac:TenderingProcess/cbc:ProcedureCode"),
              "buyer": buyer, "project": project(project_node, warnings),
              "lots": [], "results": [], "warnings": warnings}
    if not result["folder_id"]:
        warnings.append("missing_folder_id")
    links = nodes(entry, "a:link")
    result["url"] = next((el.get("href") for el in links if el.get("rel", "alternate") == "alternate" and el.get("href")), None)
    for lot in nodes(folder, "cac:ProcurementProjectLot") + nodes(project_node, "cac:ProcurementProjectLot"):
        lot_project = first(lot, "cac:ProcurementProject")
        item = project(lot_project if lot_project is not None else lot, warnings)
        item["lot_id"] = value(lot, "cbc:ID")
        if not item["lot_id"]:
            warnings.append("missing_lot_id")
        result["lots"].append(item)
    for tr in nodes(folder, "cac:TenderResult"):
        received = value(tr, "cbc:ReceivedTenderQuantity")
        count = int(received) if received and received.isascii() and received.isdigit() and len(received) <= 9 else None
        if received is not None and count is None:
            warnings.append("invalid_tender_quantity")
        projects = []
        for award in nodes(tr, "cac:AwardedTenderedProject"):
            projects.append({"lot_id": value(award, "cbc:ProcurementProjectLotID") or value(tr, "cbc:ProcurementProjectLotID"),
                             "amounts": amounts(first(award, "cac:LegalMonetaryTotal"), AWARD, warnings)})
        result["results"].append({"result_code": value(tr, "cbc:ResultCode"),
            "award_date": value(tr, "cbc:AwardDate"), "received_tenders": count,
            "lot_id": value(tr, "cbc:ProcurementProjectLotID"),
            "winners": [party(w) for w in nodes(tr, "cac:WinningParty")],
            "awarded_projects": projects})
    # XML hash identifies this source version; exact archive/member/ordinal retained separately.
    result["version_sha256"] = hashlib.sha256(etree.tostring(entry, method="c14n")).hexdigest()
    return result

def parse_tombstone(node):
    source_id, raw = node.get("ref"), node.get("when")
    if not source_id or not raw or not timestamp(raw):
        raise ValueError("invalid Atom tombstone")
    return {"record_kind": "withdrawal", "source_id": source_id, "updated": timestamp(raw),
            "updated_raw": raw, "warnings": [], "version_sha256": hashlib.sha256(etree.tostring(node, method="c14n")).hexdigest()}

def read_atom(stream):
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)
    root = etree.parse(stream, parser)
    if root.docinfo.doctype:
        raise ValueError("DTD not allowed")
    if root.getroot().tag != f"{{{NS['a']}}}feed":
        raise ValueError("not an Atom feed")
    return root.getroot()
