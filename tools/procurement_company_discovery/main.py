"""Research-only MCP entry point."""
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from procurement.discovery import discover, parse, RecoverableQueryError


def respond(request):
    deadline = time.monotonic() + 23
    try:
        args = parse(request.get("arguments"))
        dsn = os.environ.get("PROCUREMENT_READ_DATABASE_URL")
        if not dsn:
            return {"success": False, "error": {"code": "NOT_CONFIGURED", "message": "Reader required"}}
        import psycopg2
        conn = psycopg2.connect(dsn, connect_timeout=3, options="-c default_transaction_read_only=on")
        try:
            data = discover(conn, args, deadline)
        finally:
            conn.close()
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        if len(text.encode()) > 128000:
            raise RecoverableQueryError("reduce page limit or dataset selection")
        return dict(success=True, structured_content=data, content=[dict(type="text", text=text)])
    except RecoverableQueryError as exc:
        return dict(success=False, error=dict(code="INVALID_ARGUMENTS", message=str(exc)))
    except Exception:
        return dict(success=False, error=dict(code="QUERY_FAILED", message="Discovery unavailable"))


if __name__ == "__main__":
    request = json.load(sys.stdin)
    print(json.dumps(dict(respond(request), request_id=request.get("request_id", ""))))
