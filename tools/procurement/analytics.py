"""Conservative, deterministic analytics over observed procurement awards."""
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
import os
import re
import sys
from . import PARSER_VERSION
from .catalog import DATASETS
from .query import CONTRACT_DATASETS, RecoverableQueryError, string, integer, period_selection

TOOLS = ("supplier_profile","concentration","split_detection","price_comparison","anomalies")
CAP = 10000
NOTE = ("Descriptive indicators for human review, never a finding of irregularity. "
        "Only selected imported packages; latest observed version, not necessarily current. "
        "Publication periods differ from award dates; no cross-source identity merge.")

def day(raw):
    try:
        if not isinstance(raw,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",raw): return None
        return date.fromisoformat(raw)
    except ValueError:
        return None

def amount(raw):
    if not isinstance(raw,str) or len(raw)>80 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",raw):
        return None
    try:
        return Decimal(raw)
    except InvalidOperation:
        return None

def ident(party, scheme, value):
    return any(i.get("scheme")==scheme and i.get("value")==value for i in (party or {}).get("identifiers",[]))

def shape(tool,a):
    if not isinstance(a,dict): raise RecoverableQueryError("arguments must be object")
    ds=string(a,"dataset",True,64)
    if ds not in CONTRACT_DATASETS: raise RecoverableQueryError("unknown dataset; use "+", ".join(CONTRACT_DATASETS))
    periods=period_selection(a,ds)
    start,end=day(a.get("award_from")),day(a.get("award_to"))
    if not start or not end or start>end or (end-start).days>366:
        raise RecoverableQueryError("award_from/to require an ordered ISO date range of at most 367 days")
    q=dict(dataset=ds,periods=periods,award_from=start,award_to=end,
           nuts=string(a,"execution_nuts",maxlen=5),cpv=string(a,"cpv",maxlen=20),
           contract_type=string(a,"contract_type",maxlen=20),buyer_scheme=string(a,"buyer_scheme",maxlen=50),
           buyer_identifier=string(a,"buyer_identifier",maxlen=200),limit=integer(a,"limit",20,1,50))
    if q["nuts"] and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{1,3}",q["nuts"]): raise RecoverableQueryError("invalid execution_nuts")
    if q["cpv"] and not re.fullmatch(r"[0-9]{8}(?:-[0-9])?",q["cpv"]): raise RecoverableQueryError("invalid exact CPV")
    if bool(q["buyer_scheme"])!=bool(q["buyer_identifier"]): raise RecoverableQueryError("buyer scheme and identifier required together")
    if tool=="concentration" and "include_bidders" in a:
        if type(a["include_bidders"]) is not bool:
            raise RecoverableQueryError("include_bidders must be boolean")
        if a["include_bidders"]:
            q["include_bidders"]=True
    if tool=="supplier_profile":
        q["supplier_scheme"]=string(a,"supplier_scheme",True,50)
        q["supplier_identifier"]=string(a,"supplier_identifier",True,200)
        if q["supplier_scheme"] not in ("NIF","CIF","VAT"): raise RecoverableQueryError("use an exact published NIF/CIF/VAT")
    elif not any(q[k] for k in ("nuts","cpv","buyer_identifier")):
        raise RecoverableQueryError("scope by execution NUTS, exact CPV or buyer")
    if tool=="price_comparison" and not all(q[k] for k in ("nuts","cpv","contract_type")):
        raise RecoverableQueryError("comparison requires exact NUTS, CPV and contract type")
    if tool=="split_detection":
        if ds!="placsp_minor" or q["buyer_scheme"] not in ("ID_OC_PLAT","ID_PLATAFORMA") or not q["buyer_identifier"]:
            raise RecoverableQueryError("split indicator requires hosted minor dataset and exact buyer platform identifier")
        raw=a.get("threshold_eur")
        if isinstance(raw,(int,float)) and not isinstance(raw,bool):
            # JSON numeric values may arrive via Go float64; use decimal text, not binary arithmetic.
            try:
                raw=format(Decimal(str(raw)),"f") if Decimal(str(raw)).is_finite() else None
            except (InvalidOperation, ValueError):
                raw=None
        # Spanish decimal comma, at most cents; reject ambiguous grouping and mixed separators.
        if isinstance(raw,str) and re.fullmatch(r"[0-9]+,[0-9]{1,2}",raw):
            raw=raw.replace(",",".")
        threshold=amount(raw)
        if threshold is None or threshold<=0: raise RecoverableQueryError("threshold_eur must be a positive decimal number or string (dot or ungrouped comma with 1-2 decimals), chosen by investigator")
        # Equivalent numeric and string thresholds produce the same replay argument.
        normalized=decimal_text(threshold)
        if "." in normalized:
            normalized=normalized.rstrip("0").rstrip(".")
        q["threshold"]=Decimal(normalized)
        q["window_days"]=integer(a,"window_days",30,1,90)
    return q

def filters(q):
    """Match any version first to identify source IDs; never select stale matching versions."""
    sub=[]; args=[]
    def either(loc):
        sub.append("(r.payload @> %s::jsonb OR r.payload @> %s::jsonb)")
        args.extend([json.dumps({"project":loc}),json.dumps({"lots":[loc]})])
    if q["nuts"]: either({"execution_locations":[{"country_subentity_code":q["nuts"]}]})
    if q["cpv"]: either({"cpv":[q["cpv"]]})
    if q["contract_type"]: either({"contract_type":q["contract_type"]})
    if q["buyer_identifier"]:
        sub.append("r.payload @> %s::jsonb")
        args.append(json.dumps({"buyer":{"identifiers":[{"scheme":q["buyer_scheme"],"value":q["buyer_identifier"]}]}}))
    if q.get("supplier_identifier"):
        sub.append("r.payload @> %s::jsonb")
        args.append(json.dumps({"results":[{"winners":[{"identifiers":[{"scheme":q["supplier_scheme"],"value":q["supplier_identifier"]}]}]}]}))
    return " AND ".join(sub) or "TRUE",args

def fetch(conn,q,*,with_manifest=False,review=False,municipal=False):
    cond,args=filters(q)
    if municipal:
        # Keep the GIN lookup selective on execution geography. A whole-payload
        # containment predicate for the national buyer class can dominate the plan.
        cond += " AND (r.payload->'buyer'->'parent_names') ? 'Ayuntamientos'"
    # Scope exclusively to current parser, successful official archive occurrences.
    base="""SELECT r.source_id,r.content_sha256,r.source_updated_at,r.payload
        FROM procurement.record_version r WHERE r.dataset_id=%s AND r.parser_version=%s
        AND EXISTS (SELECT 1 FROM procurement.occurrence o JOIN procurement.batch b ON b.batch_id=o.batch_id
         WHERE o.dataset_id=r.dataset_id AND o.source_id=r.source_id AND o.content_sha256=r.content_sha256
         AND o.parser_version=r.parser_version AND b.dataset_id=r.dataset_id AND b.parser_version=r.parser_version
         AND b.period=ANY(%s) AND b.status='processed' AND b.acquisition_mode='official')"""
    params=[q["dataset"],PARSER_VERSION,q["periods"]]
    sql="""WITH scoped AS NOT MATERIALIZED ("""+base+"""), ids AS (
          SELECT DISTINCT r.source_id FROM scoped r WHERE r.payload->>'record_kind'='contract' AND """+cond+"""
          ), ranked AS (SELECT s.*, dense_rank() OVER (PARTITION BY s.source_id ORDER BY s.source_updated_at DESC NULLS FIRST) AS rk
          FROM scoped s JOIN ids ON ids.source_id=s.source_id)
          SELECT source_id,content_sha256,source_updated_at,payload FROM ranked WHERE rk=1
          ORDER BY source_id,content_sha256 LIMIT %s"""
    with conn:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            timeout_ms = 2500 if municipal else 800 if review else 12000
            cur.execute("SET LOCAL statement_timeout = %s", (timeout_ms,))
            cur.execute("""SELECT DISTINCT period,source_url,archive_sha256,archive_size FROM procurement.batch
                WHERE dataset_id=%s AND parser_version=%s AND period=ANY(%s) AND status='processed' AND acquisition_mode='official'
                ORDER BY period,source_url,archive_sha256,archive_size""",params)
            packages=[dict(zip(("period","source_url","archive_sha256","archive_size"),r)) for r in cur.fetchall()]
            imported=sorted({p["period"] for p in packages})
            cur.execute(sql,params+args+[CAP+1])
            rows=cur.fetchall()
    if len(rows)>CAP:
        raise RecoverableQueryError("scope exceeds 10000 latest-version rows; narrow scope; no partial statistics")
    return (rows,imported,packages) if with_manifest else (rows,imported)

def supplier(party):
    for scheme in ("NIF","CIF","VAT"):
        values={i["value"] for i in (party or {}).get("identifiers",[]) if i.get("scheme")==scheme and i.get("value")}
        if values: return (scheme,next(iter(values))) if len(values)==1 else None
    return None

def project_for(record,lot):
    if lot is None:
        return record.get("project") or {}
    matches=[p for p in record.get("lots",[]) if p.get("lot_id")==lot]
    return matches[0] if len(matches)==1 else None

def eligible_project(project,q):
    return ((not q["nuts"] or any(l.get("country_subentity_code")==q["nuts"] for l in project.get("execution_locations",[])))
            and (not q["cpv"] or q["cpv"] in project.get("cpv",[]))
            and (not q["contract_type"] or project.get("contract_type")==q["contract_type"]))

def one_amount(items,kind):
    matches=[a for a in items if a.get("kind")==kind and a.get("tax")=="excluded" and a.get("currency")=="EUR"]
    return amount(matches[0].get("value")) if len(matches)==1 else None

def observations(rows,q):
    by_id=defaultdict(dict)
    for sid,sha,updated,payload in rows: by_id[sid][sha]=(sha,updated,payload)
    omitted=Counter()
    awards=[]
    for sid,versions in by_id.items():
        versions=list(versions.values())
        if len(versions)!=1 or versions[0][1] is None:
            omitted["ambiguous_or_undated_latest_source"]+=1; continue
        sha,_,rec=versions[0]
        if rec.get("record_kind")!="contract":
            omitted["withdrawn_latest_source"]+=1; continue
        if q["buyer_identifier"] and not ident(rec.get("buyer"),q["buyer_scheme"],q["buyer_identifier"]):
            omitted["latest_buyer_no_longer_matches"]+=1; continue
        results=rec.get("results",[])
        # Duplicate/unknown lot attribution cannot be added safely.
        lots=[]
        for r in results:
            projects=r.get("awarded_projects",[])
            lots.append((projects[0].get("lot_id") or r.get("lot_id")) if len(projects)==1 else r.get("lot_id"))
        counts=Counter(lots)
        for i,r in enumerate(results):
            if not r.get("winners"):
                omitted["no_winner_result"]+=1; continue
            if len(r["winners"])!=1:
                omitted["multiple_winners_result"]+=1; continue
            winner=r["winners"][0]
            key=supplier(winner)
            if q.get("supplier_identifier"):
                if not ident(winner,q["supplier_scheme"],q["supplier_identifier"]): continue
                values={j.get("value") for j in winner.get("identifiers",[]) if j.get("scheme")==q["supplier_scheme"] and j.get("value")}
                if q["supplier_scheme"] in ("NIF", "CIF"):
                    values.update(j.get("value") for j in winner["identifiers"]
                                  if j.get("scheme") in ("NIF", "CIF"))
                if len(values)!=1:
                    omitted["unknown_or_ambiguous_supplier"]+=1; continue
                key=(q["supplier_scheme"],q["supplier_identifier"])
            if not key:
                omitted["unknown_or_ambiguous_supplier"]+=1; continue
            projects=r.get("awarded_projects",[])
            if len(projects)!=1 or counts[lots[i]]!=1:
                omitted["ambiguous_award_or_lot"]+=1; continue
            if r.get("lot_id") and projects[0].get("lot_id") and r["lot_id"]!=projects[0]["lot_id"]:
                omitted["conflicting_lot_ids"]+=1; continue
            project=project_for(rec,lots[i])
            if project is None:
                omitted["unmatched_lot"]+=1; continue
            # For a lot, only lot-level metadata is used. Do not copy entire-contract budget.
            if not eligible_project(project,q):
                omitted["latest_project_outside_scope"]+=1; continue
            awarded=day(r.get("award_date"))
            if not awarded:
                omitted["missing_or_invalid_award_date"]+=1; continue
            if not q["award_from"]<=awarded<=q["award_to"]:
                omitted["award_date_outside_range"]+=1; continue
            money=one_amount(projects[0].get("amounts",[]),"award")
            if money is None:
                omitted["missing_or_ambiguous_net_eur_amount"]+=1; continue
            awards.append(dict(buyer=rec.get("buyer"),supplier=key,amount=money,date=awarded,source_id=sid,version_sha256=sha,
                result_index=i+1,lot_id=lots[i],cpv=tuple(sorted(set(project.get("cpv",[])))),
                contract_type=project.get("contract_type"),received_tenders=r.get("received_tenders"),
                single_result=len(results)==1 and not rec.get("lots"),
                budget=one_amount(project.get("amounts",[]),"budget") if lots[i] is not None or (len(results)==1 and not rec.get("lots")) else None))
        if not results: omitted["no_results_source"]+=1
    return awards,dict(omitted),len(by_id)

def decimal_text(v):
    return format(v,"f")

def ref(a):
    return {k:a[k] for k in ("source_id","version_sha256","result_index","lot_id")} | {"award_date":a["date"].isoformat(),"net_eur":decimal_text(a["amount"])}

def supplier_ref(award):
    item = ref(award)
    buyer = award.get("buyer") or {}
    ids = [{"scheme": ident["scheme"], "value": ident["value"]}
           for ident in buyer.get("identifiers", [])
           if ident.get("scheme") in ("ID_OC_PLAT", "ID_PLATAFORMA", "DIR3")
           and isinstance(ident.get("value"), str) and ident["value"].strip()]
    if ids:
        item["buyer"] = {"name": buyer.get("name"), "identifiers": ids}
    return item


def group_totals(awards):
    by=defaultdict(list)
    for a in awards: by[a["supplier"]].append(a)
    return sorted(((key,sum((a["amount"] for a in group),Decimal(0)),group) for key,group in by.items()),key=lambda x:(-x[1],x[0]))

def quantile(values,numerator,denominator):
    pos=(len(values)-1)*numerator
    i,rem=divmod(pos,denominator)
    return values[i] if rem==0 else values[i]+(values[i+1]-values[i])*Decimal(rem)/denominator

def calculate(tool,awards,q):
    limit=q["limit"]
    total=sum((a["amount"] for a in awards),Decimal(0))
    if tool=="supplier_profile":
        return {"net_eur":decimal_text(total),"observations":[supplier_ref(a) for a in sorted(awards,key=lambda x:(x["date"],x["source_id"]),reverse=True)[:limit]],"truncated":len(awards)>limit}
    if tool=="concentration":
        groups=group_totals(awards)
        shares=[v/total for _,v,_ in groups] if total else []
        return {"eligible_net_eur":decimal_text(total),"supplier_identifier_groups":len(groups),
                "hhi_0_10000":decimal_text((sum((s*s for s in shares),Decimal(0))*10000).quantize(Decimal("0.01"))) if shares else None,
                "top_suppliers":[{"scheme":k[0],"identifier":k[1],"net_eur":decimal_text(v),"share_pct":decimal_text((v*100/total).quantize(Decimal("0.01"))) if total else None,
                                  "award_observations":len(g),"evidence_sample":[ref(a) for a in g[:3]]} for k,v,g in groups[:limit]],
                "truncated":len(groups)>limit}
    if tool=="price_comparison":
        values=sorted(a["amount"] for a in awards)
        if len({a["source_id"] for a in awards})<5: return {"status":"insufficient_sample","minimum_distinct_sources":5}
        return {"metric":"reported net awarded totals, not unit prices","min_eur":decimal_text(values[0]),"q1_eur":decimal_text(quantile(values,1,4)),
                "median_eur":decimal_text(quantile(values,1,2)),"q3_eur":decimal_text(quantile(values,3,4)),"max_eur":decimal_text(values[-1]),
                "evidence_sample":[ref(a) for a in sorted(awards,key=lambda a:a["amount"])[:limit]]}
    if tool=="anomalies":
        one=[a for a in awards if a["received_tenders"]==1]
        over=[a for a in awards if a["budget"] is not None and a["budget"]>0 and a["amount"]>a["budget"]]
        return {"indicators":{"single_offer_count":len(one),"reported_offer_count_available":sum(a["received_tenders"] is not None for a in awards),
                 "above_reported_net_budget_count":len(over),"comparable_budget_available":sum(a["budget"] is not None and a["budget"]>0 for a in awards)},
                "single_offer_sample":[ref(a) for a in one[:limit]],
                "above_reported_budget_sample":[ref(a)|{"reported_net_budget_eur":decimal_text(a["budget"])} for a in over[:limit]]}
    # Split screening: exactly one eligible award per observed source, all below chosen threshold.
    # Do NOT infer illegality or choose a legal threshold; require reviewer-defined threshold.
    source_counts=Counter(a["source_id"] for a in awards)
    groups=defaultdict(list)
    for a in awards:
        if source_counts[a["source_id"]]==1 and a["single_result"] and a["lot_id"] is None and len(a["cpv"])==1 and a["contract_type"] and 0<a["amount"]<q["threshold"]:
            groups[(a["supplier"],a["cpv"][0],a["contract_type"])].append(a)
    signals=[]; count=0
    for (key,cpv,ctype),items in sorted(groups.items()):
        items.sort(key=lambda x:(x["date"],x["source_id"]))
        right=0; running=Decimal(0)
        for left,a in enumerate(items):
            while right<len(items) and (items[right]["date"]-a["date"]).days<q["window_days"]:
                running+=items[right]["amount"]; right+=1
            if right-left>=2 and running>=q["threshold"]:
                count+=1
                if len(signals)<limit:
                    signals.append({"supplier_scheme":key[0],"supplier_identifier":key[1],"cpv":cpv,"contract_type":ctype,
                       "window_start":a["date"].isoformat(),"window_end":items[right-1]["date"].isoformat(),
                       "net_eur":decimal_text(running),"distinct_source_ids":right-left,
                       "evidence_sample":[ref(x) for x in items[left:min(right,left+10)]]})
            running-=a["amount"]
    return {"threshold_eur":decimal_text(q["threshold"]),"window_days":q["window_days"],
            "candidate_windows":count,"windows_may_overlap":True,"signals":signals,"truncated":count>limit}

def canonical_sha256(value):
    """Versioned canonical JSON: UTF-8, sorted keys, compact, no NaN."""
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(",",":"),allow_nan=False).encode("utf-8")).hexdigest()

def applied_filters(q):
    # Public argument names, including absent filters and effective defaults.
    result={k:q[k] for k in ("dataset","periods","cpv","contract_type",
        "buyer_scheme","buyer_identifier","limit")}
    result.update(execution_nuts=q["nuts"],award_from=q["award_from"].isoformat(),
        award_to=q["award_to"].isoformat())
    if q.get("include_bidders"):
        result["include_bidders"]=True
    if "supplier_scheme" in q:
        result.update(supplier_scheme=q["supplier_scheme"],supplier_identifier=q["supplier_identifier"])
    if "threshold" in q:
        result.update(threshold_eur=decimal_text(q["threshold"]),window_days=q["window_days"])
    return result

def analysis_reference(tool, result, rows, awards, packages):
    # All selected latest versions (including exclusions), and all eligible awards, not just samples.
    candidates=sorted([sid,sha] for sid,sha,_,_ in rows)
    eligible=sorted((ref(a) for a in awards),key=lambda a:(a["source_id"],a["version_sha256"],a["result_index"]))
    arguments={k:v for k,v in result["applied_filters"].items() if v is not None}
    available=result["analysis_available"]
    reference={
        "schema_version":"procurement-analysis-reference-v2",
        "method_version":"procurement-analytics-v1",
        "parser_version":PARSER_VERSION,
        "replay":{"tool":"procurement_"+tool,"arguments":arguments},
        "official_archives":packages,
        # No input archives means no analytical population, not an empty population.
        "candidate_versions_count":len(candidates) if available else None,
        "candidate_versions_sha256":canonical_sha256(candidates) if available else None,
        "eligible_observations_count":len(eligible) if available else None,
        "eligible_observations_sha256":canonical_sha256(eligible) if available else None,
        "result_sha256":canonical_sha256(result),
        "covers":["/metric","/eligible_award_observations","/distinct_eligible_source_ids",
                  "/latest_source_ids","/exclusions","/applied_filters","/coverage_status",
                  "/analysis_status","/analysis_available","/archive_import_status","/interpretation",
                  "/imported_periods","/missing_periods","/currency","/tax_basis","/note"],
        "document_lookup":{"tool":"procurement_evidence","dataset":result["dataset"],
                           "required_from_sample":["source_id","version_sha256"]},
    }
    if "bidder_competition" in result:
        reference["covers"].append("/bidder_competition")
    if "scheme_review" in result:
        reference["covers"].append("/scheme_review")
    if "next_step" in result:
        reference["covers"].append("/next_step")
    reference["reference_id"]="sha256:"+canonical_sha256(reference)
    return reference

def corporate_number(value):
    # Conservative subset: domestic SA/SL with numeric check digit. Never repair input.
    if not re.fullmatch(r"[AB][0-9]{8}", value) or value[1:8] == "0000000":
        return False
    total = 0
    for position, digit in enumerate(value[1:8]):
        product = int(digit) * (2 if position % 2 == 0 else 1)
        total += product // 10 + product % 10
    return (-total) % 10 == int(value[-1])


def scheme_review(conn, q, packages):
    """Look up a second exact label, never expand the original population."""
    other = {"CIF": "NIF", "NIF": "CIF"}.get(q["supplier_scheme"])
    value = q["supplier_identifier"]
    if not other or not corporate_number(value):
        return None
    alt = dict(q, supplier_scheme=other)
    review = dict(status="unavailable", searched_scheme=other, identifier=value,
                  candidate_count=None,
                  warning="Revisión separada. No confirma identidad. No sumar a la métrica ni entre canales.")
    try:
        rows, _, manifest = fetch(conn, alt, with_manifest=True, review=True)
    except Exception:
        # Optional read failure (timeout, row cap, database error). Preserve strict evidence.
        return review
    if manifest != packages:
        return review
    awards, excluded, _ = observations(rows, alt)
    records = {(sid, sha): rec for sid, sha, _, rec in rows}
    candidates = []
    conflicts = excluded.get("unknown_or_ambiguous_supplier", 0)
    for award in awards:
        rec = records[award["source_id"], award["version_sha256"]]
        winner = rec["results"][award["result_index"] - 1]["winners"][0]
        ids = {(item.get("scheme"), item.get("value")) for item in winner["identifiers"]}
        if ids == {(other, value), (q["supplier_scheme"], value)}:
            continue  # Already in the exact population.
        if ids != {(other, value)}:
            conflicts += 1
            continue
        candidates.append(award)
    if not candidates and not conflicts and excluded and not awards:
        return dict(review, status="excluded", exclusions=excluded)
    candidates.sort(key=lambda a: (a["date"], a["source_id"]), reverse=True)
    limit = min(q["limit"], 5)
    return dict(review, status="candidates" if candidates else "conflict" if conflicts else "none_eligible",
                conflicts=conflicts, candidate_count=len(candidates), truncated=len(candidates) > limit,
                sample=[ref(a) for a in candidates[:limit]],
                strict_replay={"tool": "procurement_supplier_profile",
                               "arguments": {k: v for k, v in applied_filters(alt).items() if v is not None}})


def run(conn,tool,q):
    rows,imported,packages=fetch(conn,q,with_manifest=True)
    missing=sorted(set(q["periods"])-set(imported))
    available=bool(imported)
    awards=[]
    omitted=n=metric=None
    if available:
        awards,omitted,n=observations(rows,q)
        if tool=="price_comparison":
            comparable=[a for a in awards if a["cpv"]==(q["cpv"],)]
            omitted["multiple_cpv_not_comparable"]=len(awards)-len(comparable)
            awards=comparable
        with localcontext() as ctx:
            ctx.prec=160
            metric=calculate(tool,awards,q)
    if not available:
        interpretation=("ANALYSIS UNAVAILABLE: none of the exact requested official archives were "
                        "processed with the current parser. Null metrics and counts are unknown, "
                        "not zero. Do not conclude that there are no contracts, suppliers or anomalies. "
                        "Call procurement_coverage and use its recommended_analysis_periods if available.")
    elif missing:
        interpretation=("PARTIAL ARCHIVE INPUT: results describe only the imported packages. "
                        "Do not interpret zero observations or indicators as absence in missing periods.")
    elif not awards:
        interpretation=("No eligible observations in the imported archive scope, after filters and "
                        "exclusions. This is not evidence that no contracts were awarded.")
    else:
        interpretation=("Results describe eligible observations of the imported archive scope, "
                        "not a complete census or a finding of irregularity.")
    result={"dataset":q["dataset"],"requested_periods":q["periods"],"imported_periods":imported,
        "missing_periods":missing,"coverage_status":"unknown","note":NOTE,
        "analysis_status":"no_imported_period" if not available else "no_eligible_awards" if not awards else "observed_sample",
        "analysis_available":available,
        "archive_import_status":"none" if not available else "partial" if missing else "all_requested_packages_processed",
        "interpretation":interpretation,
        "latest_source_ids":n,"eligible_award_observations":len(awards) if available else None,
        "distinct_eligible_source_ids":len({a["source_id"] for a in awards}) if available else None,
        "exclusions":omitted,"award_from":q["award_from"].isoformat(),"award_to":q["award_to"].isoformat(),
        "applied_filters":applied_filters(q),"currency":"EUR","tax_basis":"excluded",
        "metric":metric}
    if not available:
        result["next_step"]={"tool":"procurement_coverage","arguments":{"dataset":q["dataset"],"periods":q["periods"]}}
    if available and tool == "supplier_profile":
        review = scheme_review(conn, q, packages)
        if review and omitted.get("unknown_or_ambiguous_supplier"):
            review["strict_conflicts"] = omitted["unknown_or_ambiguous_supplier"]
            if review["status"] == "none_eligible":
                review["status"] = "conflict"
        if review:
            result["scheme_review"] = review
            if review["status"] != "none_eligible":
                result["interpretation"] = ("Exact label only. Check scheme_review before drawing conclusions. "
                                            + result["interpretation"])
    if q.get("include_bidders"):
        from .bidders import competition
        result["bidder_competition"]=competition(rows,awards,packages,q)
    result["analysis_reference"]=analysis_reference(tool,result,rows,awards,packages)
    return result

def main(tool):
    request_id="";conn=None
    try:
        try:
            request=json.loads(sys.stdin.read(100000))
        except json.JSONDecodeError:
            raise RecoverableQueryError("invalid request JSON") from None
        if not isinstance(request,dict): raise RecoverableQueryError("invalid request")
        request_id=request.get("request_id","")
        q=shape(tool,request.get("arguments",{}))
        dsn=os.environ.get("PROCUREMENT_READ_DATABASE_URL")
        if not dsn:
            result={"success":False,"request_id":request_id,"error":{"code":"NOT_CONFIGURED","message":"Procurement read-only database is not configured"}}
        else:
            import psycopg2
            conn=psycopg2.connect(dsn,connect_timeout=5)
            data=run(conn,tool,q)
            serialized=json.dumps(data,ensure_ascii=False)
            if len(serialized.encode())>128000:
                raise RecoverableQueryError("response exceeds byte budget; reduce limit or scope")
            result={"success":True,"request_id":request_id,"content":[{"type":"text","text":serialized}],"structured_content":data}
    except RecoverableQueryError as exc:
        result={"success":False,"request_id":request_id,"error":{"code":"INVALID_ARGUMENTS","message":str(exc)}}
    except Exception:
        result={"success":False,"request_id":request_id,"error":{"code":"QUERY_FAILED","message":"Procurement analytics unavailable; narrow scope or check reader database"}}
    finally:
        if conn: conn.close()
    print(json.dumps(result,ensure_ascii=False))
