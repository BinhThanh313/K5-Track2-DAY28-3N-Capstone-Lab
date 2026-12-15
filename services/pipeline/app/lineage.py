"""Lineage theo OpenLineage RunEvent (START / COMPLETE / FAIL), lưu ở lineage/YYYYMMDD/*.json."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from . import lake

PRODUCER = "urn:vin-day28:pipeline"
SCHEMA_URL = "https://openlineage.io/spec/2-0-2/OpenLineage.json#/definitions/RunEvent"
NAMESPACE = "vin-day28"


def dataset(name: str, version: int | None = None, rows: int | None = None) -> dict[str, Any]:
    ds: dict[str, Any] = {"namespace": "s3://lake", "name": name}
    facets: dict[str, Any] = {}
    if version is not None:
        facets["version"] = version
    if rows is not None:
        facets["outputStatistics"] = {"rowCount": rows}
    if facets:
        ds["facets"] = facets
    return ds


class Run:
    """Một lần chạy bước: emit START khi tạo, COMPLETE/FAIL khi kết thúc."""

    def __init__(self, step: str, airflow_run_id: str, inputs: list[dict] | None = None):
        self.step = step
        self.airflow_run_id = airflow_run_id
        self.run_id = str(uuid.uuid4())
        self.inputs = inputs or []
        self._emit("START", [], [])

    def complete(self, outputs: list[dict] | None = None) -> None:
        self._emit("COMPLETE", self.inputs, outputs or [])

    def fail(self, message: str) -> None:
        self._emit("FAIL", self.inputs, [], {"errorMessage": {"message": message[:500]}})

    def _emit(self, event_type: str, inputs: list, outputs: list, extra: dict | None = None) -> None:
        now = datetime.now(timezone.utc)
        facets: dict[str, Any] = {"airflow_run_id": self.airflow_run_id}
        if extra:
            facets.update(extra)
        event = {
            "eventType": event_type,
            "eventTime": now.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
            "producer": PRODUCER,
            "schemaURL": SCHEMA_URL,
            "run": {"runId": self.run_id, "facets": facets},
            "job": {"namespace": NAMESPACE, "name": f"pipeline.{self.step}"},
            "inputs": inputs,
            "outputs": outputs,
        }
        # Tên file bắt đầu bằng thời điểm -> sắp xếp theo tên = theo thời gian
        key = (f"lineage/{now:%Y%m%d}/{now:%Y%m%dT%H%M%S%f}-{self.step}-"
               f"{event_type.lower()}-{self.run_id[:8]}.json")
        lake.put_json(key, event)


def latest_events(limit: int) -> list[dict]:
    keys = sorted(lake.list_keys("lineage/"), reverse=True)[:limit]
    return [e for e in (lake.get_json(k) for k in keys) if e]
