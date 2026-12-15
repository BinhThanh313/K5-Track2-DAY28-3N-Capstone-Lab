# Hợp đồng metrics (Prometheus)

Người soạn: vai A (dựng Prometheus, SLO, Grafana). Mỗi service tự phát metric của mình. Muốn đổi tên hoặc nhãn thì mở PR sửa file này trước, vì dashboard và alert dựa vào đúng các tên này.

Tên có dấu ★ là **bắt buộc** theo [API-SPEC](../docs/API-SPEC.md). Các tên còn lại nhóm thêm để đủ panel.

## Quy ước chung

- Mỗi service tự viết đều có `GET /metrics` (thư viện `prometheus_client`), **không cần token**, chỉ đi trên mạng nội bộ (không publish ra host ngoài cổng đã có).
- Tiền tố `day28_`. Counter kết thúc bằng `_total`. Thời lượng tính bằng giây.
- Nhãn chỉ nhận giá trị trong danh sách liệt kê bên dưới. **Không** đưa `account_id`, `thread_id`, câu hỏi hay token vào nhãn.

## Mục tiêu scrape (10 target, `scrape_interval: 10s`)

Cổng trong container là **đề xuất**, B chốt trong compose. Nếu B đổi cổng thì chỉ cần sửa `prometheus.yml`.

| job | target | path | Ghi chú |
|---|---|---|---|
| `agent-api` | `agent-api:8000` | `/metrics` | C |
| `litellm` | `litellm:4000` | `/metrics/` | B. **Phải có `/` cuối**, thiếu thì 307 |
| `mcp-data` | `mcp-data:8000` | `/metrics` | B |
| `mcp-knowledge` | `mcp-knowledge:8000` | `/metrics` | B |
| `mcp-actions` | `mcp-actions:8000` | `/metrics` | B |
| `pipeline` | `pipeline:8000` | `/metrics` | A |
| `research-agent` | `research-agent:8000` | `/metrics` | C |
| `sandbox-runner` | `sandbox-runner:8000` | `/metrics` | C |
| `qdrant` | `qdrant:6333` | `/metrics` | Qdrant bật API key: Prometheus gửi `api-key` qua `authorization` (`credentials_file`) |
| `prometheus` | `localhost:9090` | `/metrics` | |

## agent-api (C)

| Metric | Loại | Nhãn | Ý nghĩa |
|---|---|---|---|
| ★ `day28_agent_chats_total` | counter | `outcome` = `done\|approval_required\|error` | mỗi lượt `/chat` và `/chat/resume`. `error` = lỗi 5xx; 4xx (401/403/422) không tính |
| ★ `day28_agent_chat_seconds` | histogram | | thời gian xử lý một lượt; buckets `0.5,1,2,5,10,15,20,30,60,120` |
| `day28_agent_tool_calls_total` | counter | `tool` (tên ngắn) | mỗi lần agent gọi công cụ |
| ★ `day28_agent_tool_denied_total` | counter | `tool`, `role` | công cụ bị từ chối ở lớp backend (stub "TỪ CHỐI") hoặc `/tools/call` trả 403 |
| `day28_agent_approvals_total` | counter | `decision` = `approved\|rejected\|forbidden` | `/chat/resume`; `forbidden` = viewer bị 403 |

## MCP servers (B)

| Metric | Loại | Nhãn | Ý nghĩa |
|---|---|---|---|
| `day28_mcp_tool_calls_total` | counter | `server`, `tool`, `outcome` = `ok\|denied\|invalid\|error` | mỗi lời gọi công cụ |
| `day28_mcp_tool_denied_total` | counter | `server`, `tool`, `role` | lớp kiểm quyền thứ 2 (tại MCP) |
| `day28_mcp_tool_seconds` | histogram | `server`, `tool` | thời gian xử lý |
| `day28_credit_requests_total` | counter | `result` = `created\|replay\|rejected` | `mcp-actions`: tạo mới / trả lại theo idempotency key / bị từ chối |

## pipeline (A)

| Metric | Loại | Nhãn | Ý nghĩa |
|---|---|---|---|
| ★ `day28_pipeline_steps_total` | counter | `step` (9 bước), `outcome` = `ok\|error\|contract_failed` | mỗi lần gọi `/steps/{step}`. **`bronze` không có sự kiện mới vẫn là `ok`**: đây là nhịp tim cho alert `PipelineStalled` |
| `day28_pipeline_step_seconds` | histogram | `step` | thời gian mỗi bước |
| ★ `day28_pipeline_gold_version` | gauge | | `gold_version` đã **công bố** |
| ★ `day28_pipeline_published_seconds` | gauge | | Unix timestamp của lần publish gần nhất (độ tươi = `time() - x`). Chỉ hiện trên panel, **không** dùng làm alert |
| ★ `day28_pipeline_cdc_delay_seconds` | gauge | | độ trễ từ lúc nguồn ghi (`source.ts_ms`) tới lúc vào bronze, lấy theo lô gần nhất |
| `day28_pipeline_bronze_rows_total` | counter | `topic` | số sự kiện đã nối vào bronze |
| `day28_pipeline_quarantine_rows_total` | counter | `reason` = `envelope\|contract` | số dòng đưa vào quarantine |
| `day28_pipeline_contract_failures_total` | counter | `dataset`, `check` | mỗi check vi phạm (trong một lần chạy contract) |
| `day28_pipeline_docs_indexed` | gauge | | số point trong Qdrant `docs` |

## sandbox-runner (C)

| Metric | Loại | Nhãn | Ý nghĩa |
|---|---|---|---|
| ★ `day28_sandbox_runs_total` | counter | `outcome` = `ok\|error\|timeout` | `ok` = exit 0; `error` = exit ≠ 0 hoặc OOM; `timeout` = quá hạn bị kill |
| `day28_sandbox_run_seconds` | histogram | | thời gian chạy |

## research-agent (C)

| Metric | Loại | Nhãn | Ý nghĩa |
|---|---|---|---|
| ★ `day28_a2a_tasks_total` | counter | `outcome` = `completed\|failed` | mỗi tác vụ A2A |
| `day28_a2a_task_seconds` | histogram | | thời gian một tác vụ |

## LiteLLM và Qdrant (có sẵn, không tự đặt tên)

LiteLLM `v1.111.0` có callback `prometheus`. Tên dự kiến, **B kiểm lại trên `/metrics/` thật** rồi sửa bảng này:

| Dùng cho panel | Metric dự kiến |
|---|---|
| chi phí LLM | `litellm_spend_metric_total` |
| token vào / ra | `litellm_input_tokens_metric_total`, `litellm_output_tokens_metric_total` (hoặc `litellm_total_tokens_metric_total`) |
| độ trễ LiteLLM p95 | `litellm_request_total_latency_metric_bucket` |
| lỗi gọi nhà cung cấp | `litellm_deployment_failure_responses_total` |

Qdrant: dùng `collections_total`, `rest_responses_total`... cho panel phụ.

## Biểu thức SLO và alert (dựa trên các tên ở trên, A cài trong `infra/prometheus/slo.yaml`)

| Tên | Biểu thức (tóm tắt) | Điều kiện |
|---|---|---|
| `day28:availability_1h` | `sum(increase(day28_agent_chats_total{outcome!="error"}[1h])) / sum(increase(day28_agent_chats_total[1h]))` | alert `AgentAvailabilityLow` nếu < 0.99 **và** ≥ 10 lượt chat/giờ |
| `day28:latency_p95_5m` | `histogram_quantile(0.95, sum by (le) (rate(day28_agent_chat_seconds_bucket[5m])))` | alert `AgentLatencyHigh` nếu > 20s **và** ≥ 5 lượt chat trong 5 phút |
| `PipelineStalled` | `sum(increase(day28_pipeline_steps_total{step="bronze",outcome="ok"}[15m])) == 0` (kèm `absent(...)`) | 15 phút không có nhịp tim |
| `PipelineErrors` | `sum(increase(day28_pipeline_steps_total{outcome=~"error\|contract_failed"}[10m])) > 0` | |
| `ScrapeDown` | `up == 0` | `for: 1m` |
