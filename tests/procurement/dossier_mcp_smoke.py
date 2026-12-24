"""Run manually with an isolated server binary. No real credentials or external sources."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time

import requests
import yaml

ROOT = Path(__file__).resolve().parents[2]
TOOL = "procurement_company_dossier"
SAMPLE = dict(identifier="B12345678", name="EJEMPLO SL", periods=["2025-01"],
              award_from="2025-01-01", award_to="2025-12-31",
              borme_from="2025-01-02", borme_to="2025-01-02",
              datasets=["placsp_minor"], execution_nuts="ES412")


def fixtures(folder):
    for name in ("procurement", TOOL):
        shutil.copytree(ROOT / "tools" / name, folder / name)
    for name in ("bdns_search", "borme_search", "procurement_supplier_profile"):
        path = folder / name
        path.mkdir()
        shutil.copy(ROOT / "tools" / name / "tool.yaml", path)
    from test_corporate_events import TRANSITION, notice
    ownership = ("Declaración de unipersonalidad. Socio único: EJEMPLO GRUPO SL. "
                 "Datos registrales. H BU 99992, I/A 1 (27.12.24).")
    cessation = ("Ceses/Dimisiones. Adm. Unico: EJEMPLO GRUPO SL. "
                 "Datos registrales. H BU 99993, I/A 3 (28.12.24).")
    correction = ("Fe de erratas: Texto. Nombramientos. Adm. Unico: EJEMPLO GRUPO SL. "
                  "Datos registrales. H BU 99993, I/A 3 (28.12.24).")
    sample = {"success": True, "structured_content": {"results": [
        notice(TRANSITION), notice(ownership, "90002"), notice(cessation, "90003"),
        notice(correction, "90004")]}}
    (folder / "borme_search/main.py").write_text(
        "import json, sys, time\n"
        "if json.load(sys.stdin)['arguments']['date_from'] == '2025-01-02': time.sleep(65)\n"
        f"print({json.dumps(sample)!r})")

    reference = dict(source_id="fixture:1", version_sha256="a"*64, award_date="2025-01-05",
                     result_index=1, lot_id=None, net_eur="15.00")
    for name, payload in [
        ("bdns_search", {"results": []}),
        ("procurement_supplier_profile", {"analysis_available": True, "missing_periods": [],
          "analysis_reference": {"reference_id": "fixture-ref"}, "metric": {"observations": [reference]}}),
    ]:
        reply = json.dumps({"success": True, "structured_content": payload})
        (folder / name / "main.py").write_text(f"print({reply!r})")


@contextmanager
def server(binary, tools, reader, archive_env=None):
    with tempfile.TemporaryDirectory() as tmp, requests.Session() as client:
        client.trust_env = False
        directory = Path(tmp)
        if tools is None:
            tools = directory / "tools"
            fixtures(tools)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        config = yaml.safe_load((ROOT / "configs/config.yaml").read_text())
        config["server"].update(host="127.0.0.1", port=port, base_url=url)
        config["execution"].update(working_dir=tmp, tools_dir=str(tools),
                                    environment={"PROCUREMENT_READ_DATABASE_URL": "${PROCUREMENT_READ_DATABASE_URL:-}"})
        path = directory / "config.yaml"
        path.write_text(yaml.safe_dump(config))
        shutil.copy(ROOT / "configs/toolsets.yaml", directory)
        key = secrets.token_hex(24)
        env = dict(PATH=os.environ["PATH"], HOME=tmp, MCP_API_KEY=key, MCP_TOOLSET="procurement-research",
                   PROCUREMENT_READ_DATABASE_URL=reader, PYTHONDONTWRITEBYTECODE="1")
        if archive_env:
            env.update(archive_env)
        process = subprocess.Popen([str(binary), "-config", str(path)], cwd=tmp, env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError("isolated server exited")
                try:
                    if client.get(url+"/health", timeout=1).ok:
                        break
                except requests.ConnectionError:
                    pass
                time.sleep(.05)
            else:
                raise RuntimeError("isolated server not ready")
            assert client.post(url+"/mcp", json={}, timeout=2).status_code == 401
            client.headers.update({"Authorization": "Bearer "+key, "Accept": "application/json, text/event-stream"})

            def rpc(method, params, request_id=1):
                body = dict(jsonrpc="2.0", method=method, params=params)
                if request_id is not None:
                    body["id"] = request_id
                r = client.post(url+"/mcp", json=body, timeout=29, allow_redirects=False)
                r.raise_for_status()
                if "Mcp-Session-Id" in r.headers:
                    client.headers["Mcp-Session-Id"] = r.headers["Mcp-Session-Id"]
                if request_id is None:
                    return
                data = next((line[5:] for line in r.text.splitlines() if line.startswith("data:")), r.text)
                return json.loads(data)["result"]

            rpc("initialize", dict(protocolVersion="2025-03-26", capabilities={},
                                   clientInfo=dict(name="dossier-smoke", version="1")))
            rpc("notifications/initialized", {}, None)
            listed = {t["name"]: t for t in rpc("tools/list", {}, 2)["tools"]}
            assert listed[TOOL]["inputSchema"]["properties"]["periods"]["type"] == "array"
            assert "journalist_investigate" not in listed
            print("tools/list", len(listed), TOOL)
            yield lambda args, name=TOOL: rpc("tools/call", dict(name=name, arguments=args), 3)
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    with server(Path(sys.argv[1]).resolve(), None, "fixture-only") as call:
        invalid = call(dict(SAMPLE, borme_to="2025-01-05"))
        assert invalid["isError"] and "INVALID_ARGUMENTS" in invalid["content"][0]["text"]
        reply = call(dict(SAMPLE, borme_from="2025-01-03", borme_to="2025-01-03", limit=4))
        result = reply["structuredContent"]
        assert json.loads(reply["content"][0]["text"]) == result
        publication = next(e for e in result["timeline_sample"] if e["type"] == "corporate_publication")
        details = publication["corporate_events"]
        assert publication["reference"]["numero_anuncio"] == "90001"
        assert details["current_status"] == "unverified"
        assert details["publication_date"] == "2025-01-03"
        assert details["events"][0]["registry"]["registration_date"] == "2024-12-27"
        assert [e["kind"] for e in details["events"]] == ["cessation", "appointment"]
        projection = result["documented_relations"]
        assert projection["current_status"] == "unverified"
        first, second = projection["items"]
        assert [first["kind"], second["kind"]] == ["sole_shareholder_declaration", "cessation"]
        assert first["object"]["published_name"] == second["object"]["published_name"]
        assert first["subject"]["registry"]["sheet"] != second["subject"]["registry"]["sheet"]
        for edge in (first, second):
            assert edge["object"]["identity"] == "unresolved" and "identifier" not in edge["object"]
            assert edge["subject"]["match_to_query"] == "name_candidate"
            parent = result["timeline_sample"][int(edge["evidence"].split("/")[-1])]
            assert parent["reference"]["numero_anuncio"] == edge["notice"]
            assert parent["corporate_events"]["events"][edge["event_index"]]["kind"] == edge["kind"]
        print("MCP separate registry mentions, correction excluded")
        started = time.monotonic()
        reply = call(SAMPLE)
        elapsed = time.monotonic() - started
        result = reply["structuredContent"]
        assert json.loads(reply["content"][0]["text"]) == result
        assert elapsed < 26 and result["status"] == "partial"
        contract, grants, acts = result["sources"]
        assert contract["data"]["analysis_reference"]["reference_id"] == "fixture-ref"
        assert result["timeline_sample"][0]["evidence_replay"]["arguments"]["version_sha256"] == "a"*64
        assert grants["status"] == "observed" and grants["data"]["results"] == []
        assert acts["status"] == "unavailable" and acts["error_code"] == "timeout" and acts["data"] is None
        print("MCP partial, contract preserved, BORME timeout", round(elapsed, 2))
