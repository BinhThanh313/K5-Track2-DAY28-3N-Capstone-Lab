#!/bin/bash
# services/pipeline/scripts/verify_cp3.sh · tự kiểm CP3 (lakehouse), in ra stdout -> evidence/cp3-lakehouse.txt
# Chạy từ thư mục gốc repo khi postgres, kafka, connect, minio, pipeline đang chạy:  make pipeline-verify
#
# DRIVER=manual  (mặc định): script tự gọi /steps/* theo thứ tự DAG.
# DRIVER=airflow           : chỉ sửa nguồn rồi CHỜ Airflow chạy DAG (giai đoạn 4), đo thời gian.
#
# Không hardcode mã khách: chọn bằng SQL. Cuối script trả dữ liệu nguồn về như cũ.
set -euo pipefail
export MSYS_NO_PATHCONV=1

COMPOSE="${COMPOSE:-docker compose}"
PYTHON="${PYTHON:-python}"
DRIVER="${DRIVER:-manual}"
URL="http://127.0.0.1:28116"
TOKEN="$(grep '^PIPELINE_TOKEN=' .env | cut -d= -f2-)"

psql() { $COMPOSE exec -T postgres psql -U postgres -d capstone -tAc "$1"; }
api()  { curl -sS -H "Authorization: Bearer $TOKEN" "$URL$1"; }
step() { curl -sS -o .work/step.json -w '%{http_code}' -X POST -H "Authorization: Bearer $TOKEN" \
              -H 'Content-Type: application/json' -d "{\"airflow_run_id\":\"cp3__$1__$(date +%s)\"}" "$URL/steps/$1"; }
jget() { $PYTHON -c "import json,sys; d=json.load(sys.stdin); print(eval(sys.argv[1], {}, {'d': d}))" "$1"; }
gold_version() { api /publication | jget 'd["gold_version"]'; }
fact() { api "/facts/$1" | jget "d.get('$2')"; }
af() { $COMPOSE exec -T airflow-scheduler airflow "$@" 2>/dev/null; }
table_rows() { api /tables | jget "[t['rows'] for t in d['tables'] if t['name']=='$1'][0]"; }

# Chạy bronze tới khi thấy sự kiện mới (CDC cần vài giây), rồi các bước còn lại.
# In mã HTTP từng bước; dừng ở bước lỗi giống Airflow (bước sau = upstream_failed).
run_dag() {
    if [[ "$DRIVER" == airflow ]]; then return 0; fi
    local code changed=False
    for _ in $(seq 1 30); do
        code=$(step bronze)
        changed=$(jget 'd.get("changed")' < .work/step.json)
        [[ "$changed" == True ]] && break
        sleep 1
    done
    echo "  bronze   -> HTTP $code changed=$changed"
    for s in silver contract gold publish; do
        code=$(step "$s")
        echo "  $s$(printf '%*s' $((8 - ${#s})) '') -> HTTP $code $(jget '{k: d[k] for k in ("changed","gold_version","checks","failed","error") if k in d}' < .work/step.json)"
        [[ "$code" == 200 ]] || { echo "  (dừng: các bước sau = upstream_failed)"; return 0; }
    done
}

# Chờ gold_version đổi khác $1 (dùng cho DRIVER=airflow), tối đa $2 giây
wait_gold_change() {
    local start=$SECONDS
    while (( SECONDS - start < $2 )); do
        [[ "$(gold_version)" != "$1" ]] && { echo "  gold_version đổi sau $((SECONDS - start)) giây"; return 0; }
        sleep 5
    done
    echo "  gold_version KHÔNG đổi sau $2 giây"
}

check() { if eval "$2"; then echo "  => OK: $1"; else echo "  => FAIL: $1"; FAILED=1; fi; }
FAILED=0
mkdir -p .work

echo "# CP3 · Lakehouse (driver=$DRIVER)"
echo "thời điểm: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo

echo "## 0. Trạng thái ban đầu"
run_dag >/dev/null
G0=$(gold_version)
echo "gold_version đã công bố: $G0"
api /tables | jget '"\n".join(f"  {t["name"]:<24} v{t["version"]:<4} {t["rows"]} dòng" for t in d["tables"])'
echo

echo "## 1. Sửa nguồn -> gold_version tăng, /facts đổi"
ACC=$(psql "SELECT id FROM crm.accounts WHERE credit_vnd >= 30000000 ORDER BY md5(id || 'cp3') LIMIT 1")
OLD=$(psql "SELECT credit_vnd FROM crm.accounts WHERE id='$ACC'")
BAD=$(psql "SELECT id FROM crm.accounts WHERE segment='sme' AND id <> '$ACC' ORDER BY md5(id || 'cap') LIMIT 1")
BAD_OLD=$(psql "SELECT credit_vnd FROM crm.accounts WHERE id='$BAD'")
TMP=""
# Luôn trả nguồn về như cũ, kể cả khi script dừng giữa chừng
restore() {
    psql "UPDATE crm.accounts SET credit_vnd=$OLD WHERE id='$ACC';
          UPDATE crm.accounts SET credit_vnd=$BAD_OLD WHERE id='$BAD';
          DELETE FROM crm.accounts WHERE id='${TMP:-none}'" >/dev/null || true
    run_dag >/dev/null 2>&1 || true
}
trap restore EXIT
NEW=$((OLD - 20000000))
psql "UPDATE crm.accounts SET credit_vnd=$NEW WHERE id='$ACC'" >/dev/null
echo "UPDATE $ACC credit_vnd $OLD -> $NEW"
T=$SECONDS; run_dag
[[ "$DRIVER" == airflow ]] && wait_gold_change "$G0" 180
G1=$(gold_version); F1=$(fact "$ACC" credit_vnd)
echo "gold_version $G0 -> $G1 ; /facts/$ACC credit_vnd = $F1 ($((SECONDS - T)) giây)"
check "gold_version tăng và /facts phản ánh giá trị mới" "[[ $G1 -gt $G0 && $F1 == $NEW ]]"
echo

echo "## 2. Hạn mức vượt trần phân khúc -> contract 422, Gold KHÔNG đổi, có quarantine; sửa lại -> công bố"
CAP=400000000
nfail() { af dags list-runs -d day28_lakehouse --state failed -o plain | grep -c '^day28' || true; }
[[ "$DRIVER" == airflow ]] && FAILS0=$(nfail)
psql "UPDATE crm.accounts SET credit_vnd=$((CAP + 50000000)) WHERE id='$BAD'" >/dev/null
echo "UPDATE $BAD (sme) credit_vnd $BAD_OLD -> $((CAP + 50000000)) (trần sme = $CAP)"
run_dag
if [[ "$DRIVER" == airflow ]]; then
    T=$SECONDS
    until [[ "$(nfail)" -gt "$FAILS0" ]] || (( SECONDS - T > 180 )); do sleep 5; done
    echo "  DAG đỏ sau $((SECONDS - T)) giây"
fi
if [[ "$DRIVER" == airflow ]]; then
    # Lượt DAG đỏ gần nhất: contract_check = failed, silver_to_gold/publish = upstream_failed
    RUN=$(af dags list-runs -d day28_lakehouse --state failed -o plain | grep '^day28' | head -1 | awk '{print $2}')
    echo "Airflow run đỏ: $RUN"
    af tasks states-for-dag-run day28_lakehouse "$RUN" -o plain | grep '^day28' | awk '{printf "  %-16s %s\n", $3, $4}'
    STATES=$(af tasks states-for-dag-run day28_lakehouse "$RUN" -o plain | grep '^day28' | awk '{print $3"="$4}' | tr '\n' ' ')
    check "contract_check failed, silver_to_gold upstream_failed" "[[ '$STATES' == *contract_check=failed* && '$STATES' == *silver_to_gold=upstream_failed* ]]"
fi
QINFO=$($COMPOSE exec -T pipeline python -c "
from app import lake
keys=sorted(lake.list_keys('quarantine/contract/'))
q=lake.get_json(keys[-1]) if keys else None
print(keys[-1] if keys else '-', sum(len(v['keys']) for v in q['violations']) if q else 0, ','.join(sorted({k for v in q['violations'] for k in v['keys']})) if q else '')")
read -r QKEY QROWS QIDS <<< "$QINFO"
echo "quarantine mới nhất: s3://lake/$QKEY -> $QROWS dòng vi phạm ($QIDS)"
check "có file quarantine chứa đúng khách vi phạm" "[[ '$QIDS' == *$BAD* ]]"
G2=$(gold_version); F2=$(fact "$BAD" credit_vnd)
REPORT=$(api /lineage/events?limit=50 | jget '[e["run"]["facets"].get("errorMessage",{}).get("message") for e in d["events"] if e["job"]["name"]=="pipeline.contract" and e["eventType"]=="FAIL"][:1]')
echo "gold_version vẫn = $G2 ; /facts/$BAD credit_vnd vẫn = $F2 ; lineage FAIL: $REPORT"
check "Gold giữ nguyên phiên bản đã công bố và giá trị cũ" "[[ $G2 == $G1 && $F2 == $BAD_OLD ]]"
# Giá trị sửa phải hợp lệ VÀ khác giá trị cũ, để thấy Gold được công bố lại
FIX=$CAP; [[ $BAD_OLD == "$CAP" ]] && FIX=$((CAP - 10000000))
psql "UPDATE crm.accounts SET credit_vnd=$FIX WHERE id='$BAD'" >/dev/null
echo "Sửa nguồn: UPDATE $BAD credit_vnd -> $FIX (không vượt trần, hợp lệ)"
run_dag
[[ "$DRIVER" == airflow ]] && wait_gold_change "$G2" 180
G3=$(gold_version); F3=$(fact "$BAD" credit_vnd)
echo "gold_version $G2 -> $G3 ; /facts/$BAD credit_vnd = $F3"
check "sau khi sửa, Gold được công bố lại" "[[ $G3 -gt $G2 && $F3 == $FIX ]]"
echo

echo "## 3. Xóa một khách -> biến mất khỏi Silver/Gold/serving"
TMP=$(psql "SELECT 'C-' || (max(substring(id from 3)::int) + 1) FROM crm.accounts")
psql "INSERT INTO crm.accounts (id, display_name, region, segment, status, credit_vnd)
      SELECT '$TMP', 'Công ty TNHH Kiểm thử CP3', region, 'sme', 'active', 100000000 FROM crm.accounts ORDER BY id LIMIT 1;
      INSERT INTO erp.orders (id, account_id, amount_vnd, status, ordered_at)
      SELECT 'O-' || (max(substring(id from 3)::int) + 1), '$TMP', 5000000, 'paid', now() FROM erp.orders;" >/dev/null
echo "Thêm khách tạm $TMP (+1 đơn paid)"
run_dag
[[ "$DRIVER" == airflow ]] && wait_gold_change "$G3" 180
echo "  /facts/$TMP confirmed_order_count = $(fact "$TMP" confirmed_order_count)"
G4=$(gold_version)
psql "DELETE FROM crm.accounts WHERE id='$TMP'" >/dev/null
echo "DELETE $TMP (ON DELETE CASCADE xóa luôn đơn)"
run_dag
[[ "$DRIVER" == airflow ]] && wait_gold_change "$G4" 180
CODE=$(curl -s -o .work/cp3-404.json -w '%{http_code}' -H "Authorization: Bearer $TOKEN" "$URL/facts/$TMP")
SERV=$(psql "SELECT count(*) FROM serving.account_features WHERE account_id='$TMP'")
echo "GET /facts/$TMP -> HTTP $CODE ; serving.account_features có $SERV dòng"
check "khách đã xóa biến mất khỏi Gold và serving" "[[ $CODE == 404 && $SERV == 0 ]]"
echo

echo "## 4. Chạy lại bronze 2 lần (replay) -> số dòng không đổi, Gold không đổi"
R1=$(table_rows bronze/cdc); GA=$(gold_version)
for i in 1 2; do c=$(step bronze); echo "  bronze lần $i -> HTTP $c changed=$(jget 'd["changed"]' < .work/step.json) rows=$(jget 'd["rows"]' < .work/step.json)"; done
for s in silver contract gold publish; do c=$(step "$s"); echo "  $s -> HTTP $c changed=$(jget 'd["changed"]' < .work/step.json)"; done
R2=$(table_rows bronze/cdc); GB=$(gold_version)
echo "bronze/cdc: $R1 -> $R2 dòng ; gold_version: $GA -> $GB"
check "replay không trùng dòng, Gold không đổi" "[[ $R1 == $R2 && $GA == $GB ]]"
echo

echo "## 5. Đối chiếu Gold với SQL độc lập trên nguồn (định nghĩa docs/DEFINITIONS.md)"
api "/facts?limit=500" > .work/cp3-facts.json
psql "SELECT a.id || '|' || count(o.id) FILTER (WHERE o.status IN ('confirmed','paid')) || '|' ||
             coalesce(sum(o.amount_vnd) FILTER (WHERE o.status IN ('confirmed','paid')), 0)
      FROM crm.accounts a LEFT JOIN erp.orders o ON o.account_id = a.id GROUP BY a.id" > .work/cp3-truth.txt
MATCH=$($PYTHON -c "
import json
api={r['account_id']:(r['confirmed_order_count'],r['confirmed_total_vnd']) for r in json.load(open('.work/cp3-facts.json',encoding='utf-8'))['rows']}
truth={l.split('|')[0]:tuple(map(int,l.split('|')[1:])) for l in open('.work/cp3-truth.txt') if l.strip()}
print(len(api), len(truth), api==truth)")
echo "số khách API / nguồn / khớp: $MATCH"
check "confirmed_order_count và confirmed_total_vnd khớp SQL nguồn" "[[ '$MATCH' == *True ]]"
echo

echo "## 6. Lineage và quarantine"
api "/lineage/events?limit=6" | jget '"\n".join(f"  {e["eventTime"]} {e["job"]["name"]:<18} {e["eventType"]:<8} " + ", ".join(f"{o["name"]} rowCount={o.get("facets",{}).get("outputStatistics",{}).get("rowCount")}" for o in e["outputs"]) for e in d["events"])'
echo

echo "## Dọn dẹp: trả nguồn về giá trị ban đầu"
restore; trap - EXIT
[[ "$DRIVER" == airflow ]] && wait_gold_change "$GB" 180 >/dev/null
echo "$ACC credit_vnd=$OLD, $BAD credit_vnd=$BAD_OLD ; gold_version hiện tại: $(gold_version)"
echo
[[ $FAILED == 0 ]] && echo "=> CP3 (mục 1-4 + đối chiếu) OK" || { echo "=> CP3 có mục FAIL"; exit 1; }
