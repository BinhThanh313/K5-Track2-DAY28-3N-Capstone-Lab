"""Bước gold: Silver -> gold/account_facts, gold/region_summary (DuckDB, ghi Delta).

Định nghĩa trong docs/DEFINITIONS.md:
  confirmed_*        : đơn status IN ('confirmed', 'paid'); khách không có đơn -> 0
  open_request_count : yêu cầu status = 'submitted'
Chỉ chạy khi contract ĐẠT cho đúng version Silver hiện tại. Chỉ tạo version mới khi số liệu đổi.
"""

from __future__ import annotations

from typing import Any

import duckdb

from .. import lake
from . import progress
from .contract import passed_for_current_silver, silver_versions

SOURCE_TABLES = ["accounts", "orders", "credit_requests"]


class ContractNotPassed(Exception):
    pass


ACCOUNT_FACTS_SQL = """
WITH o AS (
    SELECT account_id,
           count(*)        FILTER (WHERE status IN ('confirmed', 'paid')) AS confirmed_order_count,
           sum(amount_vnd) FILTER (WHERE status IN ('confirmed', 'paid')) AS confirmed_total_vnd
    FROM orders GROUP BY account_id
), r AS (
    SELECT account_id, count(*) FILTER (WHERE status = 'submitted') AS open_request_count
    FROM credit_requests GROUP BY account_id
)
SELECT a.id                                              AS account_id,
       a.display_name, a.region, a.segment, a.status,
       a.credit_vnd::BIGINT                              AS credit_vnd,
       coalesce(o.confirmed_order_count, 0)::INTEGER     AS confirmed_order_count,
       coalesce(o.confirmed_total_vnd, 0)::BIGINT        AS confirmed_total_vnd,
       coalesce(r.open_request_count, 0)::INTEGER        AS open_request_count
FROM accounts a
LEFT JOIN o ON o.account_id = a.id
LEFT JOIN r ON r.account_id = a.id
ORDER BY a.id
"""

REGION_SUMMARY_SQL = """
SELECT region,
       count(*)::INTEGER                                     AS account_count,
       count(*) FILTER (WHERE status = 'active')::INTEGER    AS active_account_count,
       sum(credit_vnd)::BIGINT                               AS total_credit_vnd,
       sum(confirmed_order_count)::BIGINT                    AS confirmed_order_count,
       sum(confirmed_total_vnd)::BIGINT                      AS confirmed_total_vnd,
       sum(open_request_count)::BIGINT                       AS open_request_count
FROM account_facts
GROUP BY region
ORDER BY region
"""


def run(airflow_run_id: str) -> dict[str, Any]:
    if not passed_for_current_silver("contract", SOURCE_TABLES):
        raise ContractNotPassed("contract chưa ĐẠT cho version Silver hiện tại: không tính Gold")
    con = duckdb.connect()
    for t in SOURCE_TABLES:
        con.register(t, lake.read(f"silver/{t}"))
    facts = con.execute(ACCOUNT_FACTS_SQL).fetch_arrow_table()
    con.register("account_facts", facts)
    regions = con.execute(REGION_SUMMARY_SQL).fetch_arrow_table()
    con.close()

    changed_f, ver_f = lake.overwrite_if_changed("gold/account_facts", facts, sort_by="account_id")
    changed_r, ver_r = lake.overwrite_if_changed("gold/region_summary", regions, sort_by="region")
    progress.record_gold(silver_versions(SOURCE_TABLES))
    return {
        "changed": changed_f or changed_r,
        "rows": facts.num_rows,
        "gold_version": ver_f,
        "region_summary_version": ver_r,
        "_outputs": [("gold/account_facts", ver_f, facts.num_rows),
                     ("gold/region_summary", ver_r, regions.num_rows)],
    }
