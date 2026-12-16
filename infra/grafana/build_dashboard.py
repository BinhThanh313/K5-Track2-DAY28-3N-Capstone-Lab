"""Sinh infra/grafana/dashboards/day28.json (vai A).

Viết dashboard bằng code thay vì sửa JSON tay: mỗi panel là một dòng, dễ review, dễ thêm.
    python infra/grafana/build_dashboard.py
Mọi truy vấn dùng tên metric trong contracts/metrics.md. Không có dữ liệu thật nào ở đây.
"""
import json
from pathlib import Path

DS = {"type": "prometheus", "uid": "prometheus"}
OUT = Path(__file__).parent / "dashboards" / "day28.json"

panels: list[dict] = []
_id = 0


def _next_id() -> int:
    global _id
    _id += 1
    return _id


def row(title: str, y: int) -> None:
    panels.append({"id": _next_id(), "type": "row", "title": title, "collapsed": False,
                   "gridPos": {"h": 1, "w": 24, "x": 0, "y": y}, "panels": []})


def panel(kind, title, targets, x, y, w=6, h=7, unit=None, desc="", **extra):
    """targets: list[(expr, legend)]."""
    p = {
        "id": _next_id(), "type": kind, "title": title, "description": desc, "datasource": DS,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "targets": [{"refId": chr(65 + i), "datasource": DS, "expr": e, "legendFormat": lg}
                    for i, (e, lg) in enumerate(targets)],
        "fieldConfig": {"defaults": {}, "overrides": []},
        "options": {},
    }
    if unit:
        p["fieldConfig"]["defaults"]["unit"] = unit
    if kind == "timeseries":
        p["options"] = {"legend": {"displayMode": "list", "placement": "bottom"},
                        "tooltip": {"mode": "multi"}}
    if kind == "stat":
        p["options"] = {"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "value",
                        "graphMode": "area", "textMode": "auto"}
    for k, v in extra.items():
        if k == "thresholds":
            p["fieldConfig"]["defaults"]["thresholds"] = {"mode": "absolute", "steps": v}
        elif k == "mappings":
            p["fieldConfig"]["defaults"]["mappings"] = v
        else:
            p[k] = v
    panels.append(p)


GREEN, RED, ORANGE = "green", "red", "orange"

# ---------------- Tổng quan ----------------
row("Tổng quan", 0)
panel("stat", "Target up / tổng", [("sum(up)", "up"), ("count(up)", "tổng")], 0, 1,
      desc="10 target theo contracts/metrics.md")
panel("stat", "Gold version đã công bố", [("day28_pipeline_gold_version", "gold")], 6, 1,
      desc="Phiên bản Gold mà API đang phục vụ (đổi khi publish)")
panel("stat", "Độ tươi Gold", [("time() - day28_pipeline_published_seconds", "tuổi")], 12, 1,
      unit="s", desc="Chỉ để xem, không alert: Gold chỉ đổi khi nguồn đổi",
      thresholds=[{"color": GREEN, "value": None}, {"color": ORANGE, "value": 3600}])
panel("stat", "Alert đang firing", [('count(ALERTS{alertstate="firing"}) or vector(0)', "firing")],
      18, 1, thresholds=[{"color": GREEN, "value": None}, {"color": RED, "value": 1}])
panel("state-timeline", "Trạng thái từng target", [("up", "{{job}}")], 0, 8, w=16, h=8,
      mappings=[{"type": "value", "options": {"0": {"text": "DOWN", "color": RED},
                                               "1": {"text": "UP", "color": GREEN}}}])
panel("table", "Alert đang hoạt động", [('ALERTS{alertstate=~"firing|pending"}', "")], 16, 8, w=8, h=8,
      options={"showHeader": True}, transformations=[{"id": "labelsToFields"}],
      desc="AgentAvailabilityLow, AgentLatencyHigh, PipelineStalled, PipelineErrors, ScrapeDown")
panels[-1]["targets"][0].update({"instant": True, "format": "table"})

# ---------------- Pipeline dữ liệu (vai A) ----------------
row("Pipeline dữ liệu", 16)
panel("timeseries", "Độ trễ CDC (nguồn → bronze)", [("day28_pipeline_cdc_delay_seconds", "cdc delay")],
      0, 17, w=8, unit="s", desc="now - source.ts_ms của lô gần nhất")
panel("timeseries", "Bước pipeline theo kết quả (lần/phút)",
      [("sum by (step, outcome) (increase(day28_pipeline_steps_total[1m])) > 0", "{{step}} {{outcome}}")],
      8, 17, w=8)
panel("timeseries", "p95 thời gian mỗi bước",
      [("histogram_quantile(0.95, sum by (le, step) (rate(day28_pipeline_step_seconds_bucket[5m])))",
        "{{step}}")], 16, 17, w=8, unit="s")
panel("timeseries", "Sự kiện vào bronze theo topic (lần/5 phút)",
      [("sum by (topic) (increase(day28_pipeline_bronze_rows_total[5m]))", "{{topic}}")], 0, 24, w=8)
panel("timeseries", "Dòng vào quarantine (5 phút)",
      [("sum by (reason) (increase(day28_pipeline_quarantine_rows_total[5m]))", "{{reason}}")], 8, 24, w=8)
panel("timeseries", "Vi phạm contract theo check (15 phút)",
      [("sum by (dataset, check) (increase(day28_pipeline_contract_failures_total[15m])) > 0",
        "{{dataset}}.{{check}}")], 16, 24, w=8)
panel("stat", "Tài liệu trong Qdrant", [("day28_pipeline_docs_indexed", "points")], 0, 31, w=8, h=5)
panel("stat", "Contract fail (24 giờ)",
      [('sum(increase(day28_pipeline_steps_total{outcome="contract_failed"}[24h])) or vector(0)', "")],
      8, 31, w=8, h=5, thresholds=[{"color": GREEN, "value": None}, {"color": ORANGE, "value": 1}])
panel("stat", "Lỗi bước pipeline (24 giờ)",
      [('sum(increase(day28_pipeline_steps_total{outcome="error"}[24h])) or vector(0)', "")],
      16, 31, w=8, h=5, thresholds=[{"color": GREEN, "value": None}, {"color": RED, "value": 1}])

# ---------------- Agent & LLM (vai B/C) ----------------
row("Agent & LLM", 36)
panel("stat", "Độ sẵn sàng agent 1 giờ (SLO 99%)", [("day28:availability_1h", "availability")],
      0, 37, w=6, unit="percentunit",
      thresholds=[{"color": RED, "value": None}, {"color": GREEN, "value": 0.99}])
panel("timeseries", "p95 độ trễ: agent vs LiteLLM (SLO 20s)",
      [("day28:latency_p95_5m", "agent p95"), ("day28:litellm_latency_p95_5m", "litellm p95")],
      6, 37, w=9, unit="s")
panel("timeseries", "Lượt chat theo kết quả (5 phút)",
      [("sum by (outcome) (increase(day28_agent_chats_total[5m]))", "{{outcome}}")], 15, 37, w=9)
panel("timeseries", "Chi phí LLM (USD/giờ)",
      [("sum(increase(litellm_spend_metric_total[1h]))", "spend")], 0, 44, w=8, unit="currencyUSD")
panel("timeseries", "Token vào / ra (5 phút)",
      [("sum(increase(litellm_input_tokens_metric_total[5m]))", "vào"),
       ("sum(increase(litellm_output_tokens_metric_total[5m]))", "ra")], 8, 44, w=8)
panel("timeseries", "Lỗi gọi nhà cung cấp LLM (5 phút)",
      [("sum by (requested_model) (increase(litellm_deployment_failure_responses_total[5m]))",
        "{{requested_model}}")], 16, 44, w=8)

# ---------------- Công cụ, sandbox, A2A ----------------
row("Công cụ, sandbox, A2A", 51)
panel("bargauge", "Tool calls theo tên (1 giờ)",
      [("sort_desc(sum by (tool) (increase(day28_agent_tool_calls_total[1h])))", "{{tool}}")], 0, 52, w=8,
      options={"orientation": "horizontal", "displayMode": "basic", "showUnfilled": True,
               "reduceOptions": {"calcs": ["lastNotNull"], "values": False}})
panels[-1]["targets"][0].update({"instant": True})
panel("timeseries", "Tool bị từ chối theo vai trò (1 giờ)",
      [("sum by (role, tool) (increase(day28_agent_tool_denied_total[1h]))", "agent {{role}} {{tool}}"),
       ("sum by (role, tool) (increase(day28_mcp_tool_denied_total[1h]))", "mcp {{role}} {{tool}}")],
      8, 52, w=8)
panel("timeseries", "MCP tool calls theo kết quả (5 phút)",
      [("sum by (server, outcome) (increase(day28_mcp_tool_calls_total[5m]))", "{{server}} {{outcome}}")],
      16, 52, w=8)
panel("timeseries", "Sandbox runs theo kết quả (5 phút)",
      [("sum by (outcome) (increase(day28_sandbox_runs_total[5m]))", "{{outcome}}")], 0, 59, w=8)
panel("timeseries", "A2A tasks theo kết quả (5 phút)",
      [("sum by (outcome) (increase(day28_a2a_tasks_total[5m]))", "{{outcome}}")], 8, 59, w=8)
panel("timeseries", "Yêu cầu tín dụng (5 phút)",
      [("sum by (result) (increase(day28_credit_requests_total[5m]))", "{{result}}")], 16, 59, w=8,
      desc="created / replay (idempotency) / rejected")

dashboard = {
    "uid": "day28-overview",
    "title": "Day 28 · Tổng quan hệ thống",
    "tags": ["day28"],
    "timezone": "browser",
    "schemaVersion": 39,
    "version": 1,
    "editable": False,
    "refresh": "10s",
    "time": {"from": "now-1h", "to": "now"},
    "panels": panels,
}

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
n = sum(1 for p in panels if p["type"] != "row")
print(f"{OUT.name}: {n} panel")
