"""One timer invocation, one source. No resident worker and no default delivery target."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

import requests

from maintenance import can_apply, encoded, evaluate, read_file, require, sha256, store, validate

MAX_PENDING = 256
MAX_STATE = 12 << 20


@contextmanager
def lock(path, wait=False):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        yield
    finally:
        os.close(fd)


def validate_policy(config):
    require(set(config) == {"job", "interval_minutes", "deadline_minutes", "apply"})
    validate(config["job"])
    interval, deadline = config["interval_minutes"], config["deadline_minutes"]
    require(type(interval) is int and type(deadline) is int and 5 <= interval < deadline <= 44640)
    require(type(config["apply"]) is bool and (not config["apply"] or can_apply(config["job"])))


@contextmanager
def transaction(root, signature):
    path = root / "schedule.json"
    with lock(root / "state.lock", wait=True):
        state = (json.loads(read_file(path, MAX_STATE)) if os.path.lexists(path)
                 else dict(signature=signature, operator={}, queue=[], sequence=0, overdue=False))
        require(state["signature"] == signature)
        before = encoded(state)
        yield state
        data = encoded(state)
        if data != before:
            require(len(data) <= MAX_STATE)
            store(path, data)
            fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)


def enqueue(state, source, now, events):
    if not events:
        return
    require(len(state["queue"]) < MAX_PENDING)
    # Do not forward the job, source responses, exception messages or personal identifiers.
    safe = []
    for event in events:
        item = {key: event[key] for key in ("code", "event", "day", "period", "cve",
                                            "sha256", "previous_sha256") if key in event}
        safe.append(item)
    state["sequence"] += 1
    body = dict(job=state["signature"], sequence=state["sequence"], source=source,
                at=now.isoformat(), events=safe)
    body["id"] = sha256(encoded(body)).hexdigest()
    state["queue"].append(body)


def late(config, state, now):
    stamp = state["operator"].get("checked_at")
    return not stamp or now - datetime.fromisoformat(stamp) >= timedelta(minutes=config["deadline_minutes"])


def watch(config, state, now):
    missed = late(config, state, now)
    if missed != state["overdue"] and len(state["queue"]) < MAX_PENDING:
        enqueue(state, config["job"]["source"], now,
                [dict(code="missed_run", event="opened" if missed else "resolved")])
        state["overdue"] = missed
    return missed


def tick(config, root, signature, now):
    with lock(root / "worker.lock"):
        with transaction(root, signature) as state:
            previous = state["operator"]
            stamp = previous.get("checked_at")
            due = not stamp or now - datetime.fromisoformat(stamp) >= timedelta(minutes=config["interval_minutes"])
            if not due or len(state["queue"]) >= MAX_PENDING - 2:
                return dict(status="not_due" if not due else "queue_full",
                            pending=len(state["queue"]), alerts=previous.get("alerts", {}))
            if stamp:
                watch(config, state, now)
        # Do not hold the state lock during network or database work. The
        # independent notifier can report a missed deadline while this runs.
        current, report = evaluate(config["job"], previous, config["apply"], now)
        with transaction(root, signature) as state:
            state["operator"] = current
            enqueue(state, config["job"]["source"], now, report["events"])
            watch(config, state, now)
            return dict(status="ran", pending=len(state["queue"]), report=report)


def deliver(body):
    target = os.environ["MAINTENANCE_WEBHOOK"]
    url = urlsplit(target)
    require(url.hostname and not (url.username or url.password or url.fragment or url.query))
    require(url.scheme == "https" or (url.scheme == "http" and url.hostname in ("127.0.0.1", "::1")))
    headers = {"Content-Type": "application/json", "Idempotency-Key": body["id"]}
    token = os.environ.get("MAINTENANCE_WEBHOOK_TOKEN")
    if token:
        require(re.fullmatch(r"[!-~]{1,2048}", token))
        headers["Authorization"] = "Bearer " + token
    with requests.Session() as session:
        session.trust_env = False
        with session.post(target, data=encoded(body), headers=headers, allow_redirects=False,
                          stream=True, timeout=(3, 8)) as response:
            require(200 <= response.status_code < 300)


def notify(config, root, signature, now, channel):
    with lock(root / "notify.lock"):
        with transaction(root, signature) as state:
            overdue = watch(config, state, now)
            batch = state["queue"][:8]
            retry = state.get("retry_at")
        sent = 0
        if channel and (not retry or now >= datetime.fromisoformat(retry)):
            for body in batch:
                try:
                    if channel == "stdout":
                        print(json.dumps(body), flush=True)
                    else:
                        deliver(body)
                except (KeyError, OSError, ValueError, requests.RequestException):
                    with transaction(root, signature) as state:
                        failures = min(7, state.get("failures", 0) + 1)
                        state.update(failures=failures, retry_at=(
                            now + timedelta(minutes=min(60, 2 ** (failures-1)))).isoformat())
                    break
                with transaction(root, signature) as state:
                    require(state["queue"][0]["id"] == body["id"])
                    state["queue"].pop(0)
                    state.pop("retry_at", None)
                    state.pop("failures", None)
                sent += 1
        with transaction(root, signature) as state:
            return dict(status="delivery_failed" if state.get("failures") else "checked",
                        pending=len(state["queue"]), sent=sent, overdue=overdue,
                        retry_at=state.get("retry_at"), alerts=state["operator"].get("alerts", {}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("tick", "notify", "status"))
    parser.add_argument("config", type=Path)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--channel", choices=("stdout", "webhook"))
    args = parser.parse_args()
    require(not args.channel or args.action == "notify")
    config = json.loads(read_file(args.config, 16384))
    validate_policy(config)
    root = args.state_dir
    require(root.is_absolute() and root.is_dir() and not root.is_symlink()
            and root.stat().st_uid == os.getuid() and not root.stat().st_mode & 0o077
            and not os.path.lexists(root / "state.json"))
    signature = sha256(encoded(config)).hexdigest()
    now = datetime.now(timezone.utc)
    if args.action == "tick":
        out = tick(config, root, signature, now)
    elif args.action == "notify":
        out = notify(config, root, signature, now, args.channel)
    else:
        path = root / "schedule.json"
        state = json.loads(read_file(path, MAX_STATE)) if os.path.lexists(path) else None
        require(not state or state["signature"] == signature)
        op = state["operator"] if state else {}
        out = dict(status="configured" if state else "never_run", alerts=op.get("alerts", {}),
                   checked_at=op.get("checked_at"), last_audit=op.get("last_audit"),
                   pending=len(state["queue"]) if state else 0,
                   retry_at=state.get("retry_at") if state else None,
                   overdue=late(config, state, now) if state else True)
    print(json.dumps(dict(out, job=signature, source=config["job"]["source"])))
    alerts = out.get("report", out).get("alerts", {})
    if out["status"] in ("delivery_failed", "queue_full") or "unavailable" in alerts or out.get("retry_at"):
        return 2
    return int(bool(alerts or out.get("overdue") or out.get("pending")))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BlockingIOError:
        print('{"error":"already_running"}', file=sys.stderr)
        sys.exit(2)
    except Exception:
        print('{"error":"check_policy_state_or_permissions"}', file=sys.stderr)
        sys.exit(2)
