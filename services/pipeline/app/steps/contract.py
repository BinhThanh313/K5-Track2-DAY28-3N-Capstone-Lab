"""Bước contract / docs_contract: chạy data contract YAML trên Silver.

- Luôn ghi báo cáo vào contracts/YYYYMMDD/<run>.json (đạt hay không).
- Vi phạm: ghi dòng vi phạm vào quarantine/contract/..., trả lỗi ContractFailed -> HTTP 422.
- Ghi state/contract_<step>.json kèm version Silver đã kiểm: bước gold chỉ chạy khi
  contract ĐẠT cho đúng các version Silver hiện tại (chặn cả khi ai đó gọi gold bằng tay).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import duckdb
import yaml

from .. import config, lake, metrics

SAMPLE = 5


class ContractFailed(Exception):
    def __init__(self, body: dict[str, Any]):
        super().__init__(body.get("message", "data contract violated"))
        self.body = body


def load_contract() -> dict[str, Any]:
    with open(config.CONTRACT_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def datasets_for(step: str) -> list[dict[str, Any]]:
    return [d for d in load_contract()["datasets"] if d.get("step", "contract") == step]


def silver_versions(tables: list[str]) -> dict[str, int | None]:
    return {t: lake.version(f"silver/{t}") for t in tables}


def _safe(run_id: str) -> str:
    return "".join(c if c.isalnum() or c in "-_.+" else "_" for c in run_id)


def run(step: str, airflow_run_id: str) -> dict[str, Any]:
    datasets = datasets_for(step)
    # view cần cho SQL: bảng của dataset + accounts (khóa ngoại) với bước contract
    tables = sorted({d["table"] for d in datasets} | ({"accounts"} if step == "contract" else set()))
    versions = silver_versions(tables)
    con = duckdb.connect()
    missing = [t for t, v in versions.items() if v is None]
    for t in tables:
        if versions[t] is not None:
            con.register(t, lake.read(f"silver/{t}", version=versions[t]))

    failed: list[dict[str, Any]] = []
    quarantine: list[dict[str, Any]] = []
    n_checks = 0
    for ds in datasets:
        for chk in ds["checks"]:
            n_checks += 1
            if ds["table"] in missing:
                rows = [(f"silver/{ds['table']} chưa tồn tại",)]
            else:
                rows = con.execute(chk["sql"]).fetchall()
            if rows:
                keys = [str(r[0]) for r in rows]
                failed.append({"dataset": ds["name"], "check": chk["name"],
                               "violations": len(rows), "sample_keys": keys[:SAMPLE]})
                quarantine.append({"dataset": ds["name"], "check": chk["name"], "keys": keys})
                metrics.contract_failures_total.labels(ds["name"], chk["name"]).inc()
    con.close()

    now = datetime.now(timezone.utc)
    day, safe = f"{now:%Y%m%d}", _safe(airflow_run_id)
    report = {
        "contract": load_contract()["id"], "step": step, "airflow_run_id": airflow_run_id,
        "checked_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "silver_versions": versions,
        "checks": n_checks, "ok": not failed, "failed": failed,
    }
    report_uri = lake.put_json(f"contracts/{day}/{step}-{safe}.json", report)
    lake.put_json(f"state/contract_{step}.json", report)

    if failed:
        q_uri = lake.put_json(f"quarantine/contract/{day}/{step}-{safe}.json",
                              {"airflow_run_id": airflow_run_id, "silver_versions": versions,
                               "violations": quarantine})
        metrics.quarantine_rows_total.labels("contract").inc(sum(len(q["keys"]) for q in quarantine))
        raise ContractFailed({
            "step": step, "airflow_run_id": airflow_run_id,
            "message": "data contract violated: Gold not published" if step == "contract"
                       else "data contract violated: documents not indexed",
            "checks": n_checks, "failed": failed, "report": report_uri, "quarantine": q_uri,
        })
    return {"changed": True, "ok": True, "checks": n_checks, "report": report_uri,
            "_outputs": [(f"contracts/{step}", None, n_checks)]}


def passed_for_current_silver(step: str, tables: list[str]) -> bool:
    """Contract gần nhất của step có ĐẠT và kiểm đúng các version Silver hiện tại không."""
    state = lake.get_json(f"state/contract_{step}.json")
    if not state or not state.get("ok"):
        return False
    current = silver_versions(tables)
    return all(state["silver_versions"].get(t) == v for t, v in current.items())
