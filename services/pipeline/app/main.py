"""Service pipeline (vai A): API theo contracts/pipeline-api/README.md.

- GET /health, GET /metrics: không cần token.
- Mọi đường dẫn khác: Authorization: Bearer ${PIPELINE_TOKEN}, sai/thiếu -> 401.
- API đọc trả Gold tại version ĐÃ CÔNG BỐ (manifests/latest.json).
- POST /steps/{step}: 200 (changed true/false), 422 vi phạm contract (Airflow không retry),
  500 lỗi khác (Airflow retry), 404 step lạ.
"""

from __future__ import annotations

import secrets
import threading
import time
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Callable

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from . import config, lake, lineage, metrics
from .steps import bronze, contract, docs, gold, publish, silver

app = FastAPI(title="vin-day28 pipeline", version="1.0.0")
_lock = threading.Lock()   # một bước tại một thời điểm: một tiến trình ghi duy nhất vào lakehouse

PUBLIC = {"/health", "/metrics"}


@app.middleware("http")
async def auth(request: Request, call_next):
    if request.url.path not in PUBLIC:
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not secrets.compare_digest(
                token.encode(), config.PIPELINE_TOKEN.encode()):
            return JSONResponse({"detail": "unauthorized"}, status_code=401)
    return await call_next(request)


@app.on_event("startup")
def _startup() -> None:
    # Gauge sống lại từ lakehouse sau khi restart (không giữ trạng thái trong container)
    try:
        publish.refresh_gauges(publish.manifest())
        state = lake.get_json(docs.DOCS_EMBED_STATE)
        if state:
            metrics.docs_indexed.set(state.get("points", 0))
    except Exception:  # MinIO chưa sẵn sàng: gauge cập nhật ở lần publish sau
        pass


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/metrics")
def prom() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ---------------------------------------------------------------------------
# Các bước
# ---------------------------------------------------------------------------
STEP_FUNCS: dict[str, Callable[[str], dict[str, Any]]] = {
    "bronze": bronze.run,
    "silver": silver.run,
    "contract": lambda rid: contract.run("contract", rid),
    "gold": gold.run,
    "publish": publish.run,
    "docs_bronze": docs.run_bronze,
    "docs_silver": docs.run_silver,
    "docs_contract": lambda rid: contract.run("docs_contract", rid),
    "docs_embed": docs.run_embed,
}
STEP_INPUTS: dict[str, list[str]] = {
    "bronze": ["kafka://vin.crm.accounts", "kafka://vin.erp.orders", "kafka://vin.erp.credit_requests"],
    "silver": ["bronze/cdc"],
    "contract": ["silver/accounts", "silver/orders", "silver/credit_requests"],
    "gold": ["silver/accounts", "silver/orders", "silver/credit_requests"],
    "publish": ["gold/account_facts", "gold/region_summary"],
    "docs_bronze": ["file://data/docs/policies.json"],
    "docs_silver": ["bronze/documents"],
    "docs_contract": ["silver/documents"],
    "docs_embed": ["silver/documents"],
}


@app.post("/steps/{step}")
def run_step(step: str, body: dict | None = Body(default=None)) -> JSONResponse:
    if step not in STEP_FUNCS:
        raise HTTPException(404, f"step lạ: {step}")
    run_id = (body or {}).get("airflow_run_id") or f"manual__{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%S}"
    started = time.monotonic()
    with _lock:
        run = lineage.Run(step, run_id, [lineage.dataset(n) for n in STEP_INPUTS[step]])
        try:
            result = STEP_FUNCS[step](run_id)
        except contract.ContractFailed as exc:
            run.fail(exc.body["message"])
            metrics.steps_total.labels(step, "contract_failed").inc()
            metrics.step_seconds.labels(step).observe(time.monotonic() - started)
            return JSONResponse(exc.body, status_code=422)
        except docs.NotImplementedYet as exc:
            run.fail(str(exc))
            return JSONResponse({"step": step, "error": str(exc)}, status_code=501)
        except Exception as exc:  # Kafka, MinIO, Postgres, contract chưa đạt...
            run.fail(f"{type(exc).__name__}: {exc}")
            metrics.steps_total.labels(step, "error").inc()
            metrics.step_seconds.labels(step).observe(time.monotonic() - started)
            return JSONResponse({"step": step, "error": f"{type(exc).__name__}: {exc}"[:500]},
                                status_code=500)
        outputs = result.pop("_outputs", [])
        run.complete([lineage.dataset(n, v, r) for n, v, r in outputs])
    # bronze không có sự kiện mới vẫn là ok: nhịp tim cho alert PipelineStalled
    metrics.steps_total.labels(step, "ok").inc()
    seconds = time.monotonic() - started
    metrics.step_seconds.labels(step).observe(seconds)
    return JSONResponse({"step": step, "airflow_run_id": run_id, **result, "seconds": round(seconds, 3)})


# ---------------------------------------------------------------------------
# Đọc dữ liệu đã công bố
# ---------------------------------------------------------------------------
@lru_cache(maxsize=16)
def _rows(name: str, version: int) -> tuple[dict[str, Any], ...]:
    """Đọc một version Delta cố định (bất biến) -> cache an toàn."""
    return tuple(lake.read(name, version=version).to_pylist())


def _published() -> dict[str, Any]:
    m = publish.manifest()
    if not m:
        raise HTTPException(404, "chưa công bố Gold lần nào")
    return m


@app.get("/publication")
def publication() -> dict[str, Any]:
    m = _published()
    return {k: m[k] for k in ("gold_version", "region_summary_version", "published_at",
                              "cdc_delay_seconds", "rows", "airflow_run_id")}


@app.get("/facts/{account_id}")
def fact(account_id: str):
    m = _published()
    for r in _rows("gold/account_facts", m["gold_version"]):
        if r["account_id"] == account_id:
            return {**r, "gold_version": m["gold_version"], "published_at": m["published_at"],
                    "source": "gold/account_facts"}
    return JSONResponse({"detail": "account not found", "account_id": account_id,
                         "gold_version": m["gold_version"]}, status_code=404)


@app.get("/facts")
def facts(region: str | None = None, segment: str | None = None,
          limit: int = Query(50, ge=1, le=500)) -> dict[str, Any]:
    m = _published()
    rows = [r for r in _rows("gold/account_facts", m["gold_version"])
            if (region is None or r["region"] == region) and (segment is None or r["segment"] == segment)]
    return {"gold_version": m["gold_version"], "published_at": m["published_at"],
            "count": len(rows[:limit]), "rows": rows[:limit]}


@app.get("/gold/region_summary")
def region_summary() -> dict[str, Any]:
    m = _published()
    return {"gold_version": m["gold_version"], "region_summary_version": m["region_summary_version"],
            "published_at": m["published_at"],
            "rows": list(_rows("gold/region_summary", m["region_summary_version"]))}


TABLES = ["bronze/cdc", "bronze/documents", "silver/accounts", "silver/orders",
          "silver/credit_requests", "silver/documents", "gold/account_facts", "gold/region_summary"]


@app.get("/tables")
def tables() -> dict[str, Any]:
    m = publish.manifest()
    return {"published_gold_version": m["gold_version"] if m else None,
            "tables": [d for d in (lake.describe(t) for t in TABLES) if d]}


@app.get("/lineage/events")
def lineage_events(limit: int = Query(20, ge=1, le=200)) -> dict[str, Any]:
    events = lineage.latest_events(limit)
    return {"count": len(events), "events": events}
