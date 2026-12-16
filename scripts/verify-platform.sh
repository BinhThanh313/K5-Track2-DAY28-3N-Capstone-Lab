#!/usr/bin/env bash
# Chủ sở hữu: B. Tự kiểm CP1 (core), CP4 (gateway/MCP), B5 (Langfuse).
# Ghi evidence/cp1-core.txt, evidence/cp4-gateway.txt, evidence/b5-langfuse.txt; mỗi file chỉ được ghi
# khi phần đó có kết quả thật (service không chạy -> SKIP, giữ file cũ). Không in bí mật. FAIL -> thoát 1.
set -uo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
COMPOSE="${COMPOSE:-docker compose}"
set -a; source .env; set +a

OUT_ALL="$(mktemp)"
fail=0
pass() { echo "[PASS] $1${2:+ | $2}"; }
bad()  { echo "[FAIL] $1${2:+ | $2}"; fail=1; }
skip() { echo "[SKIP] $1${2:+ | $2}"; }
running() { [[ "$($COMPOSE ps "$1" --format '{{.State}}' 2>/dev/null)" == running ]]; }
chk()  { if eval "$2" >/dev/null 2>&1; then pass "$1" "${3:-}"; else bad "$1" "${3:-}"; fi; }

{
  echo "# Tự kiểm platform · $(date -u +%Y-%m-%dT%H:%M:%SZ) · git $(git rev-parse --short HEAD 2>/dev/null)"
  echo
  echo "## Trạng thái container"
  $COMPOSE ps -a --format 'table {{.Service}}\t{{.Status}}\t{{.Ports}}'
  echo
  echo "## CP1 · Core (từ host)"
  chk "CP1 postgres pg_isready" "$COMPOSE exec -T postgres pg_isready -U postgres -d capstone"
  wal=$($COMPOSE exec -T postgres psql -U postgres -d capstone -tAc 'SHOW wal_level' | tr -d '\r')
  [[ "$wal" == logical ]] && pass "CP1 wal_level=logical" || bad "CP1 wal_level=logical" "$wal"
  ext=$($COMPOSE exec -T postgres psql -U postgres -d capstone -tAc "SELECT extversion FROM pg_extension WHERE extname='vector'" | tr -d '\r')
  [[ -n "$ext" ]] && pass "CP1 \\dx có vector" "$ext" || bad "CP1 \\dx có vector"
  dbs=$($COMPOSE exec -T postgres psql -U postgres -tAc "SELECT string_agg(datname, ',' ORDER BY datname) FROM pg_database WHERE datname IN ('capstone','airflow','litellm','langfuse','agent')" | tr -d '\r')
  [[ "$dbs" == agent,airflow,capstone,langfuse,litellm ]] && pass "CP1 đủ 5 database" "$dbs" || bad "CP1 đủ 5 database" "$dbs"
  roles=$($COMPOSE exec -T postgres psql -U postgres -tAc "SELECT count(*) FROM pg_roles WHERE rolname IN ('cdc','ingest','agent_app','airflow','litellm','langfuse','agent_state')" | tr -d '\r')
  [[ "$roles" == 7 ]] && pass "CP1 đủ 7 vai trò tối thiểu quyền" || bad "CP1 đủ 7 vai trò" "$roles"
  upd=$($COMPOSE exec -T postgres psql -U postgres -d capstone -tAc "SELECT has_table_privilege('agent_app','erp.credit_requests','UPDATE')" | tr -d '\r')
  [[ "$upd" == f ]] && pass "CP1 agent_app KHÔNG có UPDATE erp.credit_requests" || bad "CP1 agent_app có UPDATE"
  buckets=$($COMPOSE exec -T minio sh -c 'mc alias set l http://127.0.0.1:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null && mc ls l' 2>/dev/null | awk '{print $NF}' | tr -d '/\r' | sort | tr '\n' ',')
  [[ "$buckets" == *artifacts,* && "$buckets" == *lake,* && "$buckets" == *langfuse,* ]] && pass "CP1 MinIO 3 bucket" "$buckets" || bad "CP1 MinIO 3 bucket" "$buckets"
  code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:28107/collections)
  [[ "$code" == 401 ]] && pass "CP1 Qdrant thiếu api-key -> 401" || bad "CP1 Qdrant thiếu api-key" "$code"
  code=$(curl -s -o /dev/null -w '%{http_code}' -H "api-key: $QDRANT_API_KEY" http://127.0.0.1:28107/collections)
  [[ "$code" == 200 ]] && pass "CP1 Qdrant có api-key -> 200" || bad "CP1 Qdrant có api-key" "$code"
  vstate=$($COMPOSE ps vllm-embedding --format '{{.Health}}' 2>/dev/null)
  [[ "$vstate" == healthy ]] && pass "CP1 vllm-embedding healthy" || bad "CP1 vllm-embedding healthy" "${vstate:-không chạy}"
  vmodel=$($COMPOSE exec -T litellm python -c "import urllib.request,json; print(json.load(urllib.request.urlopen('http://vllm-embedding:8000/v1/models', timeout=5))['data'][0]['id'])" 2>/dev/null | tr -d '\r')
  [[ "$vmodel" == embed ]] && pass "CP1 vllm-embedding phục vụ model 'embed' (chỉ LiteLLM vào được mạng models)" || bad "CP1 vllm-embedding /v1/models" "$vmodel"
  bind=$(docker ps --filter "label=com.docker.compose.project=vin-day28" --format '{{.Ports}}' | tr ',' '\n' | grep -- '->' | grep -v '127.0.0.1:' | grep -v '^\s*$' || true)
  [[ -z "$bind" ]] && pass "CP1 mọi cổng publish bind 127.0.0.1" || bad "CP1 có cổng không bind 127.0.0.1" "$bind"
  echo
  echo "## CP1 (LiteLLM) + CP4 · Gateway, JWT, MCP (trong container mcp-data)"
  has_key=0; grep -qE '^LLM_API_KEY=[^[:space:]#]' .llm.env 2>/dev/null && has_key=1
  $COMPOSE exec -T -e VERIFY_LITELLM_KEY="$LITELLM_MASTER_KEY" -e HAS_LLM_KEY="$has_key" -e PYTHONWARNINGS=ignore \
    mcp-data python - < scripts/verify_platform.py || fail=1
  echo
  echo "## B5 · Langfuse"
  if ! running langfuse-web; then skip "B5 Langfuse" "langfuse-web không chạy"; else
  h=$(curl -s http://127.0.0.1:28109/api/public/health)
  [[ "$h" == *OK* ]] && pass "B5 Langfuse /api/public/health" "$h" || bad "B5 Langfuse health" "$h"
  n=$(curl -s -u "$LANGFUSE_PUBLIC_KEY:$LANGFUSE_SECRET_KEY" "http://127.0.0.1:28109/api/public/traces?limit=1" \
      | python -c "import json,sys; print(json.load(sys.stdin)['meta']['totalItems'])" 2>/dev/null)
  [[ "${n:-0}" -gt 0 ]] && pass "B5 Langfuse có trace (LiteLLM gửi lên)" "$n trace" || bad "B5 Langfuse có trace" "${n:-lỗi}"
  fi
  echo
  echo "## RAM (docker stats)"
  docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}' $(docker ps -q --filter label=com.docker.compose.project=vin-day28)
} 2>&1 | tee "$OUT_ALL"

mkdir -p evidence
PARTS="${VERIFY_PARTS:-CP1 CP4 B5}"   # vd. VERIFY_PARTS=B5 khi chỉ bật Langfuse (máy ít RAM)
write_part() {  # $1 = tiền tố (CP1|CP4|B5), $2 = file; chỉ ghi khi phần đó có PASS/FAIL
  [[ " $PARTS " == *" $1 "* ]] || return 0
  if grep -qE "^\[(PASS|FAIL)\] $1 " "$OUT_ALL"; then
    { head -1 "$OUT_ALL"; echo; grep -E "^\[(PASS|FAIL|SKIP)\] $1 " "$OUT_ALL"
      [[ "$1" == CP1 ]] && { echo; sed -n '/^## Trạng thái container/,/^$/p;/^## RAM/,$p' "$OUT_ALL"; }
    } > "$2"
    echo "-> $2"
  fi
}
write_part CP1 evidence/cp1-core.txt
write_part CP4 evidence/cp4-gateway.txt
write_part B5 evidence/b5-langfuse.txt
rm -f "$OUT_ALL"
exit $fail
