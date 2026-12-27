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
                    return json.loads(body)["result"]

            init = rpc("initialize", dict(protocolVersion="2025-03-26", capabilities={},
                                          clientInfo=dict(name="smoke", version="1")), 1)
            http.headers["MCP-Protocol-Version"] = init["protocolVersion"]
            rpc("notifications/initialized", {})
            tools = {t["name"] for t in rpc("tools/list", {}, 2)["tools"]}
            sets = yaml.safe_load((tmp_path / "toolsets.yaml").read_text())["toolsets"]
            old = set(sets["procurement-research"]["tools"] + sets["advertising-research"]["tools"])
            assert len(old) == 15 and tools == old | {"official_sources"}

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
    finally:
        proc.terminate()
        proc.wait(timeout=10)
