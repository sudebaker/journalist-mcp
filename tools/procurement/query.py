"""Read-only, version-aware procurement queries. Never performs a download."""
from datetime import date, datetime
import base64
import hashlib
import json
import os
import re
import sys
from . import PARSER_VERSION
from .catalog import DATASETS

CONTRACT_DATASETS = tuple(k for k,v in DATASETS.items() if v.kind == "atom_zip")
NOTE = "Records are published observations, not a complete census. Multiple versions or withdrawals can share a source ID. Missing results do not prove absence."

class RecoverableQueryError(ValueError):
    """Deliberately client-safe validation/scope errors; never wrap runtime errors."""


def string(args,key,required=False,maxlen=2500):
    v=args.get(key)
    if v is None and not required:
        return None
    if not isinstance(v,str) or not v.strip() or len(v)>maxlen or "\x00" in v:
        raise RecoverableQueryError(f"invalid {key}")
    return v.strip()

def integer(args,key,default,low,high):
    v=args.get(key,default)
    if isinstance(v,bool) or not isinstance(v,int) or not low<=v<=high:
        raise RecoverableQueryError(f"invalid {key}")
    return v

def period_selection(a,ds,required=True):
    """Canonical exact package list; the singular form is a backward-compatible alias."""
    if "period" in a and "periods" in a:
        raise RecoverableQueryError("use periods (list) OR period (single package), not both")
    if "periods" in a:
        raw=a["periods"]
        if not isinstance(raw,list) or not 1<=len(raw)<=12 or any(not isinstance(p,str) for p in raw):
            raise RecoverableQueryError("periods must contain 1-12 published archive periods")
        periods=sorted(set(raw))
    elif "period" in a and a["period"] is not None:
        periods=[string(a,"period",True,8)]
    elif required:
        raise RecoverableQueryError("provide periods (list) or period (single package), e.g. periods=['2025-01']; for queries use recommended_analysis_periods from procurement_coverage")
    else:
        return None
    for p in periods:
        try:
            DATASETS[ds].package(p)
        except ValueError as exc:
            # Catalog validation emits fixed messages, not the supplied value.
            raise RecoverableQueryError(str(exc)) from None
    if any(len(p)==4 and any(s.startswith(p+"-") for s in periods) for p in periods):
        raise RecoverableQueryError("do not mix annual and monthly packages of the same year")
    return periods

def coverage_scope(periods,today=None):
    """One year request inspects both the annual archive and elapsed monthly packages."""
    today=today or date.today()
    if len(periods)==1 and len(periods[0])==4:
        year=int(periods[0])
        last_month=today.month if year==today.year else 12
        return periods+[f"{year:04d}-{m:02d}" for m in range(1,last_month+1)]
    return periods

def coverage_summary(q,counts):
    columns=("official_processed_batches","official_failed_batches","official_processing_batches",
             "local_processed_batches","other_parser_batches")
    per_period=[]
    by_period={r[0]:dict(zip(columns,r[1:])) for r in counts}
    for p in q["inspected_periods"]:
        per_period.append({"period":p,**by_period.get(p,dict.fromkeys(columns,0))})
    available=[p["period"] for p in per_period if p["official_processed_batches"]]
    periods=q["periods"]
    if len(periods)==1 and len(q["inspected_periods"])>1:
        annual=periods[0]
        months=q["inspected_periods"][1:]
        # Never combine annual and monthly archives in the same analytic scope.
        selected=months if all(p in available for p in months) or annual not in available else [annual]
    else:
        selected=periods
    missing=[p for p in selected if p not in available]
    imported=[p for p in selected if p in available]
    status="all_requested_packages_processed" if not missing else "partial" if imported else "none"
    return {"inspected_periods":q["inspected_periods"],"period_status":per_period,
            "official_processed_periods":available,
            "recommended_analysis_periods":selected if q["dataset"] in CONTRACT_DATASETS else None,
            "recommended_imported_periods":imported,"recommended_missing_periods":missing,
            "archive_import_status":status,
            "guidance":("Coverage is unknown even with all requested archives processed. "
                "The summary inspects all selected packages, independent of rows pagination. "
                "Do not repeat coverage month by month. Use recommended_analysis_periods for "
                "analytical calls; report missing periods as limitations. "
                "If official packages are available, proceed to concentration/anomalies for broad scope, "
                "then supplier profile, split screening or price comparison as relevant, "
                "and evidence for document provenance. If none are available, report unavailable data. "
                "No indicator alone establishes misconduct." if q["dataset"] in CONTRACT_DATASETS else
                "Buyer registry snapshot only; not contract coverage. Use contract datasets for award analysis.")}

CURSOR_TOOLS = ("search", "party")
MAX_OFFSET = 10000

def cursor_scope(tool,q):
    # A continuation is bound to the same dataset, parser and filters, not a credential.
    filters={k:v for k,v in q.items() if k not in ("offset","limit","cursor","after")}
    if q.get("modifications_only"):
        filters["snapshot"] = os.getenv("EXECUTION_INDEX_SHA256")
    return hashlib.sha256(json.dumps([tool,PARSER_VERSION,filters],sort_keys=True).encode()).hexdigest()

def encode_cursor(tool,q,row):
    updated=row["source_updated_at"]
    data=[cursor_scope(tool,q),updated.isoformat() if updated is not None else None,
          row["source_id"],row["version_sha256"]]
    return base64.urlsafe_b64encode(json.dumps(data,ensure_ascii=False).encode()).decode()

def decode_cursor(tool,q,token):
    try:
        if not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}",token):
            raise ValueError()
        scope,updated,source_id,sha=json.loads(base64.b64decode(token,altchars=b"-_",validate=True))
        if scope!=cursor_scope(tool,q):
            raise ValueError()
        if not isinstance(source_id,str) or not source_id or "\x00" in source_id or len(source_id)>20000:
            raise ValueError()
        if not isinstance(sha,str) or not re.fullmatch(r"[a-f0-9]{64}",sha):
            raise ValueError()
        if updated is not None:
            updated=datetime.fromisoformat(updated)
            if updated.tzinfo is None:
                raise ValueError()
        return updated,source_id,sha
    except (ValueError,TypeError,OverflowError,UnicodeError):
        raise RecoverableQueryError("invalid cursor or changed filters; restart without cursor") from None

def shape(tool,a):
    if not isinstance(a,dict):
        raise RecoverableQueryError("arguments must be object")
    ds=string(a,"dataset",required=True,maxlen=64)
    if ds not in (DATASETS if tool=="coverage" else CONTRACT_DATASETS):
        raise RecoverableQueryError("unknown dataset; use "+", ".join(DATASETS if tool=="coverage" else CONTRACT_DATASETS))
    periods=period_selection(a,ds,required=tool in ("coverage","search","party"))
    period=periods[0] if periods and len(periods)==1 else None
    limit=integer(a,"limit",20,1,50)
    offset=integer(a,"offset",0,0,MAX_OFFSET)
    local=a.get("include_local_unverified",False)
    if not isinstance(local,bool):
        raise RecoverableQueryError("invalid include_local_unverified")
    q=dict(dataset=ds,period=period,periods=periods,limit=limit,offset=offset,include_local_unverified=local)
    if "execution_sha256" in a:
        raise RecoverableQueryError("execution_sha256 requires pscp_execution")
    if "include_execution" in a:
        if tool != "contract" or type(a["include_execution"]) is not bool:
            raise RecoverableQueryError("include_execution requires a boolean on procurement_contract")
        q["include_execution"] = a["include_execution"]
    if "include_ute" in a:
        if tool != "contract" or type(a["include_ute"]) is not bool:
            raise RecoverableQueryError("include_ute requires a boolean on procurement_contract")
        q["include_ute"] = a["include_ute"]
    if tool=="coverage":
        q["inspected_periods"]=coverage_scope(periods)
    if tool in ("contract","evidence"):
        q["source_id"]=string(a,"source_id",True)
    if tool=="evidence":
        sha=a.get("version_sha256")
        if not isinstance(sha,str) or not re.fullmatch(r"[a-f0-9]{64}",sha):
            raise RecoverableQueryError(
                "version_sha256 must be the full 64-character lowercase hexadecimal hash; "
                "no abbreviations. Call procurement_contract with dataset and source_id to "
                "retrieve the exact version_sha256, then retry procurement_evidence.")
        q["version_sha256"]=sha
    if tool=="search":
        q["title"]=string(a,"title",maxlen=200)
        q["nuts"]=string(a,"execution_nuts",maxlen=5)
        if q["nuts"] and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{1,3}",q["nuts"]):
            raise RecoverableQueryError("invalid execution_nuts")
        q["folder_id"]=string(a,"folder_id",maxlen=200)
        if type(a.get("modifications_only", False)) is not bool:
            raise RecoverableQueryError("modifications_only requires boolean")
        if a.get("modifications_only"):
            if len(periods) != 1 or local:
                raise RecoverableQueryError("modifications_only requires one official package")
            q["modifications_only"] = True
        if "winner_name" in a:
            from .winner_search import tokens
            name = string(a, "winner_name", True, 120)
            if len(tokens(name).replace(" ", "")) < 3 or len(periods) != 1 or q.get("modifications_only"):
                raise RecoverableQueryError("winner_name needs three letters or digits, one package and no modifications_only")
            q["winner_name"] = name
        if any(k in a for k in ("geo_area","geo_city","geo_role")):
            from .geography import validate
            q["geo_role"] = string(a, "geo_role", True, 9)
            q["geo_area"] = string(a, "geo_area", True, 4)
            if "geo_city" in a:
                q["geo_city"] = string(a, "geo_city", True, 100)
            validate(q, RecoverableQueryError)
        if not any((q.get("geo_area"),q.get("winner_name"),q["title"],q["nuts"],q["folder_id"],q.get("modifications_only"))):
            raise RecoverableQueryError("supply at least one search filter")
    if tool=="party":
        q["scheme"]=string(a,"scheme",True,50)
        q["identifier"]=string(a,"identifier",True,200)
        q["role"]=a.get("role","both")
        if q["role"] not in ("buyer","winner","both"):
            raise RecoverableQueryError("invalid role")
    from . import local_contrast
    local_contrast.validate(tool, a, q)
    if "cursor" in a:
        if tool not in CURSOR_TOOLS or offset:
            raise RecoverableQueryError("cursor is supported for search/party only; omit offset")
        q["cursor"]=string(a,"cursor",True,32000)
        q["after"]=decode_cursor(tool,q,q["cursor"])
    return q

def scope(q):
    where = ["b.dataset_id=%s","b.parser_version=%s","b.status='processed'"]
    args = [q["dataset"],PARSER_VERSION]
    if q["periods"]:
        where.append("b.period=ANY(%s)")
        args.append(q["periods"])
    if not q["include_local_unverified"]:
        where.append("b.acquisition_mode='official'")
    return " AND ".join(where),args

def build(tool,q,index=None):
    cond,params=scope(q)
    if q.get("modifications_only"):
        if index is None:
            raise RecoverableQueryError("execution index unavailable")
        cond += " AND b.archive_sha256=%s"
        params.append(index[0]["archive_sha256"])
    if tool=="coverage":
        # Include failed and local batches for transparency, regardless of search availability.
        return ("""SELECT period, status, acquisition_mode, parser_version, archive_sha256,
             rows_seen, rows_warned, error_kind, observed_at,
             (SELECT prior.archive_sha256 FROM procurement.batch prior
              WHERE prior.batch_id=b.supersedes_batch_id) AS previous_archive_sha256,
             (SELECT newer.archive_sha256 FROM procurement.batch newer
              WHERE newer.supersedes_batch_id=b.batch_id AND newer.status='processed') AS superseded_by_sha256,
             review_sha256, receipt_sha256, evidence_sha256, accepted_at
             FROM procurement.batch b WHERE dataset_id=%s AND period=ANY(%s)
             ORDER BY observed_at DESC,batch_id DESC LIMIT %s OFFSET %s""",
                [q["dataset"],q["inspected_periods"],q["limit"]+1,q["offset"]])
    if tool=="evidence":
        return ("""SELECT b.period,b.source_url,b.archive_sha256,b.archive_size,b.acquisition_mode,
                 b.parser_version,o.member,o.ordinal,b.observed_at,
                 (SELECT prior.archive_sha256 FROM procurement.batch prior
                  WHERE prior.batch_id=b.supersedes_batch_id) AS previous_archive_sha256,
                 b.review_sha256,b.receipt_sha256,b.evidence_sha256,b.accepted_at
                 FROM procurement.occurrence o JOIN procurement.batch b ON b.batch_id=o.batch_id
                 WHERE """+cond+""" AND o.dataset_id=b.dataset_id AND o.parser_version=b.parser_version
                 AND o.source_id=%s AND o.content_sha256=%s
                 ORDER BY b.period,b.batch_id,o.member,o.ordinal LIMIT %s OFFSET %s""",
                params+[q["source_id"],q["version_sha256"],q["limit"]+1,q["offset"]])
    sql = """SELECT r.source_id,r.content_sha256 AS version_sha256,r.source_updated_at,r.folder_id,r.status_code,
             r.payload->>'record_kind' AS record_kind, r.payload->>'title' AS title,
             r.payload->>'url' AS source_url, r.payload->'buyer' AS buyer,
             r.payload->'project' AS project,r.payload->'lots' AS lots,r.payload->'results' AS results,
             r.payload->'warnings' AS warnings
             """
    if index:
        # Drive point lookups from the pinned occurrences, never a scan of all versions.
        sql += """FROM procurement.batch b
            CROSS JOIN jsonb_to_recordset(%s::jsonb) AS k(sha text,member text,ordinal integer)
            CROSS JOIN LATERAL (
                SELECT o.source_id FROM procurement.occurrence o
                WHERE o.batch_id=b.batch_id AND o.member=k.member AND o.ordinal=k.ordinal
                  AND o.dataset_id=b.dataset_id AND o.parser_version=b.parser_version
                  AND o.content_sha256=k.sha LIMIT 1
            ) occurrence
            CROSS JOIN LATERAL (
                SELECT v.* FROM procurement.record_version v
                WHERE v.dataset_id=b.dataset_id AND v.source_id=occurrence.source_id
                  AND v.content_sha256=k.sha AND v.parser_version=b.parser_version LIMIT 1
            ) r WHERE """ + cond
        params = [json.dumps(index[1])] + params
    else:
        cond += " AND o.dataset_id=r.dataset_id AND o.source_id=r.source_id AND o.content_sha256=r.content_sha256 AND o.parser_version=r.parser_version"
        sql += """FROM procurement.record_version r WHERE r.dataset_id=%s AND r.parser_version=%s
             AND EXISTS (SELECT 1 FROM procurement.occurrence o JOIN procurement.batch b ON b.batch_id=o.batch_id
             WHERE """+cond+")"
        params=[q["dataset"],PARSER_VERSION]+params
    if tool=="contract":
        sql+=" AND r.source_id=%s"
        params.append(q["source_id"])
    else:
        sql+=" AND r.payload->>'record_kind'='contract'"
    if tool=="search":
        if q["title"]:
            sql+=" AND strpos(lower(coalesce(r.payload->>'title','')),lower(%s))>0"
            params.append(q["title"])
        if q["folder_id"]:
            sql+=" AND r.folder_id=%s"
            params.append(q["folder_id"])
        if q["nuts"]:
            loc={"execution_locations":[{"country_subentity_code":q["nuts"]}]}
            sql+=" AND (r.payload @> %s::jsonb OR r.payload @> %s::jsonb)"
            params.extend([json.dumps({"project":loc}),json.dumps({"lots":[loc]})])
    if tool=="party":
        ident={"identifiers":[{"scheme":q["scheme"],"value":q["identifier"]}]}
        parts=[]
        if q["role"] in ("buyer","both"):
            parts.append("r.payload @> %s::jsonb")
            params.append(json.dumps({"buyer":ident}))
        if q["role"] in ("winner","both"):
            parts.append("r.payload @> %s::jsonb")
            params.append(json.dumps({"results":[{"winners":[ident]}]}))
        sql+=" AND ("+" OR ".join(parts)+")"
    if q.get("after"):
        updated,source_id,sha=q["after"]
        if updated is None:
            sql+=" AND r.source_updated_at IS NULL AND (r.source_id,r.content_sha256) > (%s,%s)"
            params.extend([source_id,sha])
        else:
            sql+=(" AND (r.source_updated_at < %s OR r.source_updated_at IS NULL OR "
                  "(r.source_updated_at = %s AND (r.source_id,r.content_sha256) > (%s,%s)))")
            params.extend([updated,updated,source_id,sha])
    if q.get("geo_area"):
        from .geography import scoped, WINNER_SCOPE
        sql = scoped(sql, params, q)
        if not q.get("winner_name"):
            return sql+" ORDER BY v.source_updated_at DESC NULLS LAST,v.source_id,v.version_sha256 LIMIT %s OFFSET %s", params+[q["limit"]+1,q["offset"]]
    if q.get("winner_name"):
        from .winner_search import MATCHES, tokens
        template = MATCHES.replace("{locations}", ", v.matched_locations" if q.get("geo_area") else "")
        template = template.replace("{place_filter}", WINNER_SCOPE if q.get("geo_area") else "")
        return template.replace("{scoped}",sql), params+[" "+tokens(q["winner_name"])+" ",q["limit"]+1,q["offset"]]
    sql+=" ORDER BY r.source_updated_at DESC NULLS LAST,r.source_id,r.content_sha256 LIMIT %s OFFSET %s"
    return sql,params+[q["limit"]+1,q["offset"]]

def query(conn,tool,q):
    index = None
    if q.get("modifications_only"):
        from .execution_index import candidates
        try:
            index = candidates(q)
        except (ValueError, KeyError, TypeError, OSError, AttributeError, RecursionError):
            raise RecoverableQueryError("execution index unavailable or package not indexed; coverage unknown") from None
    sql,params=build(tool,q,index)
    summary=None
    with conn:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            cur.execute("SET LOCAL statement_timeout = '8000ms'")
            if tool=="coverage":
                # Aggregate all relevant batch statuses, independent of page size/offset.
                cur.execute("""SELECT period,
                    count(*) FILTER (WHERE parser_version=%s AND acquisition_mode='official' AND status='processed'),
                    count(*) FILTER (WHERE parser_version=%s AND acquisition_mode='official' AND status='failed'),
                    count(*) FILTER (WHERE parser_version=%s AND acquisition_mode='official' AND status='processing'),
                    count(*) FILTER (WHERE parser_version=%s AND acquisition_mode='local_unverified' AND status='processed'),
                    count(*) FILTER (WHERE parser_version<>%s)
                    FROM procurement.batch WHERE dataset_id=%s AND period=ANY(%s)
                    GROUP BY period""",[PARSER_VERSION]*5+[q["dataset"],q["inspected_periods"]])
                summary=coverage_summary(q,cur.fetchall())
            if index:
                item = index[0]
                cur.execute("""SELECT 1 FROM procurement.batch WHERE dataset_id=%s AND period=%s
                            AND parser_version=%s AND archive_sha256=%s AND rows_seen=%s
                            AND status='processed' AND acquisition_mode='official'""",
                            (q["dataset"], q["period"], PARSER_VERSION,
                             item["archive_sha256"], item["counts"]["observations"]))
                if not cur.fetchone():
                    raise RecoverableQueryError("indexed package not verified; coverage unknown")
            cur.execute(sql,params)
            columns=[d[0] for d in cur.description]
            rows=[dict(zip(columns,x)) for x in cur.fetchall()]
            if tool == "contract" and q.get("include_execution"):
                from .execution import attach
                attach(cur, q, rows[:q["limit"]])
            if tool == "contract" and q.get("include_ute"):
                from . import ute
                events, status = ute.verified_events(cur, q, rows[:q["limit"]])
                for row in rows[:q["limit"]]:
                    ute.annotate(row, events, status)
    more=len(rows)>q["limit"]
    rows=rows[:q["limit"]]
    # Keep response size predictable without dropping records silently.
    total=0
    bounded=[]
    for row in rows:
        if q.get("winner_name"):
            from .analytics import corporate_number
            for match in row["matched_winners"]:
                match["valid_control"] = corporate_number(match["identifiers"][0]["value"])
        size=len(json.dumps(row,default=str,ensure_ascii=False).encode())
        if size>128000 and not bounded:
            raise RecoverableQueryError("record exceeds response budget; narrow query")
        if total+size>128000:
            more=True
            break
        total+=size
        bounded.append(row)
    applied={("execution_nuts" if k=="nuts" else k):v for k,v in q.items() if k not in ("after","cursor")}
    if tool=="coverage":
        # Coverage deliberately reports failed and local batches, regardless of the flag.
        applied.pop("include_local_unverified")
        applied["acquisition_modes"]="all"
    result={"dataset":q["dataset"],"period":q["period"],"periods":q["periods"],"parser_version":PARSER_VERSION,
            "applied_filters":applied,
            "coverage_status":"unknown","note":NOTE,"rows":bounded,"count":len(bounded),
            "has_more":more,"next_offset":q["offset"]+len(bounded) if more else None}
    if q.get("geo_area"):
        result["note"] += (" Ubicación publicada del comprador por código postal español."
                           if q["geo_role"] == "buyer" else
                           " Lugar de ejecución declarado en proyecto o lote. No extender a los demás lotes.")
        result["note"] += " Se excluyen ubicaciones sin datos suficientes. La localidad no acredita código municipal."
    if q.get("winner_name"):
        result["note"] += (" Candidatas por palabras de la denominación. Solo ganadoras con un identificador"
                           " NIF o CIF de formato SA/SL. valid_control comprueba el dígito, no la identidad."
                           " Consultar la versión original antes de atribuir importes.")
    # The legacy offset remains supported; cursor continuation can go beyond its cap.
    next_offset=q["offset"]+len(bounded) if more and not q.get("cursor") else None
    result["next_offset"]=next_offset if next_offset is not None and next_offset<=MAX_OFFSET else None
    if tool in CURSOR_TOOLS:
        next_cursor=encode_cursor(tool,q,bounded[-1]) if more else None
        result["next_cursor"]=next_cursor
        if next_cursor:
            next_args={k:v for k,v in applied.items() if k not in ("period","offset") and v is not None}
            next_args["cursor"]=next_cursor
            result["next_arguments"]=next_args
        else:
            result["next_arguments"]=None
        result["pagination_note"]="Use next_arguments unchanged until has_more=false. Pages are not a shared database snapshot; imports between calls may change results. Versions are not unique awards."
    elif more and result["next_offset"] is None:
        result["pagination_note"]="Offset limit reached; narrow the query. Results are incomplete."
    if index:
        result["execution_scope"] = dict(archive_sha256=index[0]["archive_sha256"],
            snapshot=os.environ["EXECUTION_INDEX_SHA256"], counts_before_filters=index[0]["counts"],
            note="Solo versiones con ContractModification del paquete indicado. Puede incluir prórrogas. "
                 "No sumar nodos o versiones ni inferir sobrecostes. Para comprobar cada versión usar "
                 "procurement_contract con dataset, period, source_id e include_execution=true.")
    if tool == "party" and "accounts_year" in q:
        from .local_contrast import compare
        try:
            result["local_contrast"] = compare(q, bounded)
        except (ValueError, KeyError, TypeError, OSError, ImportError):
            result["local_contrast"] = dict(status="unavailable", coverage="unknown")
    if summary is not None:
        result["coverage_summary"]=summary
    return result

def main(tool):
    request_id=""
    conn=None
    try:
        try:
            request=json.loads(sys.stdin.read(100000))
        except json.JSONDecodeError:
            raise RecoverableQueryError("invalid request JSON") from None
        if not isinstance(request,dict):
            raise RecoverableQueryError("invalid request")
        request_id=request.get("request_id","")
        args = request.get("arguments", {})
        if tool == "contract" and isinstance(args, dict) and args.get("dataset") in ("local_minor", "rpc_cat"):
            if args["dataset"] == "rpc_cat":
                from .rpc_cat import lookup
            else:
                from .local_register import lookup
            data = lookup(args)
            print(json.dumps(dict(success=True, request_id=request_id, structured_content=data,
                                  content=[dict(type="text", text=json.dumps(data, ensure_ascii=False))])))
            return
        if tool == "contract" and isinstance(args, dict) and ("compare_dataset" in args or "compare_source_id" in args):
            raise RecoverableQueryError("compare fields require local_minor")
        calendar = None
        if tool == "contract" and isinstance(args, dict) and any(k.startswith("calendar_") for k in args):
            from . import institutional
            calendar = institutional.options(args, "pscp" if args.get("dataset") == "pscp_execution" else "contract")
            args = {k: v for k, v in args.items() if k not in institutional.FIELDS}
        if tool == "contract" and isinstance(args, dict) and args.get("dataset") == "pscp_execution":
            from .pscp import lookup
            data = dict(lookup(args), execution_scope="pscp_publication")
            if calendar:
                institutional.attach(data, calendar)
            print(json.dumps(dict(success=True, request_id=request_id, structured_content=data,
                                  content=[dict(type="text", text=json.dumps(data, ensure_ascii=False))])))
            return
        q=shape(tool,args)
        dsn=os.environ.get("PROCUREMENT_READ_DATABASE_URL")
        if not dsn:
            result={"success":False,"request_id":request_id,"error":{"code":"NOT_CONFIGURED","message":"Procurement read-only database is not configured"}}
        else:
            import psycopg2
            conn=psycopg2.connect(dsn,connect_timeout=5)
            data=query(conn,tool,q)
            if calendar:
                institutional.attach(data, calendar)
            if tool == "contract" and q.get("include_execution"):
                data["execution_scope"] = "codice_selected_occurrences"
            result={"success":True,"request_id":request_id,
                    "content":[{"type":"text","text":json.dumps(data,ensure_ascii=False,default=str)}],
                    "structured_content":data}
    except RecoverableQueryError as exc:
        result={"success":False,"request_id":request_id,"error":{"code":"INVALID_ARGUMENTS","message":str(exc)}}
    except Exception:
        result={"success":False,"request_id":request_id,"error":{"code":"QUERY_FAILED","message":"Procurement query unavailable; check configured read-only database and schema"}}
    finally:
        if conn:
            conn.close()
    print(json.dumps(result,ensure_ascii=False,default=str))
