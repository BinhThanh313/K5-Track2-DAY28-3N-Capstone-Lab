#!/bin/bash
# services/pipeline/scripts/verify_docs.sh · tự kiểm tài liệu -> Qdrant (CP3 mục 5, lọc vai trò).
# Chạy từ thư mục gốc repo:  make docs-verify   (in ra stdout -> evidence/cp3-qdrant.txt)
set -euo pipefail
export MSYS_NO_PATHCONV=1

COMPOSE="${COMPOSE:-docker compose}"
URL="http://127.0.0.1:28116"
TOKEN="$(grep '^PIPELINE_TOKEN=' .env | cut -d= -f2-)"
step() { curl -sS -X POST -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
              -d "{\"airflow_run_id\":\"docs__$1__$(date +%s)\"}" "$URL/steps/$1"; echo; }

echo "# CP3 · Tài liệu -> Qdrant"
echo "thời điểm: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "embedding: $($COMPOSE exec -T pipeline printenv EMBED_URL)"
echo

echo "## 1. Chạy các bước docs_* (lần 2 phải không embed lại)"
for s in docs_bronze docs_silver docs_contract docs_embed; do echo "  $(step $s)"; done
echo "  lần 2: $(step docs_embed)"
echo

echo "## 2. Qdrant bật API key"
echo "  không có api-key -> HTTP $(curl -s -o .work/q401.json -w '%{http_code}' http://127.0.0.1:28107/collections)"
echo

echo "## 3-5. Collection, tìm kiếm ngữ nghĩa, lọc vai trò TRONG truy vấn"
$COMPOSE exec -T pipeline python - <<'PY'
import httpx
from app import config, lake, qdrant

FAIL = []
def check(name, ok):
    print(f"  => {'OK' if ok else 'FAIL'}: {name}")
    if not ok: FAIL.append(name)

ALLOWED = {"viewer": ["viewer"], "analyst": ["viewer", "analyst"], "admin": ["viewer", "analyst", "admin"],
           "research": ["viewer", "analyst"]}
c = httpx.Client(base_url=config.QDRANT_URL, headers={"api-key": config.QDRANT_API_KEY}, timeout=30)
col = config.QDRANT_COLLECTION

info = c.get(f"/collections/{col}").json()["result"]
silver = lake.read("silver/documents").num_rows
print(f"  collection {col}: {info['config']['params']['vectors']}, points={info['points_count']}, "
      f"payload index={sorted(info['payload_schema'])}, silver/documents={silver}")
check("384 chiều, cosine, 1 point mỗi tài liệu, có index doc_id/category/min_role",
      info["config"]["params"]["vectors"] == {"size": 384, "distance": "Cosine"}
      and info["points_count"] == silver and {"doc_id", "category", "min_role"} <= set(info["payload_schema"]))

def search(text, role, limit=4, category=None):
    must = [{"key": "min_role", "match": {"any": ALLOWED[role]}}]
    if category:
        must.append({"key": "category", "match": {"value": category}})
    body = {"query": qdrant.embed([text])[0], "limit": limit, "with_payload": ["doc_id", "title", "min_role", "category"],
            "filter": {"must": must}}
    return c.post(f"/collections/{col}/points/query", json=body).json()["result"]["points"]

print()
q = "Ai được phê duyệt hạn mức tín dụng?"
print(f"  Tìm: \"{q}\" (vai trò viewer)")
hits = search(q, "viewer")
for h in hits:
    p = h["payload"]
    print(f"    {h['score']:.3f}  {p['doc_id']:<15} [{p['category']}/{p['min_role']}] {p['title']}")
check("kết quả đầu là tài liệu tín dụng", hits and hits[0]["payload"]["category"] == "credit")

print()
print("  Lọc vai trò (truy vấn mọi tài liệu, limit 100):")
for role in ("viewer", "analyst", "admin", "research"):
    seen = search("chính sách", role, limit=100)
    roles = sorted({h["payload"]["min_role"] for h in seen})
    print(f"    {role:<9} thấy {len(seen):>2} tài liệu, min_role ∈ {roles}")
    check(f"{role} chỉ thấy min_role ∈ {ALLOWED[role]}", set(roles) <= set(ALLOWED[role]))

print()
q2 = "chấm điểm rủi ro tín dụng nội bộ"
v_ids = [h["payload"]["doc_id"] for h in search(q2, "viewer", limit=5)]
a_ids = [h["payload"]["doc_id"] for h in search(q2, "analyst", limit=5)]
print(f"  \"{q2}\": viewer -> {v_ids}")
print(f"  \"{q2}\": analyst -> {a_ids}")
analyst_docs = [d["doc_id"] for d in lake.read("silver/documents").to_pylist() if d["min_role"] == "analyst"]
check("viewer không thấy tài liệu analyst nào; analyst thấy", not set(v_ids) & set(analyst_docs) and set(a_ids) & set(analyst_docs))

print()
print("  get_document (scroll theo doc_id + min_role): tài liệu analyst với vai trò viewer")
doc = analyst_docs[0]
def get_document(doc_id, role):
    body = {"limit": 1, "with_payload": ["doc_id", "title"], "filter": {"must": [
        {"key": "doc_id", "match": {"value": doc_id}}, {"key": "min_role", "match": {"any": ALLOWED[role]}}]}}
    return c.post(f"/collections/{col}/points/scroll", json=body).json()["result"]["points"]
print(f"    viewer  {doc}: {len(get_document(doc, 'viewer'))} point (-> 'không tìm thấy')")
print(f"    analyst {doc}: {len(get_document(doc, 'analyst'))} point")
check("viewer không lấy được tài liệu analyst bằng mã", not get_document(doc, "viewer") and get_document(doc, "analyst"))

print()
print("=> Qdrant OK" if not FAIL else f"=> FAIL: {FAIL}")
raise SystemExit(1 if FAIL else 0)
PY
echo
echo "Ghi chú: embed-stub là feature hashing theo từ (không phải mô hình ngữ nghĩa). Mục tìm kiếm"
echo "cần chạy lại với vllm-embedding thật của vai B sau khi tích hợp (chỉ đổi EMBED_URL)."
