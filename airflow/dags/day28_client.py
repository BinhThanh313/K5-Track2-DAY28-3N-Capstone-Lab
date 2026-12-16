"""Gọi API service pipeline từ task Airflow (dùng chung cho 2 DAG của vai A).

Quy ước HTTP (contracts/pipeline-api/README.md):
  200 -> thành công (trả JSON, đẩy vào XCom)
  422 -> vi phạm data contract -> AirflowFailException: task fail NGAY, KHÔNG retry
  khác (500, mất kết nối...) -> Exception thường: Airflow retry theo `retries`
"""

from __future__ import annotations

import os

import requests
from airflow.exceptions import AirflowFailException

PIPELINE_URL = os.environ.get("PIPELINE_URL", "http://pipeline:8000")
TIMEOUT = (5, 120)  # (kết nối, đọc) giây


def call_step(step: str, **context) -> dict:
    token = os.environ["PIPELINE_TOKEN"]
    resp = requests.post(
        f"{PIPELINE_URL}/steps/{step}",
        json={"airflow_run_id": context["run_id"]},
        headers={"Authorization": f"Bearer {token}"},
        timeout=TIMEOUT,
    )
    if resp.status_code == 422:
        body = resp.json()
        failed = ", ".join(f"{f['dataset']}.{f['check']}={f['violations']}" for f in body.get("failed", []))
        raise AirflowFailException(f"{step}: {body.get('message')} [{failed}] report={body.get('report')}")
    if resp.status_code != 200:
        raise RuntimeError(f"{step}: HTTP {resp.status_code} {resp.text[:300]}")
    result = resp.json()
    print(f"{step}: {result}")
    return result


def bronze_has_work(step: str, **context) -> bool:
    """ShortCircuit: chạy tiếp khi có sự kiện mới (changed) hoặc các bước sau chưa bắt kịp (pending)."""
    result = call_step(step, **context)
    return bool(result.get("changed") or result.get("pending"))
