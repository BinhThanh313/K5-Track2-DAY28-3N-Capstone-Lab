#!/bin/bash
# infra/cdc/register.sh · đăng ký connector Debezium (chạy 1 lần trong container register-cdc).
# Idempotent: PUT /connectors/<tên>/config tạo mới hoặc cập nhật, gọi lại không sinh connector trùng.
# Mật khẩu KHÔNG nằm trong connector.json: Connect đọc ${env:CDC_PASSWORD} qua EnvVarConfigProvider.
set -euo pipefail

CONNECT_URL="${CONNECT_URL:-http://connect:8083}"
NAME="${CONNECTOR_NAME:-vin-cdc}"
CONFIG="${CONNECTOR_CONFIG:-/cdc/connector.json}"

echo "register-cdc: chờ Kafka Connect tại $CONNECT_URL"
for _ in $(seq 1 60); do
    curl -fsS "$CONNECT_URL/connectors" >/dev/null 2>&1 && break
    sleep 2
done

echo "register-cdc: PUT $NAME"
code=$(curl -sS -o /tmp/put.json -w '%{http_code}' -X PUT \
    -H 'Content-Type: application/json' \
    --data @"$CONFIG" "$CONNECT_URL/connectors/$NAME/config")
if [[ "$code" != 200 && "$code" != 201 ]]; then
    echo "register-cdc: lỗi HTTP $code"; cat /tmp/put.json; exit 1
fi

echo "register-cdc: chờ connector và task RUNNING"
for _ in $(seq 1 60); do
    status=$(curl -fsS "$CONNECT_URL/connectors/$NAME/status" || true)
    conn=$(echo "$status" | grep -o '"connector":{"state":"[A-Z]*"' | grep -o '[A-Z]*"$' | tr -d '"' || true)
    task=$(echo "$status" | grep -o '"tasks":\[{"id":0,"state":"[A-Z]*"' | grep -o '[A-Z]*"$' | tr -d '"' || true)
    if [[ "$conn" == RUNNING && "$task" == RUNNING ]]; then
        echo "register-cdc: $NAME RUNNING"; exit 0
    fi
    if [[ "$conn" == FAILED || "$task" == FAILED ]]; then
        echo "register-cdc: FAILED"; echo "$status"; exit 1
    fi
    sleep 2
done
echo "register-cdc: hết thời gian chờ"; echo "${status:-}"; exit 1
