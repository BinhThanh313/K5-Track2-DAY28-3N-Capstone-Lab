-- =============================================================================
-- contracts/schema.sql · Hợp đồng dữ liệu nguồn (CRM / ERP / serving)
-- Người viết: vai A (Data). Người dùng: B (init Postgres, mcp-data, mcp-actions), C (test).
--
-- Chạy trong DB `capstone`, bằng user quản trị, SAU KHI B tạo database:
--     psql -v ON_ERROR_STOP=1 -d capstone -f contracts/schema.sql
-- Script idempotent: chạy lại nhiều lần không hỏng.
--
-- KHÔNG có mật khẩu ở đây (repo công khai). Các role được tạo LOGIN nhưng chưa có
-- mật khẩu; script init của B đặt mật khẩu từ biến môi trường, ví dụ:
--     ALTER ROLE cdc PASSWORD :'cdc_password';
-- Các DB khác (airflow, litellm, langfuse, agent) và role của chúng do B tạo.
-- =============================================================================

\set ON_ERROR_STOP on

-- ---------------------------------------------------------------------------
-- 1. Role tối thiểu quyền
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cdc') THEN
        CREATE ROLE cdc LOGIN REPLICATION;          -- Debezium: đọc WAL + SELECT nguồn
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ingest') THEN
        CREATE ROLE ingest LOGIN;                   -- pipeline publish: ghi serving.*
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agent_app') THEN
        CREATE ROLE agent_app LOGIN;                -- MCP servers: đọc CRM/ERP/serving, chỉ INSERT credit_requests
    END IF;
END
$$;

-- ---------------------------------------------------------------------------
-- 2. Schema
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS crm;
CREATE SCHEMA IF NOT EXISTS erp;
CREATE SCHEMA IF NOT EXISTS serving;

-- Tự cập nhật updated_at khi UPDATE (dùng để đo độ trễ CDC).
CREATE OR REPLACE FUNCTION public.set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END
$$;

-- ---------------------------------------------------------------------------
-- 3. Bảng nguồn
-- ---------------------------------------------------------------------------

-- CHÚ Ý: trần hạn mức theo phân khúc (sme 400 triệu, mid 2 tỷ, enterprise 10 tỷ)
-- CỐ Ý KHÔNG đặt CHECK ở đây. Giảng viên sẽ ghi một dòng vượt trần vào nguồn để
-- thử data contract: dòng đó phải vào được Postgres, đi qua CDC, rồi bị chặn ở
-- bước `contract` (Gold giữ nguyên). Trần được kiểm trong contract YAML của pipeline.
CREATE TABLE IF NOT EXISTS crm.accounts (
    id            text        PRIMARY KEY CHECK (id ~ '^C-[0-9]+$'),
    display_name  text        NOT NULL CHECK (length(btrim(display_name)) > 0),
    region        text        NOT NULL CHECK (length(btrim(region)) > 0),
    segment       text        NOT NULL CHECK (segment IN ('sme', 'mid', 'enterprise')),
    status        text        NOT NULL CHECK (status IN ('active', 'paused', 'pending')),
    credit_vnd    bigint      NOT NULL CHECK (credit_vnd >= 0),
    updated_at    timestamptz NOT NULL DEFAULT now()
);

-- ON DELETE CASCADE: xóa một khách thì đơn và yêu cầu của khách cũng bị xóa,
-- Debezium phát sự kiện delete cho cả ba bảng -> Silver/Gold nhất quán.
CREATE TABLE IF NOT EXISTS erp.orders (
    id            text        PRIMARY KEY CHECK (id ~ '^O-[0-9]+$'),
    account_id    text        NOT NULL REFERENCES crm.accounts (id) ON DELETE CASCADE,
    amount_vnd    bigint      NOT NULL CHECK (amount_vnd >= 0),
    status        text        NOT NULL CHECK (status IN ('draft', 'confirmed', 'paid')),
    ordered_at    timestamptz NOT NULL,          -- ngày đặt đơn (chính sách "N đơn đã thanh toán trong 90 ngày")
    updated_at    timestamptz NOT NULL DEFAULT now()
);

-- Quy ước mã yêu cầu (để không trùng nhau):
--   * dữ liệu seed:                 R-1xxxxx      (6 chữ số, bắt đầu bằng 1)
--   * do mcp-actions tạo từ key:    R-<10 chữ số> = 'R-' || (1_000_000_000 + int(sha256(idempotency_key)[:15], 16) % 9_000_000_000)
-- idempotency_key: 8..80 ký tự; seed dùng 'seed-<id>'.
CREATE TABLE IF NOT EXISTS erp.credit_requests (
    id              text        PRIMARY KEY CHECK (id ~ '^R-[0-9]+$'),
    account_id      text        NOT NULL REFERENCES crm.accounts (id) ON DELETE CASCADE,
    requested_vnd   bigint      NOT NULL CHECK (requested_vnd > 0),
    reason          text        NOT NULL CHECK (length(btrim(reason)) > 0),
    status          text        NOT NULL DEFAULT 'submitted'
                                CHECK (status IN ('submitted', 'approved', 'rejected')),
    idempotency_key text        NOT NULL UNIQUE CHECK (length(idempotency_key) BETWEEN 8 AND 80),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS orders_account_id_idx          ON erp.orders (account_id);
CREATE INDEX IF NOT EXISTS credit_requests_account_id_idx ON erp.credit_requests (account_id);

DROP TRIGGER IF EXISTS accounts_set_updated_at        ON crm.accounts;
DROP TRIGGER IF EXISTS orders_set_updated_at          ON erp.orders;
DROP TRIGGER IF EXISTS credit_requests_set_updated_at ON erp.credit_requests;
CREATE TRIGGER accounts_set_updated_at        BEFORE UPDATE ON crm.accounts
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
CREATE TRIGGER orders_set_updated_at          BEFORE UPDATE ON erp.orders
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
CREATE TRIGGER credit_requests_set_updated_at BEFORE UPDATE ON erp.credit_requests
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- REPLICA IDENTITY FULL: sự kiện update/delete mang đủ dữ liệu dòng cũ (Debezium `before`),
-- cần để xử lý delete đúng ở Silver.
ALTER TABLE crm.accounts        REPLICA IDENTITY FULL;
ALTER TABLE erp.orders          REPLICA IDENTITY FULL;
ALTER TABLE erp.credit_requests REPLICA IDENTITY FULL;

-- ---------------------------------------------------------------------------
-- 4. Bảng serving (pipeline bước `publish` ghi, trong MỘT transaction)
-- ---------------------------------------------------------------------------
-- Không có FK tới crm.accounts: khách bị xóa ở nguồn sẽ bị publish xóa khỏi đây
-- ở lần publish sau, không phải do cascade.
-- confirmed_*: định nghĩa trong docs/DEFINITIONS.md (đơn status IN ('confirmed','paid')).
CREATE TABLE IF NOT EXISTS serving.account_features (
    account_id            text        PRIMARY KEY,
    display_name          text        NOT NULL,
    region                text        NOT NULL,
    segment               text        NOT NULL,
    status                text        NOT NULL,
    credit_vnd            bigint      NOT NULL,
    confirmed_order_count integer     NOT NULL,
    confirmed_total_vnd   bigint      NOT NULL,
    open_request_count    integer     NOT NULL,  -- yêu cầu status = 'submitted'
    gold_version          bigint      NOT NULL,  -- version Delta của gold/account_facts đã công bố
    published_at          timestamptz NOT NULL
);

-- ---------------------------------------------------------------------------
-- 5. Quyền
-- ---------------------------------------------------------------------------
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE capstone TO cdc, ingest, agent_app;

-- cdc: chỉ đọc 3 bảng nguồn
GRANT USAGE  ON SCHEMA crm, erp TO cdc;
GRANT SELECT ON crm.accounts, erp.orders, erp.credit_requests TO cdc;

-- ingest: chỉ ghi serving
GRANT USAGE ON SCHEMA serving TO ingest;
GRANT SELECT, INSERT, UPDATE, DELETE ON serving.account_features TO ingest;

-- agent_app: đọc tất cả, ghi DUY NHẤT bằng INSERT vào erp.credit_requests
GRANT USAGE  ON SCHEMA crm, erp, serving TO agent_app;
GRANT SELECT ON crm.accounts, erp.orders, erp.credit_requests, serving.account_features TO agent_app;
GRANT INSERT ON erp.credit_requests TO agent_app;

-- ---------------------------------------------------------------------------
-- 6. Publication cho Debezium (connector đặt publication.autocreate.mode=disabled)
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_publication WHERE pubname = 'day28_publication') THEN
        CREATE PUBLICATION day28_publication
            FOR TABLE crm.accounts, erp.orders, erp.credit_requests;
    END IF;
END
$$;
