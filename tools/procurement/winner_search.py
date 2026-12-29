"""Names are discovery keys, never party identifiers."""
import re

# Same character boundaries in PostgreSQL and Python, including Ñ distinct from N.
def tokens(text):
    folded = text.lower().translate(str.maketrans("áéíóúü", "aeiouu"))
    words = re.sub("[^a-zñ0-9]+", " ", folded).strip()
    return re.sub(r"(?:^| )(?:s ?[al](?: ?u)?|sociedad limitada|sociedad anonima)$", "", words)


# Run only over in-scope versions. Keep one result per version even with several
# lots. Never project unrelated co-winners or imply their award belongs to a match.
MATCHES = """
SELECT v.source_id, v.version_sha256, v.source_updated_at, v.folder_id, v.status_code,
       v.record_kind, v.title, v.source_url, v.buyer{locations}, hits.matched_winners
FROM ({scoped} OFFSET 0) v
CROSS JOIN LATERAL (
 SELECT jsonb_agg(jsonb_build_object(
   'name', w->>'name', 'identifiers', w->'identifiers', 'lot_id', outcome->'lot_id',
   'result_index', ri, 'winner_index', wi) ORDER BY ri,wi) AS matched_winners
 FROM jsonb_array_elements(v.results) WITH ORDINALITY AS a(outcome,ri)
 CROSS JOIN LATERAL jsonb_array_elements(outcome->'winners') WITH ORDINALITY AS z(w,wi)
 WHERE jsonb_array_length(w->'identifiers')=1
   AND w->'identifiers'->0->>'scheme' IN ('NIF','CIF')
   AND w->'identifiers'->0->>'value' ~ '^[AB][0-9]{8}$'
   {place_filter}
   AND strpos(' ' || regexp_replace(translate(lower(w->>'name'),'áéíóúü','aeiouu'),
                                    '[^a-zñ0-9]+',' ','g') || ' ', %s)>0
) hits
WHERE hits.matched_winners IS NOT NULL
ORDER BY v.source_updated_at DESC NULLS LAST,v.source_id,v.version_sha256 LIMIT %s OFFSET %s
"""
