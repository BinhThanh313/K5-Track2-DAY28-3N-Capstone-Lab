#!/bin/bash
# infra/postgres/init.sh · khởi tạo Postgres (bản tối thiểu ngày 0, B hoàn thiện).
# Chỉ chạy khi volume pg-data RỖNG (cơ chế /docker-entrypoint-initdb.d của image postgres).
# Đổi schema sau này: viết migration hoặc xóa volume.
# Mật khẩu lấy từ biến môi trường (compose/core.yml), không ghi vào repo.
set -euo pipefail

PSQL=(psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER")

# 1. Role + database cho từng thành phần
"${PSQL[@]}" --dbname postgres \
    -v airflow_pw="$AIRFLOW_DB_PASSWORD" \
    -v litellm_pw="$LITELLM_DB_PASSWORD" \
    -v langfuse_pw="$LANGFUSE_DB_PASSWORD" \
    -v agent_pw="$AGENT_DB_PASSWORD" <<'SQL'
CREATE ROLE airflow     LOGIN PASSWORD :'airflow_pw';
CREATE ROLE litellm     LOGIN PASSWORD :'litellm_pw';
CREATE ROLE langfuse    LOGIN PASSWORD :'langfuse_pw';
CREATE ROLE agent_state LOGIN PASSWORD :'agent_pw';

CREATE DATABASE capstone;
CREATE DATABASE airflow  OWNER airflow;
CREATE DATABASE litellm  OWNER litellm;
CREATE DATABASE langfuse OWNER langfuse;
CREATE DATABASE agent    OWNER agent_state;
SQL

# 2. Schema nguồn crm/erp/serving + role cdc/ingest/agent_app + publication (hợp đồng của A)
"${PSQL[@]}" --dbname capstone -c 'CREATE EXTENSION IF NOT EXISTS vector;'
"${PSQL[@]}" --dbname capstone -f /contracts/schema.sql

# 3. Đặt mật khẩu cho các role mà schema.sql tạo (schema.sql cố ý không chứa mật khẩu)
"${PSQL[@]}" --dbname capstone \
    -v cdc_pw="$CDC_PASSWORD" \
    -v ingest_pw="$INGEST_DB_PASSWORD" \
    -v app_pw="$APP_DB_PASSWORD" <<'SQL'
ALTER ROLE cdc       PASSWORD :'cdc_pw';
ALTER ROLE ingest    PASSWORD :'ingest_pw';
ALTER ROLE agent_app PASSWORD :'app_pw';
SQL

echo "init.sh: xong (capstone, airflow, litellm, langfuse, agent)"
