"""Conservative versioned catalogue mapping; no fuzzy identity merges."""
import re
import unicodedata
from collections import defaultdict

def normalized(text):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFKD", str(text or "")).encode("ascii","ignore").decode().lower()).split())

ALIASES = {
    "platform_id": ("id plataforma", "id placsp", "id oc plataforma", "id oc en placsp", "id oc", "identificador plataforma", "id organo contratacion", "id plataforma de contratacion"),
    "name": ("nombre oc", "nombre organo contratacion", "nombre organo de contratacion", "organo de contratacion", "organo contratacion", "nombre"),
    "sector": ("ubicacion sector publico", "ubicacion del sector publico", "tipo administracion"),
    "parent_1": ("dependencia primer nivel", "dependencia primer nivel organico", "dependencia 1 nivel"),
    "parent_2": ("dependencia segundo nivel", "dependencia segundo nivel organico", "dependencia 2 nivel"),
    "nif": ("nif", "nif oc", "nif organo contratacion"),
    "dir3": ("dir3", "codigo dir3"),
    "postal": ("codigo postal", "cod postal", "cp"),
    "active": ("activo inactivo", "activo", "estado", "activo o inactivo"),
}

def header_map(row):
    mapping = {}
    for i, v in enumerate(row):
        for key, aliases in ALIASES.items():
            if normalized(v) in aliases:
                if key in mapping:
                    return {}
                mapping[key] = i
    return mapping if {"platform_id","name"} <= mapping.keys() else {}

def cell(row, mapping, key):
    idx = mapping.get(key)
    val = row[idx] if idx is not None and idx < len(row) else None
    if val is None or isinstance(val, bool):
        return None
    return str(val).strip() or None

def postal(value):
    # Excel may store a leading-zero Spanish postal code as a number.
    return value.zfill(5) if value and re.fullmatch(r"[0-9]{4,5}", value) else None

def buyer_row(row, mapping):
    data = {key: cell(row,mapping,key) for key in ALIASES}
    data["postal"] = postal(data["postal"])
    data["dir3"] = data["dir3"].upper() if data["dir3"] else None
    data["nif"] = data["nif"].upper() if data["nif"] else None
    return data

def burgos(data):
    return (any(re.search(r"^burgos(?:\s|$)", normalized(data.get(key))) for key in ("parent_2",))
            or (data.get("postal") or "").startswith("09"))

class BuyerIndex:
    def __init__(self, rows):
        self.by_id = defaultdict(list)
        self.by_dir3 = defaultdict(list)
        self.by_nif = defaultdict(list)
        for row in rows:
            data = row.get("buyer_catalog")
            if not data or not data["platform_id"]:
                continue
            for key, index in (("platform_id",self.by_id),("dir3",self.by_dir3),("nif",self.by_nif)):
                if data[key]:
                    if data not in index[data[key]]:
                        index[data[key]].append(data)
    def candidates(self, buyer, dataset):
        """ID_OC_PLAT from aggregated channels is not globally scoped. NIF isn't an organ ID."""
        indexes = {"DIR3": self.by_dir3}
        if dataset in ("placsp_profiles","placsp_minor"):
            indexes["ID_OC_PLAT"] = self.by_id
        matched = []
        for ident in (buyer or {}).get("identifiers", []):
            index = indexes.get((ident.get("scheme") or "").upper())
            if index is None:
                continue
            val = ident["value"].strip()
            if index is self.by_dir3:
                val = val.upper()
            hits = index.get(val, [])
            if len(hits) == 1:
                matched.append(hits[0])
            elif len(hits) > 1:
                return None
        if matched and all(r == matched[0] for r in matched):
            return matched[0]
        return None
