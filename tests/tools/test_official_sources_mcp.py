"""Loopback smoke with a fresh Go server, no user configuration or credentials."""
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import time

import requests
import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_catalog_mcp(tmp_path):
    run_server(tmp_path)


def run_server(tmp_path, archive=None, agreements=None, verify=None, invente=None, local=None, bdgel=None, audits=None, ocex=None, appeals=None, *, all_cuts=True):
    binary = tmp_path / "server"
    subprocess.run(["go", "build", "-o", str(binary), "./cmd/server"], cwd=ROOT, check=True)
    shutil.copy(ROOT / "configs/toolsets.yaml", tmp_path)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}/mcp"
    config = {"server": {"host": "127.0.0.1", "port": port, "name": "catalog-test",
                         "rate_limit_rps": 50, "rate_limit_burst": 100},
              "execution": {"working_dir": str(tmp_path), "tools_dir": str(ROOT / "tools"),
                            "tools_discovery": "manifest", "max_concurrency": 2}}
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(config))
    key = secrets.token_hex(24)
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp_path), MCP_API_KEY=key,
               MCP_UPLOAD_API_KEY=secrets.token_hex(24),
               MCP_TOOLSET="procurement-research,advertising-research,official-catalog")
    if archive:
        env.update(BUDGET_ARCHIVE=str(archive), MCP_TOOLSET=env["MCP_TOOLSET"] + ",budget-research")
    if appeals:
        env.update(APPEALS_ARCHIVE=str(appeals), MCP_TOOLSET=env["MCP_TOOLSET"] + ",procurement-appeals")
    if ocex:
        env.update(OCEX_ARCHIVE=str(ocex))
        if not audits:
            env.update(MCP_TOOLSET=env["MCP_TOOLSET"] + ",audit-research")
    if audits:
        env.update(AUDIT_REPORTS_ARCHIVE=str(audits), MCP_TOOLSET=env["MCP_TOOLSET"] + ",audit-research")
    if bdgel:
        env.update(BDGEL_ARCHIVE=str(bdgel))
    if local:
        env.update(LOCAL_ACCOUNTS_ARCHIVE=str(local), MCP_TOOLSET=env["MCP_TOOLSET"] + ",local-accounts")
    if invente:
        env.update(INVENTE_ARCHIVE=str(invente), MCP_TOOLSET=env["MCP_TOOLSET"] + ",entity-research")
    if agreements:
        env.update(AGREEMENTS_ARCHIVE=str(agreements), MCP_TOOLSET=env["MCP_TOOLSET"] + ",agreement-research")
    proc = subprocess.Popen([str(binary), "-config", str(path)], cwd=tmp_path, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with requests.Session() as http:
            http.trust_env = False
            for _ in range(100):
                assert proc.poll() is None
                try:
                    response = http.post(url, json={}, timeout=2)
                    assert response.status_code == 401
                    break
                except requests.ConnectionError:
                    time.sleep(.05)
            else:
                raise TimeoutError("MCP startup")
            http.headers.update({"Authorization": "Bearer " + key,
                                 "Accept": "application/json, text/event-stream"})

            def rpc(method, params, number=None):
                msg = dict(jsonrpc="2.0", method=method, params=params)
                if number is not None:
                    msg["id"] = number
                res = http.post(url, json=msg, timeout=12)
                res.raise_for_status()
                if "Mcp-Session-Id" in res.headers:
                    http.headers["Mcp-Session-Id"] = res.headers["Mcp-Session-Id"]
                if number is not None:
                    body = res.text
                    if body.startswith("event:") or body.startswith("data:"):
                        body = next(x[5:] for x in body.splitlines() if x.startswith("data:"))
                    message = json.loads(body)
                    if method == "tools/call" and "error" in message:
                        return {"rpc_error": message["error"]["code"]}
                    return message["result"]

            init = rpc("initialize", dict(protocolVersion="2025-03-26", capabilities={},
                                          clientInfo=dict(name="smoke", version="1")), 1)
            http.headers["MCP-Protocol-Version"] = init["protocolVersion"]
            rpc("notifications/initialized", {})
            tools = {t["name"] for t in rpc("tools/list", {}, 2)["tools"]}
            sets = yaml.safe_load((tmp_path / "toolsets.yaml").read_text())["toolsets"]
            old = set(sets["procurement-research"]["tools"] + sets["advertising-research"]["tools"])
            expected = old | {"official_sources"}
            if archive:
                expected.add("budget_execution")
            if appeals:
                expected.add("procurement_appeals")
            if audits or ocex:
                expected.add("audit_reports")
            if local:
                expected.add("local_accounts")
            if invente:
                expected.add("public_entities")
            if agreements:
                expected.add("administrative_agreements")
            assert len(old) == 15 and tools == expected

            def query(number, **args):
                out = rpc("tools/call", dict(name="official_sources", arguments=args), number)
                assert not out.get("isError"), out.get("content")
                return json.loads(out["content"][0]["text"])

            nav = query(3, territory="Navarra", measure="pagos", period="2026")
            assert nav["results"][0]["format"] == "CSV"
            cat = query(4, territory="Cataluña", topic="convenios", period="1982")
            assert cat["results"][0]["format"] == "JSON"
            assert not query(5, measure="convenios colectivos")["results"]
            page = query(6, topic="convenios", limit=1)
            assert page["next_offset"] == 1
            assert query(7, topic="convenios", offset=1, limit=1)["results"] != page["results"]
            assert "documentary" not in nav
            page = query(8, territory="Navarra", measure="pagos", period="2026", include_documents=True)
            assert page.pop("documentary")["items"][0]["role"] == "catalog_entry"
            assert page == nav
            if verify:
                verify(rpc)
            if archive and all_cuts:
                releases = yaml.safe_load((ROOT / "tools/budget_execution/releases.yaml").read_text())
                for i, release in enumerate(releases, 8):
                    args = {k: release[k] for k in ("territory", "period")}
                    out = rpc("tools/call", dict(name="budget_execution", arguments=args), i)
                    r = json.loads(out["content"][0]["text"])
                    assert r["status"] == "available" and r["scope"] == args
                    assert r["sha256"] == release["sha256"] and r["url"] == release["url"]
                    assert r["unit"] == "miles de EUR"
                    if release["source"] == "hacienda.cimca":
                        assert r["cells"]["pagos"] == "H23" and r["cells"]["obligaciones"] == "G23"
                    print(args, r["sheet"], r["cells"]["obligaciones"], r["values"]["obligaciones"],
                          r["cells"]["pagos"], r["values"]["pagos"])
                args = dict(territory="Estado", period="2024-01")
                out = rpc("tools/call", dict(name="budget_execution", arguments=args), len(releases) + 8)
                assert json.loads(out["content"][0]["text"])["status"] == "outside_reviewed_scope"
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_agreement_mcp(tmp_path):
    import sqlite3
    import sys

    sys.path.insert(0, str(ROOT / "tools"))
    from administrative_agreements.ingest import admit
    from administrative_agreements.source import NUMBER, TOTAL

    archive = tmp_path / "synthetic.db"
    number = "2024/12/1234"
    raw = json.dumps([{NUMBER: number, "codi_secci": "12", "secci": "Ejemplo institucional",
                       "t_tol_conveni": "Prueba de documento", "data_signatura": "2023-02-01",
                       ":id": "test", ":version": "v1", ":updated_at": "2025-02-01T10:00:00Z",
                       TOTAL: "120.50"}]).encode()
    db = sqlite3.connect(archive)
    try:
        admit(db, number, fetch=lambda _: raw)
    finally:
        db.close()

    def verify(rpc):
        def ask(i, **filters):
            out = rpc("tools/call", dict(name="administrative_agreements", arguments=filters), i)
            assert not out.get("isError")
            return json.loads(out["content"][0]["text"])

        record = ask(100, number=number)["results"][0]
        docs = ask(103, number=number, include_documents=True)["documentary"]["items"]
        assert docs[0]["version"] == record["sha256"] and docs[1]["version"] is None
        assert record["planned_eur"]["reported_total"] == "120.50"
        assert record["planned_eur"]["sum_minus_total"] is None
        assert ask(101, year=2024)["status"] == "not_in_sample"
        assert ask(102, year=2023)["local_matches"] == 1

    run_server(tmp_path, agreements=archive, verify=verify)


def test_invente_mcp(tmp_path):
    import sqlite3
    from contextlib import closing
    from tests.common.test_invente import admit, fixture

    archive = tmp_path / "inventory"
    code = "INV00000001"
    with closing(sqlite3.connect(archive)) as db:
        admit(db, code, fixture(code, dir3="U00000001"))

    def verify(rpc):
        for i, args in enumerate([{"code": code}, {"dir3": "U00000001"}, {"name": "Ficticia"}], 100):
            out = rpc("tools/call", dict(name="public_entities", arguments=args), i)
            assert not out.get("isError")
            r = json.loads(out["content"][0]["text"])
            assert r["results"][0]["code"] == code and r["status"] == "partial"
            assert (r["match"] == "name_candidate") == ("name" in args)
    run_server(tmp_path, invente=archive, verify=verify)


def test_local_accounts_mcp(tmp_path):
    from tests.common.test_local_accounts import archive

    path = tmp_path / "accounts"
    archive(path)

    def verify(rpc):
        args = dict(year="2024", code="01001AA000", chapter="2", include_documents=True)
        out = rpc("tools/call", dict(name="local_accounts", arguments=args), 100)
        assert not out.get("isError")
        page = json.loads(out["content"][0]["text"])
        ref = page["documentary"]["items"][0]
        assert ref["version"] == page["reference"]["sha256"] != ref["locator"]["member_sha256"]
        record = page["results"][0]
        assert record["chapters"]["2"]["final_appropriation"] == "300.01"

    run_server(tmp_path, local=path, verify=verify)


def test_audit_reports_mcp(tmp_path):
    from contextlib import closing
    import sqlite3
    from tests.common.test_audit_reports import fixture, ingest, ID

    path = tmp_path / "audit"
    with closing(sqlite3.connect(path)) as db:
        ingest(db, fixture())

    def verify(rpc):
        args = dict(cve=ID, term="inventario", include_documents=True)
        out = rpc("tools/call", dict(name="audit_reports", arguments=args), 100)
        assert not out.get("isError")
        r = json.loads(out["content"][0]["text"])
        assert r["results"][0]["resolution"]["matches"] == 1
        report, card, resolution = r["documentary"]["items"]
        hashes = r["results"][0]["hashes"]
        assert report["version"] == hashes["report"] != card["version"]
        assert card["version"] == hashes["card"] and not card["digest"]["applies_to_get"]
        assert resolution["version"] == hashes["resolution"] and resolution["format"] == "XML"

    run_server(tmp_path, audits=path, verify=verify)
