"""One bounded operator job. No network on plan/check, no MCP registration."""
import argparse
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import fcntl
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zoneinfo import ZoneInfo

from procurement.bidder_pdf import read_file


def require(condition):
    if not condition:
        raise ValueError("invalid job or state")


def encoded(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False).encode()


def store(path, body):
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with tmp:
            tmp.write(body)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def run_borme(job, first, last, apply, previous):
    import psycopg2
    from borme_search import archive

    province = job["province"]
    archive.check_province(province)
    args = argparse.Namespace(action="plan", province=province, start=first, end=last, max_days=366)

    def plan():
        with closing(psycopg2.connect(os.environ["BORME_READ_DSN"], connect_timeout=5,
                                      options="-c statement_timeout=15000")) as db:
            db.set_session(readonly=True, isolation_level="REPEATABLE READ")
            with db:
                return archive.lookup(db, args)

    result = plan()
    work = [str(item["day"]) for item in result["selected"]]
    info = dict(date_basis="publication", start=str(first), end=str(last), province=province)
    if work:
        # Round robin so a failing publication cannot starve the rest.
        cursor = previous.get("cursor", "")
        selected = next((day for day in work if day > cursor), work[0])
        info["next_day"] = selected
        if apply:
            cmd = [sys.executable, "-m", "borme_search.archive", "update",
                   province, selected, selected, "--max-days", "1"]
            if job.get("offline"):
                cmd.append("--offline")
            done = subprocess.run(cmd, capture_output=True, timeout=300)
            if done.returncode not in (0, 2, 3):
                raise RuntimeError("update unavailable")
            response = json.loads(done.stdout)
            info.update(attempted=selected, requests=response["requests"],
                        processed=response["processed"])
            info.pop("next_day")
            result = plan()
    info.update(days=result["days"], coverage=result["coverage"])
    alerts = {k: result["days"][k] for k in ("pending", "failed") if result["days"].get(k)}
    return info, alerts


def packages(job, first, last, folder, now):
    from procurement.inventory import inventory

    rows = inventory([job["source"]], first, last, folder, False)["datasets"][0]["packages"]
    alerts, items = {}, []
    removals = {(r["period"], r["sha256"]): r["decision_sha256"]
                for r in job.get("historical_removals", [])}
    for row in rows:
        period = row["period"]
        issues = []
        if row["state"] != "processed":
            issues.append(row["state"])
        elif row["archive"] != "verified":
            issues.append("archive_" + row["archive"])
        else:
            if row["replay"] == "parse":
                issues.append("replay_due")
            stamp = row["last_verified_at"]
            if row["last_attempt"] == "failed":
                issues.append("refresh_failed")
            elif not stamp or row["remote_validation"] != "known_at_date":
                issues.append("freshness_unknown")
            elif now - datetime.fromisoformat(stamp) >= timedelta(hours=job["max_age_hours"]):
                issues.append("refresh_due")
        history = []
        for original in row.get("historical_archives", []):
            item = dict(original)
            decision = removals.get((period, item["sha256"]))
            if decision:
                item["decision_sha256"] = decision
                if item["archive"] == "missing":
                    item["archive"] = "declared_removed"
                else:
                    issues.append("historical_removal_mismatch")
            if item["archive"] not in ("verified", "declared_removed"):
                issues.append("historical_" + item["archive"])
            history.append(item)
        for issue in issues:
            alerts[issue] = alerts.get(issue, 0) + 1
        items.append(dict(period=period, issues=issues, sha256=row["sha256"], historical_archives=history,
                          verified_at=row["last_verified_at"], refresh=row["refresh"],
                          replay=row["replay"]))
    return dict(date_basis="publication_update", packages=items), alerts


def register(job, folder, apply, previous, now):
    from procurement import rpc_cat as rpc

    key = job["source_id"]
    pin = previous.get("accepted", job["base_sha256"])
    require(isinstance(pin, str) and len(pin) == 64 and set(pin) <= set("0123456789abcdef"))
    body = read_file(folder / pin, rpc.MAX_FILE)
    require(sha256(body).hexdigest() == pin)
    records = json.loads(body)
    require(isinstance(records, list) and 1 <= len(records) <= 100)
    for record in records:
        rpc.validate(record)
        require(record["source_id"] == key)
    rpc.capture(folder, key, records)  # checks all original hashes offline
    latest = records[-1]
    checked = previous.get("verified_at", latest["retrieved_at"])
    due = now - datetime.fromisoformat(checked) >= timedelta(hours=job["max_age_hours"])
    info = dict(accepted=pin, accepted_at=latest["retrieved_at"], verified_at=checked,
                coverage="partial", due=due, requests=0)
    if not due:
        return info, {}
    if not apply:
        # A local audit cannot clear an unresolved upstream incident.
        prior = previous.get("alerts", {})
        remote = {k: prior[k] for k in ("integrity", "rotation_required", "unavailable") if k in prior}
        return info, remote or {"refresh_due": 1}

    # One response with LIMIT+1. Never assemble pages from different revisions.
    info["requests"] = 1
    try:
        candidate = rpc.fetch_record(folder, key)
    except (ValueError, KeyError, TypeError, RecursionError):
        return info, {"integrity": 1}
    outcome = "unchanged"
    if candidate["sha256"] != latest["sha256"]:
        outcome = "new_snapshot"
        records.append(candidate)
        rows = {r[":id"]: r for r in candidate["rows"]}
        if (len(rows) != len(candidate["rows"]) or
                any(rows.get(r[":id"]) != r for r in latest["rows"])):
            info["review_sha256"] = candidate["sha256"]
            return info, {"integrity": 1}
        updated = encoded(records)
        if len(records) > 100 or len(updated) > rpc.MAX_FILE:
            return info, {"rotation_required": 1}
        new_pin = sha256(updated).hexdigest()
        with tempfile.NamedTemporaryFile(dir=folder) as tmp:
            tmp.write(updated)
            tmp.flush()
            rpc.archive_local(Path(tmp.name), new_pin, len(updated), folder)
        info.update(accepted=new_pin, accepted_at=candidate["retrieved_at"])
    info.update(verified_at=now.isoformat(), due=False, outcome=outcome)
    return info, {}


def next_unit(units, previous):
    cursor = previous.get("cursor", "")
    return next((unit for unit in units if unit > cursor), units[0])


def renew_packages(job, end, folder, previous, now):
    from procurement import backfill, inventory

    def audit():
        return packages(job, job["start"], end, folder, now)

    info, alerts = audit()
    eligible = {"refresh_due", "freshness_unknown", "refresh_failed", "replay_due"}
    if job["renewal"] == "extend":
        eligible.add("absent")
    # Historical integrity is independent of renewal of the latest edition.
    choices = {}
    for package in info["packages"]:
        issues = {i for i in package["issues"] if not i.startswith("historical_")}
        if issues and issues <= eligible:
            choices[package["period"]] = package
    if not choices:
        return info, alerts
    unit = next_unit(sorted(choices), previous)
    info["attempted"] = unit
    dataset = backfill.DATASETS[job["source"]]
    mode = "replay" if choices[unit]["replay"] == "parse" else "refresh"
    if mode == "refresh" and dataset.package(unit) not in (inventory.catalogue(dataset) or set()):
        return info, dict(alerts, listing_unconfirmed=1)
    with closing(backfill.connect()) as conn:
        result = backfill.import_month(conn, dataset, unit, folder, backfill.Limits(seconds=900), mode)
    info, alerts = audit()
    info.update(attempted=unit, mode=mode)
    if result["status"] not in ("already_processed", "processed"):
        alerts["update_failed"] = 1
    return info, alerts


def renew_bdns(job, result, previous):
    import psycopg2
    from bdns import history
    codes = {"expiring", "expired", "failed"}
    if job["renewal"] == "extend":
        codes.add("missing")
    choices = []
    for code, alert in result["alerts"].items():
        if code in codes:
            for span in alert["ranges"]:
                day = date.fromisoformat(span["start"])
                while day <= date.fromisoformat(span["end"]):
                    choices.append(day.isoformat())
                    day += timedelta(days=1)
    if not choices:
        return None, False
    unit = next_unit(sorted(choices), previous)
    try:
        with closing(psycopg2.connect(os.environ["BDNS_WRITE_DSN"], connect_timeout=5)) as db:
            history.update(db, date.fromisoformat(unit), 3, refresh=True,
                           region=job["impact_region"], require_complete=True)
    except Exception:
        return unit, True
    return unit, False


def can_apply(job):
    return job["source"] in ("borme", "rpc_cat", "borme_groups") or "renewal" in job


def validate(job):
    source = job["source"]
    fields = {
        "rpc_cat": {"source_id", "base_sha256", "max_age_hours", "archive"},
        "borme_groups": {"nifs", "watch", "start", "end", "archive", "max_age_hours"},
        "borme": {"province", "start", "end", "archive"},
        "bdns": {"impact_region", "start", "end", "warning_hours"},
        "placsp_minor": {"archive", "start", "end", "max_age_hours"},
        "placsp_profiles": {"archive", "start", "end", "max_age_hours"},
    }[source]
    if source in ("bdns", "placsp_minor", "placsp_profiles") and "renewal" in job:
        require(job["renewal"] in ("existing", "extend"))
        fields.add("renewal")
    if source.startswith("placsp_") and "historical_removals" in job:
        fields.add("historical_removals")
        require(isinstance(job["historical_removals"], list))
        seen = set()
        for item in job["historical_removals"]:
            require(isinstance(item, dict) and set(item) == {"period", "sha256", "decision_sha256"})
            require(all(isinstance(v, str) for v in item.values()))
            require(re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", item["period"]))
            for field in ("sha256", "decision_sha256"):
                require(re.fullmatch("[0-9a-f]{64}", item[field]))
            key = (item["period"], item["sha256"])
            require(key not in seen)
            seen.add(key)
    if source == "borme" and "offline" in job:
        require(type(job["offline"]) is bool)
        fields.add("offline")
    require(set(job) == fields | {"source"} | ({"min_free_mib"} if "archive" in fields else set()))
    for field in ("max_age_hours", "warning_hours", "impact_region", "min_free_mib"):
        if field in job:
            require(type(job[field]) is int and job[field] > 0)


def inspect(job, previous, apply, now):
    source = job["source"]
    today = now.astimezone(ZoneInfo("Europe/Madrid")).date()
    if "archive" in job:
        folder = Path(job["archive"])
        require(folder.is_absolute() and folder.is_dir() and not folder.is_symlink())
    if source == "rpc_cat":
        require(not folder.stat().st_mode & 0o077)
        return register(job, folder, apply, previous, now)
    if source.startswith("placsp_"):
        end = today.strftime("%Y-%m") if job["end"] == "current" else job["end"]
        if apply and "renewal" in job:
            require(folder.stat().st_uid == os.getuid() and not folder.stat().st_mode & 0o077)
            return renew_packages(job, end, folder, previous, now)
        return packages(job, job["start"], end, folder, now)
    first = date.fromisoformat(job["start"])
    last = today - timedelta(days=1) if job["end"] == "yesterday" else date.fromisoformat(job["end"])
    require(0 <= (last - first).days < 366 and last < today)
    if source == "borme_groups":
        from procurement.group_monitor import run
        return run(job, folder, first, last, previous, apply, now)
    if source == "borme":
        if apply:
            require(folder.resolve() == Path(os.environ["BORME_ARCHIVE"]).resolve())
        return run_borme(job, first, last, apply, previous)
    from bdns.coverage import audit
    result = audit(first, last, job["impact_region"], job["warning_hours"])
    attempted, failed = None, False
    if apply and "renewal" in job:
        attempted, failed = renew_bdns(job, result, previous)
        if attempted and not failed:
            result = audit(first, last, job["impact_region"], job["warning_hours"])
    info = {k: result[k] for k in ("date_from", "date_to", "date_basis", "impact_region_id",
                                    "checked_at", "day_counts", "alerts")}
    alerts = {code: item["days"] for code, item in result["alerts"].items()}
    if attempted:
        info["attempted"] = attempted
    if failed:
        alerts["update_failed"] = 1
    return info, alerts


def evaluate(job, previous, apply, now):
    state = dict(previous)
    extra = {}
    notices = []
    try:
        if "archive" in job:
            free = shutil.disk_usage(job["archive"]).free // 2**20
            extra["free_mib"] = free
            if free < job["min_free_mib"]:
                extra["blocked"] = "low_space"
                apply = False
        result = inspect(job, previous, apply, now)
        if job["source"] == "borme_groups":
            info, alerts, notices = result
            if apply:
                state["ledger"] = info["ledger"]
                state["pending_pin"] = info.get("pending_pin")
        else:
            info, alerts = result
        if "renewal" in job:
            failures = dict(previous.get("renewal_failures", {}))
            if "attempted" in info:
                unit = info["attempted"]
                reason = next((k for k in ("listing_unconfirmed", "update_failed") if k in alerts), None)
                if reason:
                    failures[unit] = reason
                else:
                    failures.pop(unit, None)
            state["renewal_failures"] = failures
            for code in set(failures.values()):
                alerts[code] = list(failures.values()).count(code)
        if "blocked" in extra:
            alerts["low_space"] = 1
        if "attempted" in info:
            state["cursor"] = info["attempted"]
        for key in ("accepted", "verified_at"):
            if key in info:
                state[key] = info[key]
        state["last_audit"] = now.isoformat()
    except Exception:
        # Keep previous evidence and active incidents. Never emit DSNs or exception messages.
        info = {}
        alerts = dict(previous.get("alerts", {}), unavailable=1)
    old = previous.get("alerts", {})
    events = [dict(code=k, event="opened" if k in alerts else "resolved")
              for k in sorted(old.keys() ^ alerts.keys())]
    events.extend(notices)
    if info.get("outcome") == "new_snapshot":
        events.append(dict(code="rpc_cat", event="version_added", sha256=info["accepted"]))
    for item in info.get("processed", []):
        if item["status"] == "indexed":
            events.append(dict(code="borme", event="indexed", day=item["day"]))
    if "packages" in info:
        known = dict(previous.get("versions", {}))
        for item in info["packages"]:
            if not item["sha256"] or any(i.startswith("archive_") for i in item["issues"]):
                continue
            period = item["period"]
            if "versions" in previous and known.get(period) != item["sha256"]:
                events.append(dict(code=job["source"], event="version_observed",
                                   period=period, sha256=item["sha256"]))
            known[period] = item["sha256"]
        state["versions"] = known
    state.update(alerts=alerts, checked_at=now.isoformat())
    return state, dict(source=job["source"], checked_at=state["checked_at"],
                       last_audit=state.get("last_audit"), details=info, alerts=alerts,
                       events=events, **extra)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "run", "check"))
    parser.add_argument("job", type=Path)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--deadline-hours", type=int, default=26)
    args = parser.parse_args()
    job = json.loads(read_file(args.job, 8192))
    validate(job)
    require(not args.apply or args.action == "run" and can_apply(job))
    root = args.state_dir
    require(root.stat().st_uid == os.getuid() and root.is_dir() and not root.is_symlink() and not root.stat().st_mode & 0o077)
    signature = sha256(encoded(job)).hexdigest()
    path = root / "state.json"
    fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if args.action == "run":
            require(not os.path.lexists(root / "schedule.json"))
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        prev = json.loads(read_file(path, 65536)) if os.path.lexists(path) else {}
        require(not os.path.lexists(path) or prev["job"] == signature)
        now = datetime.now(timezone.utc)
        if args.action == "check":
            stamp = prev.get("checked_at")
            require(args.deadline_hours > 0)
            overdue = not stamp or now - datetime.fromisoformat(stamp) >= timedelta(hours=args.deadline_hours)
            output = dict(source=job["source"], checked_at=stamp, alerts=dict(prev.get("alerts", {})))
            if overdue:
                output["alerts"]["missed_run"] = 1
        else:
            state, output = evaluate(job, prev, args.apply, now)
            if args.action == "run":
                store(path, encoded(dict(state, job=signature)))
                os.fsync(fd)
            else:
                output.pop("events")
        print(json.dumps(dict(output, action=args.action, job=signature, apply=args.apply)))
        return 2 if "unavailable" in output["alerts"] else int(bool(output["alerts"]))
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BlockingIOError:
        print('{"error":"already_running"}', file=sys.stderr)
        sys.exit(2)
    except Exception:
        print('{"error":"check_job_state_or_permissions"}', file=sys.stderr)
        sys.exit(2)
