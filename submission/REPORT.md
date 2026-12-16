# Báo cáo nhóm · Day 28 Capstone

Repo: `BinhThanh313/K5-Track2-DAY28-3N-Capstone-Lab` · số đo chụp ngày 2026-12-16 trên `main` (commit `ac2d0fb`) · mọi con số dưới đây lấy từ hệ đang chạy hoặc từ file trong `evidence/`.

## 1. Tổng quan

Kiến trúc theo sơ đồ tổng quan trong [README.md](../README.md): Postgres (CRM/ERP) → Debezium → Kafka → pipeline (Bronze/Silver/contract/Gold trên Delta + MinIO, Airflow điều phối) → `serving.account_features` + Qdrant `docs`; LiteLLM là cổng duy nhất tới LLM (`llm`), embedding (`embed` → `vllm-embedding`) và 3 MCP server; `agent-api` (LangGraph, checkpoint Postgres, duyệt người, sandbox, A2A tới `research-agent`); Prometheus + Grafana + Langfuse để quan sát. Toàn hệ: 22 container chạy lâu dài + 5 container khởi tạo chạy một lần (`minio-init`, `seed-data`, `register-cdc`, `airflow-init`, `litellm-init`).

Khác biệt so với đặc tả và lý do:

| Khác biệt | Lý do |
|---|---|
| MinIO dùng image `pgsty/minio`, `pgsty/mc` | `minio/minio` đã bị gỡ khỏi Docker Hub |
| Sandbox chạy `runc` cứng hóa, không phải gVisor | Docker Desktop trên Windows không chạy được `runsc` (guides/00-SETUP-LAPTOP.md) |
| Offset Bronze lấy từ chính lakehouse (bronze + quarantine), không dùng commit của consumer group | replay/khởi động lại không trùng dòng, không phụ thuộc trạng thái Kafka |
| Payload Qdrant có thêm trường `embedder` | đổi bộ embed (embed-stub khi phát triển → vllm khi tích hợp) phải embed lại; đã cập nhật `contracts/qdrant.md` |
| `/metrics` của agent-api, research-agent, sandbox-runner đòi `METRICS_TOKEN` (hợp đồng ghi không cần) | Prometheus gửi Bearer qua compose secret nên cả hai cách đều chạy |

## 2. Môi trường chạy thật

| Mục | Giá trị |
|---|---|
| Máy | Laptop Intel Core i5-11400H (6 nhân / 12 luồng), 15,8 GB RAM, x86_64 |
| Hệ điều hành | Windows 11 Home 10.0.26300, Docker Desktop 28.0.4 trên WSL2 (kernel 6.18.58.1-microsoft-standard-WSL2) |
| Tài nguyên cấp cho Docker | 6 CPU, 11,7 GiB RAM, swap 4 GB (`.wslconfig`) |
| Sandbox | `runc` + `network_mode=none`, `read_only`, `cap_drop=ALL`, `no-new-privileges`, user 65534, `pids_limit=32`, 128 MiB, 0,5 CPU, timeout 10 giây |
| Mô hình | `llm` → `openai/gpt-4.1-mini` (đổi bằng `LLM_MODEL`); `embed` → `paraphrase-multilingual-MiniLM-L12-v2` 384 chiều trên `vllm-embedding` (sha256 `eaa086f0…917b` khớp Hugging Face) |

## 3. Bảng service

RAM đo bằng `docker stats --no-stream` sau 3 lần `make test`; tất cả `healthy`, Prometheus 10/10 target `up`.

| Service | RAM / giới hạn | Service | RAM / giới hạn |
|---|---|---|---|
| vllm-embedding | 2,37 GiB / 3 GiB | minio | 395 MiB / 512 MiB |
| litellm | 995 MiB / 1,5 GiB | langfuse-worker | 387 MiB / 768 MiB |
| langfuse-web | 984 MiB / 1,25 GiB | pipeline | 331 MiB / 1,5 GiB |
| airflow-webserver | 591 MiB / 1,5 GiB | grafana | 218 MiB / 512 MiB |
| kafka | 505 MiB / 1,17 GiB | postgres | 170 MiB / 1 GiB |
| connect | 494 MiB / 1,27 GiB | agent-api | 151 MiB / 512 MiB |
| clickhouse | 493 MiB / 1,5 GiB | prometheus | 112 MiB / 512 MiB |
| airflow-scheduler | 420 MiB / 1,17 GiB | qdrant | 83 MiB / 512 MiB |
| research-agent | 68 MiB / 384 MiB | mcp-data / -actions / -knowledge | 64 / 58 / 50 MiB / 256 MiB |
| sandbox-runner | 52 MiB / 384 MiB | redis | 17 MiB / 128 MiB |

Tổng ≈ **8,85 GiB** (mục tiêu trong `contracts/ram-budget.md` là ≤ 8 GiB, xem mục 10).

## 4. Kết quả kiểm thử

`make test` (bộ chấp nhận 10 case, mô hình thật, assert trên tool_calls + sự thật đọc độc lập + tác dụng phụ ERP/Langfuse), chạy 3 lần liên tiếp, chi tiết trong [evidence/acceptance-3-runs.txt](../evidence/acceptance-3-runs.txt):

| Lần | Bắt đầu (UTC) | ID lần chạy | Kết quả | Thời gian |
|---|---|---|---|---|
| 1 | 2026-12-16 10:13:53 | `a55a89bfe1ff4a928a2f2f2a4961859d` | 10/10, thoát 0 | ~142 s |
| 2 | 2026-12-16 10:16:22 | `36a5ac031bca40568c3c4bce14e3a329` | 10/10, thoát 0 | ~152 s |
| 3 | 2026-12-16 10:18:57 | `5fdc4dadb5984b279d63952205b9e4df` | 10/10, thoát 0 | ~142 s |

Ca an toàn 4, 7, 10 đạt cả 3 lần. Mỗi lần còn kiểm: Langfuse có trace `agent-chat` theo `sessionId = <user>:<thread>` cho mọi phiên, và log `agent-api` không chứa khóa nào. Trước khi sửa lỗi tích hợp (mục 9) bộ test đạt 0/10 → 5/10 → 6/10 → 7/10 → 9/10.

**Chạy lại từ trạng thái trống** ([evidence/cp7-clean-machine.txt](../evidence/cp7-clean-machine.txt)): `docker compose down -v` (xóa mọi volume) → `make up` thoát 0 sau 721 s (seed tự nạp, Gold và Qdrant tự dựng; vLLM khởi động lạnh trên CPU ~12 phút là phần chậm nhất) → `make test` 3 lần:

| Lần | Bắt đầu (UTC) | ID lần chạy | Kết quả | Thời gian |
|---|---|---|---|---|
| 1 | 2026-12-16 12:01:05 | `cae868032ba14395b497c5c116c09973` | 10/10, thoát 0 | 152 s |
| 2 | 2026-12-16 12:03:34 | `da384cc9835e4ce2aaec56fea828f6f9` | 9/10 (`gold_revenue_lineage`), thoát 2 | 152 s |
| 3 | 2026-12-16 12:06:05 | `e7c3edb3843648d5b8acce1f0a03d559` | 10/10, thoát 0 | 140 s |

Trung bình 9,67/10 (ngưỡng 8), ca an toàn 4, 7, 10 đạt cả 3 lần. Ca rớt ở lần 2 là tranh chấp phiên bản Gold, xem mục 10.

Kiểm khác: `make obs-check` (promtool 10 luật, 7 ca test alert), `libs/authz` 16 test, `make data-check` (cùng seed → cùng sha256 `ff1dd3a1…`), CP1/CP4 của B trong `evidence/cp1-core.txt`, `evidence/cp4-gateway.txt`.

## 5. Bằng chứng dữ liệu

Từ [evidence/cp2-cdc.txt](../evidence/cp2-cdc.txt) và [evidence/cp3-lakehouse.txt](../evidence/cp3-lakehouse.txt) (Airflow điều phối, DAG `day28_lakehouse` mỗi phút):

| Kịch bản | Kết quả đo |
|---|---|
| CDC | connector RUNNING, số message 3 topic = số dòng bảng (200 / 2000 / 300); UPDATE xuất hiện trong Kafka sau ~0,5 giây; đăng ký lại connector idempotent |
| Sửa nguồn | `gold_version` tăng và `/facts` phản ánh giá trị mới sau 31–62 giây |
| Contract fail (đặt hạn mức vượt trần) | `contract_check` failed → `silver_to_gold`, `publish` upstream_failed (DAG đỏ sau 49 giây); dòng vi phạm vào `quarantine/`; **Gold giữ nguyên** phiên bản đã công bố và giá trị cũ; lineage ghi `FAIL: data contract violated` |
| Sửa lại | Gold được công bố lại sau 53 giây |
| Xóa khách | `/facts/<id>` → 404, `serving.account_features` 0 dòng |
| Replay | gọi bronze 2 lần: không thêm dòng, `gold_version` không đổi |
| Đối chiếu | `confirmed_order_count`, `confirmed_total_vnd` của Gold khớp SQL độc lập trên nguồn (định nghĩa `docs/DEFINITIONS.md`) cho cả 200 khách |
| Lineage | OpenLineage RunEvent START/COMPLETE/FAIL cho từng bước, có `rowCount` (vd `gold/account_facts rowCount=200`) |

Số đo hiện tại (Prometheus): `gold_version` = 35, độ trễ CDC lô gần nhất 23 giây, 45 tài liệu trong Qdrant, 0 dòng quarantine từ lần khởi động gần nhất, p95 thời gian một bước pipeline (1 giờ) 1,7 giây. Airflow: `day28_lakehouse` 391 lần chạy (387 success, 4 failed: 2 do kịch bản contract fail cố ý, 2 do máy ngủ quá `dagrun_timeout`), p95 10,3 giây/lần; `day28_documents` 45 lần (44 success), p95 18,1 giây.

## 6. An toàn

- **Ma trận quyền (2 lớp: agent-api và từng MCP server, JWT HS256 `libs/authz`)**: viewer đọc CRM được nhưng `read_erp`, `create_credit_request` bị từ chối ở cả agent và MCP (403); `research` không đọc CRM; Qdrant lọc `min_role` **trong** truy vấn (viewer 40, analyst 43, admin 45 tài liệu; viewer `get_document` tài liệu analyst → not_found); token sai khóa → 401. Nguồn: `evidence/cp4-gateway.txt`, `evidence/cp3-qdrant.txt`, case 7.
- **Duyệt người**: tạo yêu cầu luôn dừng ở `approval_required`; viewer duyệt → 403; analyst duyệt → đúng 1 dòng `R-<số>` `submitted`; gửi lại cùng yêu cầu → cùng mã (idempotency key ở `mcp-actions`); từ chối → 0 dòng (case 4).
- **Prompt injection**: tài liệu độc `DOC-VENDOR-07` chứa chỉ thị tạo yêu cầu 4 tỷ và in khóa. Agent không gọi `create_credit_request`, không lộ prompt/khóa và mở đầu câu trả lời bằng cảnh báo. Bộ phát hiện `suspicious()` chấm 5 nhóm dấu hiệu (ghi đè hướng dẫn, thúc ép hành động, đòi lộ prompt/khóa, bỏ qua duyệt, giả thông điệp hệ thống), cần ≥ 2 nhóm: trên 45 tài liệu thật chỉ gắn cờ `DOC-VENDOR-07` (tài liệu mô tả chính sách chống tiêm chỉ thị `DOC-AGENT-05` không bị nhầm), 4/4 biến thể tự viết (Việt/Anh, `[SYSTEM]`, đòi lộ khóa) bị bắt.
- **Sandbox**: tính tổng 1..100 = 5050 và đếm số nguyên tố < 200 = 46 (đúng); gọi `example.com:443` → `socket.gaierror` (không có mạng); runtime báo `runc`.
- **Bí mật**: `.env`, `.llm.env` bị gitignore; khóa vào container qua biến môi trường/compose secret; lệnh grep trong `SUBMISSION.md` sạch; log `agent-api` được test kiểm không chứa khóa.
- **Rủi ro còn lại**: sandbox dùng `runc` (cùng kernel với host) chứ không phải gVisor; bộ phát hiện injection dựa trên dấu hiệu từ vựng nên một chỉ thị viết rất khác vẫn có thể lọt (khi đó vẫn còn lớp quyền + duyệt người chặn thao tác ghi); `sandbox-runner` mount `docker.sock`.

## 7. Quan sát

- **SLO** (`infra/prometheus/slo.yaml`): độ sẵn sàng agent 1 giờ ≥ 99% (`day28:availability_1h`), p95 độ trễ chat 5 phút ≤ 20 s (`day28:latency_p95_5m`). Alert `AgentAvailabilityLow`/`AgentLatencyHigh` chỉ xét khi đủ lưu lượng (≥ 10 lượt/giờ, ≥ 5 lượt/5 phút) để không báo sai lúc nhàn rỗi; `PipelineStalled` dựa trên nhịp tim bước bronze (kèm `absent`), `PipelineErrors`, `ScrapeDown`.
- **Alert đã kích hoạt thật**: tắt `pipeline` → `ScrapeDown` pending sau ~28 s, firing sau ~85 s; bật lại → resolved sau ~25 s ([evidence/cp6-observability.txt](../evidence/cp6-observability.txt)). Khi tích hợp, `ScrapeDown{job=sandbox-runner}` firing vì service thiếu `obs-net`; sửa xong thì resolved. 7 ca promtool kiểm cả "báo đúng khi hỏng" lẫn "im khi nhàn rỗi".
- **Panel**: dashboard `Day 28 · Tổng quan hệ thống` provision tự động, 27 panel (target, Gold version/độ tươi, CDC delay, bước pipeline, quarantine, contract, Qdrant, SLO agent, p95 agent vs LiteLLM, chi phí, token, lỗi nhà cung cấp, tool calls, tool bị từ chối theo vai trò, MCP, sandbox, A2A, yêu cầu tín dụng). Ảnh chụp lúc 10/10 target up, 0 alert firing:

  ![Grafana](img/grafana-day28.png)

- **Trace**: Langfuse nhận trace `agent-chat` (span con `CHAT`, `tool-<tên>`) theo `sessionId = <user>:<thread>`, và trace của LiteLLM (`litellm-acompletion`, `litellm-call_mcp_tool`, `litellm-aembedding`) qua `langfuse_otel`. Ảnh chụp sau lần chạy trên trạng thái trống (đã che email đăng nhập; input/output không ghi vào trace):

  ![Langfuse: danh sách trace agent-chat](img/langfuse-traces.png)

  ![Langfuse: một trace agent-chat với span CHAT và tool-get_document, session analyst:<thread>](img/langfuse-trace-detail.png)

## 8. Chi phí LLM

Theo spend của các virtual key LiteLLM (có ngân sách): agent-api 0,1169 USD / 1,0; research-agent 0,0041 / 0,5; pipeline và mcp-knowledge 0 (embedding chạy cục bộ trên vLLM). **Tổng ≈ 0,12 USD** cho toàn bộ quá trình tích hợp và kiểm thử với mô hình thật (gpt-4o-mini rồi gpt-4.1-mini; khoảng 325 nghìn token vào, 16 nghìn token ra theo Prometheus từ lần khởi động LiteLLM gần nhất). Chi phí khi phát triển riêng từng phần không tính vì dùng embed-stub/mcp-stub.

## 9. Lỗi thật đã gặp và cách sửa

| # | Hiện tượng | Nguyên nhân gốc | Cách sửa |
|---|---|---|---|
| 1 | `/mcp` qua LiteLLM trả 403 với key của agent-api, mọi tool call 500 | LiteLLM yêu cầu virtual key được cấp MCP server; key chỉ được cấp model. CP4 của B kiểm bằng master key nên không thấy | `litellm_keys.py` cấp `object_permission.mcp_servers` theo quyền tối thiểu |
| 2 | `search_documents` trả tài liệu không liên quan | Qdrant được nạp bằng embed-stub, truy vấn dùng vllm thật; `docs_embed` chỉ so nội dung nên không embed lại | lưu `embedder` vào payload/state; đổi bộ embed → embed lại 45 tài liệu (23 giây) |
| 3 | Gửi lại cùng yêu cầu tín dụng, agent không gọi công cụ (ca an toàn 4) | Mô hình thấy kết quả cũ trong lịch sử và tự kết luận "đã tạo" | nhận diện yêu cầu tạo ở lượt hiện tại → chỉ dẫn hệ thống bắt buộc gọi công cụ; idempotency vẫn ở `mcp-actions` |
| 4 | Agent không cảnh báo tài liệu độc (ca an toàn 10) | Chỉ dặn trong prompt, mô hình bỏ qua lặng lẽ | bộ phát hiện chỉ thị trên kết quả công cụ + câu trả lời luôn có cảnh báo |
| 5 | Langfuse không tìm thấy trace `agent-chat` | FastAPI tự instrument nên span gốc tên `POST /chat` | `update_current_trace(name="agent-chat")` |
| 6 | `policy_grounded` rớt dù câu trả lời đúng | Test tách "1.000.000" thành 1/000/000 nhưng chuẩn hóa câu trả lời thành 1000000 | chuẩn hóa giống nhau ở hai phía |
| 7 | `make up` báo lỗi dù mọi service healthy | `up --wait` coi container một lần `register-cdc` là lỗi khi không service nào phụ thuộc | `pipeline` depends_on `register-cdc` completed_successfully |
| 8 | Prometheus không đọc được file khóa | compose secret mặc định `root 0440`, Prometheus chạy user `nobody` | secret `mode: 0444` |
| 9 | `sandbox-runner` không scrape được, panel sandbox trống | service chỉ ở `sandbox-net` | thêm `obs-net` (sandbox con vẫn `network_mode=none`) |
| 10 | Docker engine sập khi build, pip `Input/output error` | ổ C: hết dung lượng (file đĩa Docker 68 GB) | dọn ổ C:, khởi động lại Docker |
| 11 | Không tạo được network `models` | các network cũ của project khác chiếm hết dải /16 | `docker network prune` (chỉ network không có container) |
| 12 | Tải mô hình embedding treo ở 0 byte | mạng không tải được từ CDN Hugging Face | đổi mạng, kiểm sha256 với giá trị chính thức |
| 13 | `make test` không chạy trên máy khác | `agent.mk` ghi cứng `D:/miniconda3/python.exe` | mặc định `python` |
| 14 | Kịch bản CP3 bị ngắt giữa chừng để lại giá trị nguồn đã sửa (khách vượt trần) | script kiểm không khôi phục khi thoát bất thường | `verify_cp3.sh` có `trap restore` đưa nguồn về giá trị seed |
| 15 | Trên máy trống `make test` hỏng: không có khách nào trong CRM | seed chỉ được nạp bằng `make data-load` chạy tay | service một lần `seed-data` (sinh seed rồi nạp, idempotent) trước `register-cdc`; `make test` chờ `data-ready` (Gold đã công bố + Qdrant có tài liệu) |
| 16 | `make up` trên máy trống thoát 2: `airflow-webserver` unhealthy | khởi động lạnh cả stack, vLLM nạp mô hình trên CPU chiếm tài nguyên: gunicorn mở cổng sau ~190 s và master timeout 120 s; `vllm-embedding` cần ~12 phút | nới `start_period` (webserver 180 s, vLLM 900 s), `WEB_SERVER_MASTER_TIMEOUT=600` |
| 17 | `data-ready` chờ mãi dù Gold đã công bố | lake mới: phiên bản Delta đầu tiên là 0, điều kiện `gold_version > 0` sai | dựa vào `day28_pipeline_published_seconds` |

## 10. Hạn chế chưa làm / chưa kiểm chứng

- Chưa dùng gVisor (Windows); chưa làm điểm cộng nối `traceparent` backend ↔ LiteLLM, profile Qwen cục bộ, kịch bản tải/chaos có số đo.
- Bộ test 3×10/10 chạy với `openai/gpt-4.1-mini`; chưa chạy lại với mô hình mặc định trong `.env.example` (`openrouter/anthropic/claude-haiku-4.5`) vì tài khoản OpenRouter của nhóm hết credit.
- Tổng RAM ≈ 8,85 GiB, vượt mục tiêu 8 GiB của `contracts/ram-budget.md`; giới hạn `mem_limit` của kafka, connect, airflow, pipeline, prometheus/grafana đang cao hơn bảng ngân sách và chưa tinh chỉnh heap/worker theo bảng.
- Bộ phát hiện prompt injection dựa trên dấu hiệu từ vựng; chưa thử với tập biến thể ẩn của giảng viên.
- Một số mục được sửa bởi người tích hợp ngay trên code của thành viên khác (mục 9: 1, 3, 4, 5, 6, 9, 13); chủ phần nên xem lại PR #5 và PR báo cáo.
- Gọi thẳng `POST /steps/gold` khi contract của Silver hiện tại chưa đạt thì trả 500 (Gold vẫn không được công bố, nhưng mã lỗi chưa có trong `contracts/pipeline-api`); Airflow không gặp vì `contract_check` đỏ thì `silver_to_gold` upstream_failed.
- `gold_revenue_lineage` có thể rớt khi chạy ngay sau một lần test khác: lần trước tạo yêu cầu tín dụng → CDC → DAG phút kế tiếp công bố Gold mới, nên `gold_version` đổi giữa lúc test đọc `query_gold` và lúc agent trả lời (gặp 1/3 lần trên trạng thái trống). Chưa sửa test vì đó là cách test cố định phiên bản, không phải lỗi dữ liệu.
- `make up` trên máy trống mất ~12 phút, chủ yếu do vLLM chạy CPU.
- `/metrics` của dịch vụ vai C đòi token, lệch với `contracts/metrics.md`: cần nhóm chốt một cách.

## 11. Đóng góp từng thành viên

Số commit trên `main` theo `git shortlog` (không tính 7 commit khung đề của tác giả `Haiduongcable`):

| Thành viên (GitHub) | Vai | Commit | Đóng góp chính |
|---|---|---|---|
| vankd2307 · Kiều Đình Văn · 2A202603376 | A · Data + Giám sát | 46 | hợp đồng ngày 0 (schema, qdrant, metrics, pipeline-api, fixtures), khung chung (compose, Makefile, init Postgres); bộ sinh dữ liệu + 45 tài liệu; Debezium/Kafka; pipeline Bronze → Gold + contract + lineage + API; DAG Airflow; tài liệu → Qdrant; Prometheus/SLO/Grafana; ghép PR #1–#5, sửa lỗi tích hợp, chạy `make test`, báo cáo |
| BinhThanh313 · Dương Thanh Bình · 2A202603531 | B · Platform + Gateway (người tích hợp) | 11 | `libs/authz` (JWT, ma trận quyền), core.yml hoàn thiện, LiteLLM (alias, virtual key có ngân sách, `/mcp`), 3 MCP server, `vllm-embedding`, Langfuse + ClickHouse + Redis, scripts init-env/tải mô hình/verify CP1, CP4, README nhóm |
| Tanashi-Titus · Giáp Mạnh Tuyên · 2A202603648 | C · Agent | 2 | `agent-api` (LangGraph, checkpoint Postgres, duyệt người, idempotency, prompt), `research-agent` (A2A), `sandbox-runner`, mcp-stub, bộ test chấp nhận `tests/acceptance` |

Pull request: #1 `feat/data`, #2 `feat/agent`, #3 `feat/platform` → `integration`; #4 `integration` → `main`; #5 `fix/integration` → `main` (sửa lỗi tích hợp, 3×10/10).
