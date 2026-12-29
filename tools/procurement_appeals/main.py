"""Jurisdiction-scoped exact lookups of reviewed administrative decisions."""
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.documents import project
from audit_reports import reviewed
from audit_reports.source import check
from procurement_appeals.source import APPEAL_PATTERNS, BODIES, NUMBER, PADDED_NUMBER, VERSION


def query(path, args):
    fields = {"resolution", "appeal", "folder"}
    check(isinstance(args, dict) and not set(args) - fields - {"tribunal", "lot", "offset"}
          and len(fields & args.keys()) == 1, "Indica tribunal y solo resolution, appeal o folder")
    tribunal = args.get("tribunal")
    check(isinstance(tribunal, str) and tribunal in BODIES, "Tribunal no admitido")
    field = next(iter(fields & args.keys()))
    value = args[field]
    pattern = PADDED_NUMBER if tribunal == "oarc" else NUMBER
    if field == "appeal":
        pattern = APPEAL_PATTERNS.get(tribunal, NUMBER)
    check(isinstance(value, str) and 1 <= len(value) <= 120 and value.strip()
          and (field == "folder" or re.fullmatch(pattern, value)), "Referencia inválida")
    if "lot" in args:
        check(isinstance(args["lot"], str) and re.fullmatch(r"[0-9]{1,6}", args["lot"]), "Lote inválido")

    def selected(key, meta):
        body, number = key.split(":")
        return (body == tribunal and (number if field == "resolution" else meta[field]) == value
                and ("lot" not in args or args["lot"] == meta["lot"]))

    result = dict(source=tribunal + ".recursos", filters=args, parser=VERSION,
                  scope="Muestra parcial de resoluciones administrativas. Expediente candidato hasta contrastar "
                        "órgano, lote y versión. No equiparar con un identificador PLACSP. El fallo principal y "
                        "la pretensión subsidiaria se informan por separado. Levantar la suspensión no implica "
                        "estimar el recurso. Sin seguimiento judicial ni prueba de ejecución o adjudicación final.")
    key = tribunal + ":" + value if field == "resolution" and "lot" not in args else None
    notes = []
    rows, status, missing = reviewed.read(path, "appeals", VERSION, selected, header_key=key, orders_out=notes)
    if rows and rows[0].get("verification") == "header_only":
        result.update(parser=rows[0]["parser"], scope=rows[0]["limits"] + " Muestra parcial.")
    elif key is None:
        result["scope"] += " La búsqueda por lote, recurso o expediente excluye las cabeceras automáticas."
    if notes and not args.get("offset", 0):
        result.update(document_reviews=notes[:10], reviews_truncated=len(notes) > 10)
        result["scope"] += (" document_reviews cita decisiones independientes. status y local_matches se refieren "
                            "al original. Una aclaración denegada no rectifica el fallo.")
    return reviewed.page(result, rows, status, missing, args.get("offset", 0))


if __name__ == "__main__":
    req = json.load(sys.stdin)
    try:
        data = project("procurement_appeals", lambda a: query(os.environ.get("APPEALS_ARCHIVE"), a), req.get("arguments"))
        out = dict(success=True, content=[dict(type="text", text=json.dumps(data, ensure_ascii=False))])
    except ValueError as exc:
        out = dict(success=False, error=dict(code="INVALID_ARGUMENT", message=str(exc)))
    print(json.dumps(dict(out, request_id=req.get("request_id", ""))))
