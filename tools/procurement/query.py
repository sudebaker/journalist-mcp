"""Read-only, version-aware procurement queries. Never performs a download."""
import json
import os
import re
import sys
from . import PARSER_VERSION
from .catalog import DATASETS

CONTRACT_DATASETS = tuple(k for k,v in DATASETS.items() if v.kind == "atom_zip")
NOTE = "Records are published observations, not a complete census. Multiple versions or withdrawals can share a source ID. Missing results do not prove absence."

def string(args,key,required=False,maxlen=2500):
    v=args.get(key)
    if v is None and not required:
        return None
    if not isinstance(v,str) or not v.strip() or len(v)>maxlen or "\x00" in v:
        raise ValueError(f"invalid {key}")
    return v.strip()

def integer(args,key,default,low,high):
    v=args.get(key,default)
    if isinstance(v,bool) or not isinstance(v,int) or not low<=v<=high:
        raise ValueError(f"invalid {key}")
    return v

def shape(tool,a):
    if not isinstance(a,dict):
        raise ValueError("arguments must be object")
    ds=string(a,"dataset",required=True,maxlen=64)
    if ds not in (DATASETS if tool=="coverage" else CONTRACT_DATASETS):
        raise ValueError("unknown dataset; use "+", ".join(DATASETS if tool=="coverage" else CONTRACT_DATASETS))
    period=string(a,"period",required=tool in ("coverage","search","party"),maxlen=8)
    if period:
        DATASETS[ds].package(period)
    limit=integer(a,"limit",20,1,50)
    offset=integer(a,"offset",0,0,10000)
    local=a.get("include_local_unverified",False)
    if not isinstance(local,bool):
        raise ValueError("invalid include_local_unverified")
    q=dict(dataset=ds,period=period,limit=limit,offset=offset,include_local_unverified=local)
    if tool in ("contract","evidence"):
        q["source_id"]=string(a,"source_id",True)
    if tool=="evidence":
        sha=string(a,"version_sha256",True,64)
        if not re.fullmatch(r"[a-f0-9]{64}",sha):
            raise ValueError("invalid version_sha256")
        q["version_sha256"]=sha
    if tool=="search":
        q["title"]=string(a,"title",maxlen=200)
        q["nuts"]=string(a,"execution_nuts",maxlen=5)
        if q["nuts"] and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{1,3}",q["nuts"]):
            raise ValueError("invalid execution_nuts")
        q["folder_id"]=string(a,"folder_id",maxlen=200)
        if not any((q["title"],q["nuts"],q["folder_id"])):
            raise ValueError("supply at least one search filter")
    if tool=="party":
        q["scheme"]=string(a,"scheme",True,50)
        q["identifier"]=string(a,"identifier",True,200)
        q["role"]=a.get("role","both")
        if q["role"] not in ("buyer","winner","both"):
            raise ValueError("invalid role")
    return q

def scope(q):
    where = ["b.dataset_id=%s","b.parser_version=%s","b.status='processed'"]
    args = [q["dataset"],PARSER_VERSION]
    if q["period"]:
        where.append("b.period=%s")
        args.append(q["period"])
    if not q["include_local_unverified"]:
        where.append("b.acquisition_mode='official'")
    return " AND ".join(where),args

def build(tool,q):
    cond,params=scope(q)
    if tool=="coverage":
        # Include failed and local batches for transparency, regardless of search availability.
        return ("""SELECT period, status, acquisition_mode, parser_version, archive_sha256,
             rows_seen, rows_warned, error_kind, observed_at FROM procurement.batch
             WHERE dataset_id=%s AND period=%s ORDER BY observed_at DESC,batch_id DESC LIMIT %s OFFSET %s""",
                [q["dataset"],q["period"],q["limit"]+1,q["offset"]])
    if tool=="evidence":
        return ("""SELECT b.period,b.source_url,b.archive_sha256,b.archive_size,b.acquisition_mode,
                 b.parser_version,o.member,o.ordinal,b.observed_at
                 FROM procurement.occurrence o JOIN procurement.batch b ON b.batch_id=o.batch_id
                 WHERE """+cond+""" AND o.dataset_id=b.dataset_id AND o.parser_version=b.parser_version
                 AND o.source_id=%s AND o.content_sha256=%s
                 ORDER BY b.period,b.batch_id,o.member,o.ordinal LIMIT %s OFFSET %s""",
                params+[q["source_id"],q["version_sha256"],q["limit"]+1,q["offset"]])
    # Choose only versions having a matching successful occurrence in the requested period.
    cond += " AND o.dataset_id=r.dataset_id AND o.source_id=r.source_id AND o.content_sha256=r.content_sha256 AND o.parser_version=r.parser_version"
    sql = """SELECT r.source_id,r.content_sha256 AS version_sha256,r.source_updated_at,r.folder_id,r.status_code,
             r.payload->>'record_kind' AS record_kind, r.payload->>'title' AS title,
             r.payload->>'url' AS source_url, r.payload->'buyer' AS buyer,
             r.payload->'project' AS project,r.payload->'lots' AS lots,r.payload->'results' AS results,
             r.payload->'warnings' AS warnings
             FROM procurement.record_version r WHERE r.dataset_id=%s AND r.parser_version=%s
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
    sql+=" ORDER BY r.source_updated_at DESC NULLS LAST,r.source_id,r.content_sha256 LIMIT %s OFFSET %s"
    return sql,params+[q["limit"]+1,q["offset"]]

def query(conn,tool,q):
    sql,params=build(tool,q)
    with conn:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("SET LOCAL statement_timeout = '8000ms'")
            cur.execute(sql,params)
            columns=[d[0] for d in cur.description]
            rows=[dict(zip(columns,x)) for x in cur.fetchall()]
    more=len(rows)>q["limit"]
    rows=rows[:q["limit"]]
    # Keep response size predictable without dropping records silently.
    total=0
    bounded=[]
    for row in rows:
        size=len(json.dumps(row,default=str,ensure_ascii=False).encode())
        if size>128000 and not bounded:
            raise ValueError("record exceeds response budget; narrow query")
        if total+size>128000:
            more=True
            break
        total+=size
        bounded.append(row)
    applied={("execution_nuts" if k=="nuts" else k):v for k,v in q.items()}
    if tool=="coverage":
        # Coverage deliberately reports failed and local batches, regardless of the flag.
        applied.pop("include_local_unverified")
        applied["acquisition_modes"]="all"
    return {"dataset":q["dataset"],"period":q["period"],"parser_version":PARSER_VERSION,
            "applied_filters":applied,
            "coverage_status":"unknown","note":NOTE,"rows":bounded,"count":len(bounded),
            "has_more":more,"next_offset":q["offset"]+len(bounded) if more else None}

def main(tool):
    request_id=""
    conn=None
    try:
        request=json.loads(sys.stdin.read(100000))
        if not isinstance(request,dict):
            raise ValueError("invalid request")
        request_id=request.get("request_id","")
        q=shape(tool,request.get("arguments",{}))
        dsn=os.environ.get("PROCUREMENT_READ_DATABASE_URL")
        if not dsn:
            result={"success":False,"request_id":request_id,"error":{"code":"NOT_CONFIGURED","message":"Procurement read-only database is not configured"}}
        else:
            import psycopg2
            conn=psycopg2.connect(dsn,connect_timeout=5)
            data=query(conn,tool,q)
            result={"success":True,"request_id":request_id,
                    "content":[{"type":"text","text":json.dumps(data,ensure_ascii=False,default=str)}],
                    "structured_content":data}
    except ValueError as exc:
        result={"success":False,"request_id":request_id,"error":{"code":"INVALID_ARGUMENTS","message":str(exc)}}
    except Exception:
        result={"success":False,"request_id":request_id,"error":{"code":"QUERY_FAILED","message":"Procurement query unavailable; check configured read-only database and schema"}}
    finally:
        if conn:
            conn.close()
    print(json.dumps(result,ensure_ascii=False,default=str))
