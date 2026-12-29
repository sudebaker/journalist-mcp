"""Loopback only. No acquisition, original documents or credentials in the output."""
import json
import os
from pathlib import Path

import pytest

from tests.tools.test_official_sources_mcp import run_server

# Archive argument, environment variable, positive control, negative control, expected gap.
CASES = {
    "budget_execution": ("archive", "BUDGET_ARCHIVE", dict(territory="Galicia", period="2026-10"),
                         dict(territory="Galicia", period="1999-01"), "outside_reviewed_scope"),
    "administrative_agreements": ("agreements", "AGREEMENTS_ARCHIVE", dict(year=2025, limit=1),
                                  dict(year=1901), "not_in_sample"),
    "public_entities": ("invente", "INVENTE_ARCHIVE", dict(code="INV00002993"),
                        dict(code="INV99999999"), "not_in_sample"),
    "local_accounts": ("local", "LOCAL_ACCOUNTS_ARCHIVE", dict(year="2024", code="09059AA000", chapter="2"),
                       dict(year="2024", code="99999AA999"), "not_in_inventory"),
    "audit_reports": ("audits", "AUDIT_REPORTS_ARCHIVE", dict(number="1607"),
                      dict(number="999999"), "not_in_sample"),
    "procurement_appeals": ("appeals", "APPEALS_ARCHIVE", dict(tribunal="tacgal", resolution="33/2025"),
                            dict(tribunal="tacgal", resolution="9999/2025"), "not_in_sample"),
}


def matrix(mode):
    def verify(rpc):
        tools = rpc("tools/list", {}, 200)["tools"]
        supported = {t["name"] for t in tools if
                     t["inputSchema"].get("properties", {}).get("include_documents", {}).get("type") == "boolean"}
        assert supported == {"official_sources"} | (set() if mode == "restricted" else set(CASES))
        seq = 200

        def ask(name, args):
            nonlocal seq
            seq += 1
            reply = rpc("tools/call", dict(name=name, arguments=dict(args, include_documents=True)), seq)
            if mode == "restricted":
                assert reply.get("isError") or reply.get("rpc_error") in (-32602, -32601)
                return
            assert not reply.get("isError") and "rpc_error" not in reply
            page = json.loads(reply["content"][0]["text"])
            doc = page["documentary"]
            assert doc["schema"] == "journalist.documents.v1" and doc["tool"] == name
            assert doc["coverage"] == page["status"] and doc["next_offset"] == page.get("next_offset")
            return doc

        for name, (_, _, positive, negative, gap) in CASES.items():
            first = ask(name, positive)
            if mode == "restricted":
                continue
            if mode == "missing":
                assert first["coverage"] == "unavailable"
                assert all(d["state"] == "manifest_only" for d in first["items"])
                continue
            assert first["coverage"] in ("partial", "available")
            assert any(d["state"] == "snapshot" and d["version"] for d in first["items"])
            assert ask(name, negative)["coverage"] == gap
            if name == "administrative_agreements":
                assert first["next_offset"] == 1
                second = ask(name, dict(positive, offset=first["next_offset"]))
                assert second["items"] and {x["id"] for x in first["items"]}.isdisjoint(
                    x["id"] for x in second["items"])
            print(name, first["coverage"], gap, len(first["items"]))
    return verify


def test_restricted(tmp_path):
    run_server(tmp_path, verify=matrix("restricted"))


def test_missing(tmp_path):
    run_server(tmp_path, **{c[0]: tmp_path/"missing.db" for c in CASES.values()},
               verify=matrix("missing"), all_cuts=False)


@pytest.mark.skipif(os.getenv("CHECK_DOCUMENT_ARCHIVES") != "1", reason="requires selected read-only archives")
def test_local_documents(tmp_path):
    paths = {c[0]: Path(os.environ[c[1]]).resolve(strict=True) for c in CASES.values()}
    run_server(tmp_path, **paths, verify=matrix("loaded"), all_cuts=False)
