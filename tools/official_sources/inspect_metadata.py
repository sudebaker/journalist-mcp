"""One fixed metadata endpoint per operator invocation. Never runs inside MCP."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from time import monotonic
from urllib.parse import urlsplit

import requests
import yaml

from common.user_agent import new_user_agent
from .main import REGISTRY

CKAN = {
    "datosabiertos.navarra.es": "",
    "datos.canarias.es": "/catalogos/general",
    "dadesobertes.gva.es": "",
}
SOCRATA = {"analisi.transparenciacatalunya.cat"}
MAX_BYTES = 512 * 1024


def endpoint(row):
    host = urlsplit(row["url"]).hostname
    dataset = row["dataset"]
    if row["adapter"] == "ckan" and host in CKAN and re.fullmatch(r"[a-z0-9_-]+", dataset):
        return f"https://{host}{CKAN[host]}/api/3/action/package_show?id={dataset}"
    if row["adapter"] == "socrata" and host in SOCRATA and re.fullmatch(r"[a-z0-9]{4}-[a-z0-9]{4}", dataset):
        return f"https://{host}/api/views/{dataset}.json"
    raise ValueError("Origen no habilitado")


def ckan(row, payload):
    data = payload["result"]
    if payload["success"] is not True or data["name"] != row["dataset"] or data["state"] != "active":
        raise ValueError("Conjunto no disponible")
    resource, = [r for r in data["resources"] if r["id"] == row["resource"]]
    if resource["url"] != row["url"] or resource["format"].upper() != row["format"]:
        raise ValueError("Distribución modificada")
    return data["metadata_modified"], data["license_id"]


def socrata(row, payload):
    if payload["id"] != row["dataset"] or not payload["columns"]:
        raise ValueError("Vista sin identificar")
    return str(payload["rowsUpdatedAt"]), payload["licenseId"]


def check(row, session):
    url = endpoint(row)
    start = monotonic()
    with session.get(url, timeout=(3, 5), allow_redirects=False, stream=True) as response:
        if response.status_code != 200:
            raise ValueError("Respuesta no válida")
        body = bytearray()
        for block in response.iter_content(16384):
            if len(body) + len(block) > MAX_BYTES or monotonic() - start > 10:
                raise ValueError("Límite de metadatos")
            body.extend(block)
    parse = {"ckan": ckan, "socrata": socrata}[row["adapter"]]
    version, license_id = parse(row, json.loads(body))
    same = (version, license_id) == (row["metadata_version"], row["license"])
    return {"status": "metadata_match" if same else "review_required",
            "metadata_sha256": sha256(body).hexdigest(), "endpoint": url}


def main():
    rows = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["entries"]
    enabled = {r["id"]: r for r in rows if r.get("adapter")}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("id", choices=sorted(enabled))
    row = enabled[parser.parse_args().id]
    with requests.Session() as session:
        session.trust_env = False
        session.headers.update({"User-Agent": new_user_agent(), "Accept": "application/json"})
        try:
            result = check(row, session)
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
            result = {"status": "unverified"}
    print(json.dumps({**result, "id": row["id"], "observed_at": datetime.now(timezone.utc).isoformat(),
                      "catalog_status": row["status"], "accepted_metadata_version": row["metadata_version"]}))
    return int(result["status"] != "metadata_match")


if __name__ == "__main__":
    raise SystemExit(main())
