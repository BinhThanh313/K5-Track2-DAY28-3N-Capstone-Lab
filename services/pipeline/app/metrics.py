"""Metric Prometheus của pipeline, đúng tên và nhãn trong contracts/metrics.md."""

from prometheus_client import Counter, Gauge, Histogram

STEPS = ["bronze", "silver", "contract", "gold", "publish",
         "docs_bronze", "docs_silver", "docs_contract", "docs_embed"]

steps_total = Counter(
    "day28_pipeline_steps", "Số lần gọi /steps/{step}", ["step", "outcome"])
step_seconds = Histogram(
    "day28_pipeline_step_seconds", "Thời gian mỗi bước", ["step"],
    buckets=(0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 30, 60, 120))
gold_version = Gauge(
    "day28_pipeline_gold_version", "gold_version đã công bố")
published_seconds = Gauge(
    "day28_pipeline_published_seconds", "Unix timestamp của lần publish gần nhất")
cdc_delay_seconds = Gauge(
    "day28_pipeline_cdc_delay_seconds", "Độ trễ source.ts_ms -> bronze của lô gần nhất")
bronze_rows_total = Counter(
    "day28_pipeline_bronze_rows", "Số sự kiện đã nối vào bronze", ["topic"])
quarantine_rows_total = Counter(
    "day28_pipeline_quarantine_rows", "Số dòng đưa vào quarantine", ["reason"])
contract_failures_total = Counter(
    "day28_pipeline_contract_failures", "Mỗi check vi phạm trong một lần chạy contract", ["dataset", "check"])
docs_indexed = Gauge(
    "day28_pipeline_docs_indexed", "Số point trong Qdrant collection docs")

# Khởi tạo nhãn để series xuất hiện ngay (=0) trên Prometheus
for _s in STEPS:
    for _o in ("ok", "error", "contract_failed"):
        steps_total.labels(_s, _o)
for _r in ("envelope", "contract"):
    quarantine_rows_total.labels(_r)
