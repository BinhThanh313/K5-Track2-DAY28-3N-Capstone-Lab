#!/bin/bash
# infra/prometheus/verify_cp6.sh · tự kiểm quan sát (CP6, phần vai A).
# Chạy từ thư mục gốc repo:  make obs-verify   (in ra stdout -> evidence/cp6-observability.txt)
#   1. promtool kiểm cấu hình + luật trong container đang chạy
#   2. trạng thái 10 target   3. luật đã nạp   4. Grafana: datasource + dashboard >= 12 panel
#   5. tắt pipeline -> ScrapeDown firing; bật lại -> resolved (luôn bật lại nhờ trap)
set -euo pipefail
export MSYS_NO_PATHCONV=1

COMPOSE="${COMPOSE:-docker compose}"
PYTHON="${PYTHON:-python}"
PROM="http://127.0.0.1:28106"
mkdir -p .work
FAIL=0
check() { if [ "$2" = 1 ]; then echo "  => OK: $1"; else echo "  => FAIL: $1"; FAIL=1; fi; }
q() { curl -sS --get --data-urlencode "query=$1" "$PROM/api/v1/query" > .work/q.json
      PYTHONIOENCODING=utf-8 $PYTHON -c "$2" .work/q.json; }

restore() { $COMPOSE start pipeline >/dev/null 2>&1 || true; }
trap restore EXIT

echo "# CP6 · Prometheus, SLO, Grafana (vai A)"
echo "thời điểm: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo

echo "## 1. promtool"
$COMPOSE exec -T prometheus promtool check config /etc/prometheus/prometheus.yml | sed 's/^/  /'
echo

echo "## 2. Target (scrape mỗi 10s)"
curl -sS "$PROM/api/v1/targets?state=active" > .work/targets.json
PYTHONIOENCODING=utf-8 $PYTHON - .work/targets.json <<'PY'
import json, sys
t = json.load(open(sys.argv[1], encoding="utf-8"))["data"]["activeTargets"]
for x in sorted(t, key=lambda x: x["labels"]["job"]):
    err = x["lastError"][:70] if x["health"] != "up" else ""
    print(f"  {x['labels']['job']:<15} {x['scrapeUrl']:<38} {x['health']:<5} {err}")
up = sum(x["health"] == "up" for x in t)
print(f"  tổng: {len(t)} target, {up} up")
print("  (trên nhánh feat/data chỉ có pipeline, qdrant, prometheus; còn lại là service của B/C, up sau tích hợp)")
PY
for job in pipeline qdrant prometheus; do
  v=$(q "up{job=\"$job\"}" 'import json,sys; r=json.load(open(sys.argv[1]))["data"]["result"]; print(r[0]["value"][1] if r else "")')
  check "$job up" "$([ "$v" = 1 ] && echo 1 || echo 0)"
done
n=$(q 'count(up)' 'import json,sys; r=json.load(open(sys.argv[1]))["data"]["result"]; print(r[0]["value"][1] if r else 0)')
check "đủ 10 target theo contracts/metrics.md (có $n)" "$([ "$n" = 10 ] && echo 1 || echo 0)"
echo

echo "## 3. Luật SLO + alert đã nạp"
curl -sS "$PROM/api/v1/rules" > .work/rules.json
PYTHONIOENCODING=utf-8 $PYTHON - .work/rules.json <<'PY'
import json, sys
for g in json.load(open(sys.argv[1], encoding="utf-8"))["data"]["groups"]:
    for r in g["rules"]:
        print(f"  {g['name']:<20} {r['type']:<9} {r['name']:<28} {r.get('state', r['health'])}")
PY
na=$(grep -o '"type":"alerting"' .work/rules.json | wc -l)
check "5 alert (AgentAvailabilityLow, AgentLatencyHigh, PipelineStalled, PipelineErrors, ScrapeDown)" \
      "$([ "$na" -ge 5 ] && echo 1 || echo 0)"
echo "  nhịp tim bronze ok 15 phút: $(q 'sum(increase(day28_pipeline_steps_total{step="bronze",outcome="ok"}[15m]))' \
      'import json,sys; r=json.load(open(sys.argv[1]))["data"]["result"]; print(round(float(r[0]["value"][1]),1) if r else "không có")')"
echo

echo "## 4. Grafana (provision tự động)"
# Gọi API từ trong container: mật khẩu admin chỉ nằm trong env của container, không ra màn hình
$COMPOSE exec -T grafana sh -c 'wget -qO- --header "Authorization: Basic $(printf "admin:%s" "$GF_SECURITY_ADMIN_PASSWORD" | base64)" \
  "http://localhost:3000/api/dashboards/uid/day28-overview"' > .work/dash.json
$COMPOSE exec -T grafana sh -c 'wget -qO- --header "Authorization: Basic $(printf "admin:%s" "$GF_SECURITY_ADMIN_PASSWORD" | base64)" \
  "http://localhost:3000/api/datasources/uid/prometheus/health"' > .work/ds.json
PYTHONIOENCODING=utf-8 $PYTHON - .work/dash.json .work/ds.json <<'PY'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
ds = json.load(open(sys.argv[2], encoding="utf-8"))
ps = [p for p in d["dashboard"]["panels"] if p["type"] != "row"]
print(f"  datasource Prometheus: {ds.get('status')} ({ds.get('message')})")
print(f"  dashboard: {d['dashboard']['title']} · thư mục {d['meta'].get('folderTitle')} · {len(ps)} panel")
open(".work/npanel", "w").write(str(len(ps)))
open(".work/dsok", "w").write("1" if ds.get("status") == "OK" else "0")
PY
check "datasource Prometheus kết nối được" "$(cat .work/dsok)"
check "dashboard >= 12 panel" "$([ "$(cat .work/npanel)" -ge 12 ] && echo 1 || echo 0)"
echo

echo "## 5. Alert chuyển trạng thái: tắt pipeline -> ScrapeDown firing -> bật lại -> resolved"
alert_state() { q "ALERTS{alertname=\"ScrapeDown\",job=\"pipeline\"}" \
  'import json,sys; r=json.load(open(sys.argv[1]))["data"]["result"]; print(r[0]["metric"]["alertstate"] if r else "inactive")'; }
echo "  trước: ScrapeDown{job=pipeline} = $(alert_state)"
t0=$(date +%s)
$COMPOSE stop pipeline >/dev/null 2>&1
echo "  $(date -u +%H:%M:%S) đã tắt pipeline"
st=inactive; seen_pending=0
for _ in $(seq 1 36); do
  sleep 5; st=$(alert_state)
  if [ "$st" = pending ] && [ $seen_pending = 0 ]; then echo "  $(date -u +%H:%M:%S) pending sau $(( $(date +%s) - t0 ))s"; seen_pending=1; fi
  [ "$st" = firing ] && break
done
echo "  $(date -u +%H:%M:%S) trạng thái: $st sau $(( $(date +%s) - t0 ))s"
check "ScrapeDown firing khi pipeline tắt (for: 1m)" "$([ "$st" = firing ] && echo 1 || echo 0)"

t1=$(date +%s)
$COMPOSE start pipeline >/dev/null 2>&1
echo "  $(date -u +%H:%M:%S) đã bật lại pipeline"
for _ in $(seq 1 24); do sleep 5; st=$(alert_state); [ "$st" = inactive ] && break; done
echo "  $(date -u +%H:%M:%S) trạng thái: $st sau $(( $(date +%s) - t1 ))s"
check "ScrapeDown resolved khi pipeline chạy lại" "$([ "$st" = inactive ] && echo 1 || echo 0)"
echo

[ $FAIL = 0 ] && echo "KẾT QUẢ: OK" || echo "KẾT QUẢ: CÓ MỤC FAIL (xem ở trên)"
exit $FAIL
