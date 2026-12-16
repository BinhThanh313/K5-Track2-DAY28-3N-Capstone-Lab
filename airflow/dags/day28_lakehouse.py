"""DAG lakehouse (vai A, A6): CDC -> Bronze -> Silver -> contract -> Gold -> publish, mỗi phút.

cdc_to_bronze (ShortCircuit: changed?) -> bronze_to_silver -> contract_check -> silver_to_gold -> publish
- max_active_runs=1: không có hai lượt ghi lakehouse cùng lúc.
- retries=2 cho lỗi tạm thời; contract_check vi phạm (HTTP 422) -> fail ngay, không retry,
  silver_to_gold và publish thành upstream_failed -> Gold giữ nguyên phiên bản đã công bố.
- Không có sự kiện mới -> cdc_to_bronze trả False -> các task sau "skipped" (dừng sớm).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator, ShortCircuitOperator

from day28_client import bronze_has_work, call_step

default_args = {
    "owner": "vai-A",
    "retries": 2,
    "retry_delay": timedelta(seconds=10),
    "execution_timeout": timedelta(minutes=3),
}

with DAG(
    dag_id="day28_lakehouse",
    description="CDC -> Bronze -> Silver -> contract -> Gold -> publish",
    schedule="* * * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(minutes=10),
    default_args=default_args,
    tags=["day28", "vai-A", "lakehouse"],
) as dag:
    cdc_to_bronze = ShortCircuitOperator(
        task_id="cdc_to_bronze",
        python_callable=bronze_has_work,
        op_kwargs={"step": "bronze"},
        ignore_downstream_trigger_rules=True,
    )
    bronze_to_silver = PythonOperator(
        task_id="bronze_to_silver", python_callable=call_step, op_kwargs={"step": "silver"})
    contract_check = PythonOperator(
        task_id="contract_check", python_callable=call_step, op_kwargs={"step": "contract"},
        retries=0)  # vi phạm contract không phải lỗi tạm thời
    silver_to_gold = PythonOperator(
        task_id="silver_to_gold", python_callable=call_step, op_kwargs={"step": "gold"})
    publish = PythonOperator(
        task_id="publish", python_callable=call_step, op_kwargs={"step": "publish"})

    cdc_to_bronze >> bronze_to_silver >> contract_check >> silver_to_gold >> publish
