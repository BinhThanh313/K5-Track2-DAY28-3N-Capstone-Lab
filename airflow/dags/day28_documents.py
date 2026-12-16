"""DAG tài liệu (vai A, A6/A7): policies.json -> bronze/documents -> silver/documents -> contract -> Qdrant.

docs_bronze (ShortCircuit: changed?) -> docs_silver -> docs_contract -> docs_embed, mỗi 10 phút.
docs_contract vi phạm (422) -> fail ngay, không retry, docs_embed = upstream_failed (Qdrant giữ bản cũ).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator, ShortCircuitOperator

from day28_client import call_step


def docs_changed(**context) -> bool:
    """Chạy tiếp khi tài liệu đổi hoặc các bước sau chưa bắt kịp (vd. Qdrant chưa nạp bản hiện tại)."""
    result = call_step("docs_bronze", **context)
    return bool(result.get("changed") or result.get("pending"))


default_args = {
    "owner": "vai-A",
    "retries": 2,
    "retry_delay": timedelta(seconds=15),
    "execution_timeout": timedelta(minutes=5),
}

with DAG(
    dag_id="day28_documents",
    description="Tài liệu chính sách -> Silver -> contract -> Qdrant (alias embed qua LiteLLM)",
    schedule="*/10 * * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(minutes=20),
    default_args=default_args,
    tags=["day28", "vai-A", "documents"],
) as dag:
    docs_bronze = ShortCircuitOperator(
        task_id="docs_bronze", python_callable=docs_changed, ignore_downstream_trigger_rules=True)
    docs_silver = PythonOperator(
        task_id="docs_silver", python_callable=call_step, op_kwargs={"step": "docs_silver"})
    docs_contract = PythonOperator(
        task_id="docs_contract", python_callable=call_step, op_kwargs={"step": "docs_contract"},
        retries=0)
    docs_embed = PythonOperator(
        task_id="docs_embed", python_callable=call_step, op_kwargs={"step": "docs_embed"})

    docs_bronze >> docs_silver >> docs_contract >> docs_embed
