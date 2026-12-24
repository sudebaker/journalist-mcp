"""Authenticated loopback smoke. Replaces only archive storage and unrelated sources."""

import json
import shutil
import sys
import tempfile
from pathlib import Path

from dossier_mcp_smoke import ROOT, SAMPLE, fixtures, server

STORAGE = """
from unittest.mock import MagicMock
from datetime import date
db = MagicMock()
db.cursor.return_value.__enter__.return_value.fetchone.side_effect = [(False,), (date(2025,12,31),)]
psycopg2.connect = MagicMock(return_value=db)

def lookup(db, args):
    assert args.province == "09" and args.start == date(2025,1,1)
    return dict(province=args.province, section="A", coverage="requested_days_accounted",
                days={"pending":0}, failed=[], truncated=False, outcome="name_candidate",
                results=[dict(cve="BORME-A-2025-999-09",notice=n,sha256="a"*64)
                         for n in ("901","902")])

def read_notice(db, cur, args):
    return dict(publication=date(2025,1,3), name="EJEMPLO SL", numero_anuncio=args.number,
                cve=args.cve, sha256=args.sha, xml="https://example.invalid/xml",
                pdf="https://example.invalid/pdf", acts=["Cambio de domicilio."])
"""


def main(binary):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "tools"
        fixtures(folder)
        for name in ("common", "borme_search"):
            shutil.copytree(ROOT / "tools" / name, folder / name, dirs_exist_ok=True)
        with (folder / "borme_search/local.py").open("a") as module:
            module.write(STORAGE)
        env = {
            "BORME_ARCHIVE": tmp,
            "BORME_DEFAULT_PROVINCE": "09",
            "BORME_READ_DSN": "fixture",
        }
        with server(binary, folder, "fixture", env) as call:
            args = {k: v for k, v in SAMPLE.items() if not k.startswith("borme_")}
            reply = call({"target": args["name"]}, "borme_search")
            rows = json.loads(reply["content"][0]["text"])["results"]
            assert len({row["id"] for row in rows}) == 2
            reply = call(args)
            result = json.loads(reply["content"][0]["text"])
            assert result == reply["structuredContent"]
            notices = [
                e
                for e in result["timeline_sample"]
                if e["type"] == "corporate_publication"
            ]
            assert [e["reference"]["numero_anuncio"] for e in notices] == ["901", "902"]
            assert all(e["identity_match"] == "name_candidate" for e in notices)
            print("OK: two separate nominal candidates without publication dates")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
