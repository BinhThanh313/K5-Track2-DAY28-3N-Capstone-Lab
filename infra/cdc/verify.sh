#!/bin/bash
# infra/cdc/verify.sh · tự kiểm CP2 (dữ liệu xác định + CDC), in ra stdout để lưu evidence/cp2-cdc.txt.
# Chạy từ thư mục gốc repo khi postgres, kafka, connect đang chạy:  make cdc-verify
# Không hardcode mã khách: chọn khách bằng SQL, rồi trả hạn mức về giá trị cũ sau khi kiểm.
set -euo pipefail
# Git Bash (Windows): không tự đổi /opt/... thành C:/Program Files/Git/opt/... khi gọi docker exec
export MSYS_NO_PATHCONV=1

COMPOSE="${COMPOSE:-docker compose}"
PYTHON="${PYTHON:-python}"
SEED="${DATA_SEED:-28}"
CONNECT="http://127.0.0.1:28115"
NAME="vin-cdc"
TOPICS=(vin.crm.accounts vin.erp.orders vin.erp.credit_requests)
TABLES=(crm.accounts erp.orders erp.credit_requests)

psql()  { $COMPOSE exec -T postgres psql -U postgres -d capstone -tAc "$1"; }
kbin()  { $COMPOSE exec -T kafka /opt/kafka/bin/"$@"; }
end_offset() { kbin kafka-get-offsets.sh --bootstrap-server localhost:9092 --topic "$1" | awk -F: '{s+=$3} END {print s+0}'; }

echo "# CP2 · Dữ liệu và CDC"
echo "thời điểm: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo

echo "## 1. Bộ sinh dữ liệu xác định (seed=$SEED)"
mkdir -p .work
a=$($PYTHON data/generator/generate.py --seed "$SEED" --out .work/cp2-a.sql | cut -d' ' -f1)
b=$($PYTHON data/generator/generate.py --seed "$SEED" --out .work/cp2-b.sql | cut -d' ' -f1)
c=$($PYTHON data/generator/generate.py --seed "$((SEED + 1))" --out .work/cp2-c.sql | cut -d' ' -f1)
echo "lần 1 : $a"
echo "lần 2 : $b"
echo "seed+1: $c"
[[ "$a" == "$b" && "$a" != "$c" ]] && echo "=> OK: cùng seed cùng checksum, đổi seed thì khác" || { echo "=> FAIL"; exit 1; }
echo

echo "## 2. Postgres nguồn"
echo "wal_level = $(psql 'SHOW wal_level')"
echo "publication: $(psql "SELECT pubname || ' (' || string_agg(schemaname || '.' || tablename, ', ' ORDER BY tablename) || ')' FROM pg_publication_tables WHERE pubname='day28_publication' GROUP BY pubname")"
for t in "${TABLES[@]}"; do echo "$t: $(psql "SELECT count(*) FROM $t") dòng"; done
echo "replication slot: $(psql "SELECT slot_name || ' plugin=' || plugin || ' active=' || active FROM pg_replication_slots WHERE slot_name='day28_slot'")"
echo

echo "## 3. Debezium connector"
curl -fsS "$CONNECT/connectors/$NAME/status" | $PYTHON -c "
import json,sys; s=json.load(sys.stdin)
print('connector', s['name'], '=', s['connector']['state'])
for t in s['tasks']: print('task', t['id'], '=', t['state'])
assert s['connector']['state']=='RUNNING' and all(t['state']=='RUNNING' for t in s['tasks'])"
echo "mật khẩu trong cấu hình: $(curl -fsS "$CONNECT/connectors/$NAME/config" | $PYTHON -c "import json,sys;print(json.load(sys.stdin)['database.password'])")"
echo

echo "## 4. Topic và snapshot"
kbin kafka-topics.sh --bootstrap-server localhost:9092 --list | grep '^vin\.' | sort
for i in "${!TOPICS[@]}"; do
    rows=$(psql "SELECT count(*) FROM ${TABLES[$i]}")
    msgs=$(end_offset "${TOPICS[$i]}")
    flag=$([[ "$msgs" -ge "$rows" ]] && echo OK || echo THIẾU)
    echo "${TOPICS[$i]}: $msgs sự kiện (bảng có $rows dòng) $flag"
done
echo

echo "## 5. Sửa credit_vnd một khách -> sự kiện xuất hiện trong topic"
acc=$(psql "SELECT id FROM crm.accounts WHERE credit_vnd >= 20000000 ORDER BY md5(id) LIMIT 1")
old=$(psql "SELECT credit_vnd FROM crm.accounts WHERE id='$acc'")
new=$((old - 10000000))
before=$(end_offset vin.crm.accounts)
t0=$(date +%s.%N)
psql "UPDATE crm.accounts SET credit_vnd=$new WHERE id='$acc'" >/dev/null
echo "UPDATE crm.accounts SET credit_vnd=$new WHERE id='$acc' (cũ: $old)"
for _ in $(seq 1 60); do
    [[ "$(end_offset vin.crm.accounts)" -gt "$before" ]] && break
    sleep 0.5
done
t1=$(date +%s.%N)
after=$(end_offset vin.crm.accounts)
[[ "$after" -gt "$before" ]] || { echo "=> FAIL: không thấy sự kiện sau 30 giây"; exit 1; }
echo "offset $before -> $after, thấy sự kiện sau $($PYTHON -c "print(round($t1-$t0,1))") giây (gồm cả độ trễ gọi docker exec)"
kbin kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic vin.crm.accounts \
    --partition 0 --offset "$before" --max-messages 1 --timeout-ms 15000 2>/dev/null | $PYTHON -c "
import json,sys
m=json.loads(sys.stdin.readline())
a,b=m.get('after') or {},m.get('before') or {}
print('op =', m['op'], '| id =', a.get('id'), '| credit_vnd:', b.get('credit_vnd'), '->', a.get('credit_vnd'))
print('source:', m['source']['schema'] + '.' + m['source']['table'], '| lsn =', m['source'].get('lsn'),
      '| trễ nguồn->Kafka =', m['ts_ms'] - m['source']['ts_ms'], 'ms')"
psql "UPDATE crm.accounts SET credit_vnd=$old WHERE id='$acc'" >/dev/null
echo "đã trả $acc về credit_vnd=$old (sinh thêm 1 sự kiện update)"
echo
echo "=> CP2 OK"
