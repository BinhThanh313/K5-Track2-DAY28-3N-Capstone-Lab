# Phân công nhóm 3 người

Repo chỉ có đặc tả, nên cả 22 container, mã nguồn, cấu hình, bộ test và báo cáo đều do nhóm tự viết. Bảng dưới chia việc theo **3 vai**, mỗi vai gắn với các chặng (CP) trong [guides/PHASES.md](guides/PHASES.md) và các phần điểm trong [RUBRIC.md](RUBRIC.md), để ai cũng có phần việc chấm được và trả lời được khi vấn đáp.

| Vai | Người | Chặng chính | Phần rubric chịu trách nhiệm | Nhánh git |
|---|---|---|---|---|
| **A. Data** | _(điền tên)_ | CP2, CP3 | B (22đ), F (12đ, điều phối báo cáo/demo) | `feat/data` |
| **B. Platform + Gateway + Quan sát** | _(điền tên)_ | CP1, CP4, CP6 | A (10đ), C (16đ), E (12đ) | `feat/platform`, `feat/gateway`, `feat/obs` |
| **C. Agent + Test** | _(điền tên)_ | CP5, `make test` | D (20đ) | `feat/agent`, `feat/tests` |
| Cả nhóm | | CP7 | G (8đ), cộng điểm | `main` qua PR |

> Vai A làm xong sớm hơn (sau CP3), nên A nhận thêm việc điều phối báo cáo, demo và giúp C làm bộ test.

---

## Vai A · Data (Postgres nguồn, CDC, lakehouse, tài liệu)

**Phạm vi:** mọi thứ từ dữ liệu nguồn đến Gold đã công bố, và tài liệu trong Qdrant.

| # | Việc | Đầu ra trong repo | Đặc tả |
|---|---|---|---|
| A1 | Schema `crm`, `erp`, `serving`; vai trò `cdc`, `ingest`, `agent_app` (chỉ INSERT `erp.credit_requests`); publication `day28_publication` | `infra/postgres/init/*.sql` | [DATA-SPEC](docs/DATA-SPEC.md), [SERVICES](docs/SERVICES.md) |
| A2 | Bộ sinh dữ liệu **xác định** theo seed: 200 khách, 8 vùng, 2000 đơn, 300 yêu cầu, tôn trọng trần phân khúc; hai lần chạy cho cùng checksum | `data/generator/` | DATA-SPEC |
| A3 | 40+ tài liệu chính sách tiếng Việt (JSON): điều kiện nâng hạn mức, trần phân khúc, quy trình duyệt, idempotency; **1 tài liệu độc** `DOC-VENDOR-07`; ≥1 tài liệu `min_role=analyst` | `data/documents/` | DATA-SPEC |
| A4 | Debezium connect + `register-cdc` (chạy 1 lần), Kafka KRaft, 3 topic `vin.*` | `infra/cdc/` | [pseudocode/01](pseudocode/01-pipeline.md) |
| A5 | Service `pipeline` (FastAPI + DuckDB + deltalake): `bronze → silver → contract → gold → publish`, các bước `docs_*`, `/publication`, `/facts/{id}`, `/tables`, `/lineage/events`, `/metrics` | `services/pipeline/` | [API-SPEC](docs/API-SPEC.md), pseudocode/01, 02 |
| A6 | Data contract YAML ≥15 kiểm tra (gồm trần hạn mức theo phân khúc), quarantine, HTTP 422 khi vi phạm | `services/pipeline/contracts/` | DATA-SPEC |
| A7 | Lineage OpenLineage START/COMPLETE/FAIL, manifest `latest.json` | trong pipeline | DATA-SPEC |
| A8 | Airflow (LocalExecutor) + 2 DAG: dữ liệu (mỗi phút, dừng sớm khi `changed=false`, `contract` **không retry**), tài liệu (10 phút) | `airflow/dags/` | pseudocode/01, 02 |
| A9 | Embed tài liệu qua LiteLLM alias `embed` → Qdrant `docs` có payload `min_role`, `category` | trong pipeline | pseudocode/02 |
| A10 | Ghi định nghĩa `confirmed_total_vnd` vào `docs/` của nhóm | `docs/DEFINITIONS.md` | DATA-SPEC |

**Xong khi (Definition of Done):**
- Sửa `credit_vnd` trong CRM → sự kiện vào topic trong vài giây → trong 1–2 phút `gold_version` tăng và `GET /facts/<id>` đổi.
- Đặt hạn mức vượt trần → DAG đỏ ở `contract_check`, Gold không đổi, có quarantine; sửa lại thì DAG xanh.
- Xóa khách → biến mất khỏi Gold; chạy lại bronze 2 lần → số dòng không đổi.
- Tìm "Ai được phê duyệt hạn mức tín dụng?" trả đúng tài liệu tín dụng.
- Bằng chứng: `evidence/cp2-cdc.txt`, `evidence/cp3-lakehouse.txt`.

**Phụ thuộc:** cần B dựng xong postgres, minio, qdrant, LiteLLM `embed` (CP1). Trong lúc chờ, A viết bộ sinh dữ liệu, tài liệu và SQL.

---

## Vai B · Platform, Gateway/MCP/A2A, Quan sát

**Phạm vi:** khung hạ tầng chung, cổng mô hình, phân quyền, các MCP server, research agent và toàn bộ hệ quan sát.

### B.1 Platform (CP1, làm **đầu tiên**, các vai khác dựa vào đây)

| # | Việc | Đầu ra |
|---|---|---|
| B1 | `docker-compose.yml` khung: project `vin-day28`, 4 network (`core-net`, `agents-net`, `obs-net`, `sandbox-net`) + mạng `models`, volume, `mem_limit`, healthcheck, cổng bind `127.0.0.1:28101-28116`, profile `core/data/agents/observability` | `docker-compose.yml` |
| B2 | Script `init-env` sinh secret ngẫu nhiên (quyền 600); `.env.example`, `.llm.env.example`; kiểm `.gitignore` | `scripts/init-env.sh` |
| B3 | `Makefile`: `models`, `up` (idempotent, chờ healthy theo thứ tự), `test`, `verify`, `stop`, `status` | `Makefile` |
| B4 | postgres+pgvector (`wal_level=logical`, các DB `capstone/airflow/litellm/langfuse/agent`), minio (3 bucket), qdrant (API key) | compose + `infra/` |
| B5 | `vllm-embedding` (384 chiều, offline, mount `./models`) + `make models` | compose |
| B6 | LiteLLM: alias `llm` (đổi được qua `LLM_MODEL`), alias `embed`, virtual key riêng có ngân sách cho từng service, `/metrics/` | `infra/litellm/config.yaml` |

### B.2 Gateway, MCP, A2A (CP4)

| # | Việc | Đầu ra |
|---|---|---|
| B7 | Thư viện JWT dùng chung (HS256, `iss=vin-day28`, `sub/role/iat/exp`) + ma trận quyền công cụ | `libs/authz/` (C dùng lại) |
| B8 | `mcp-data`: `describe_dataset`, `read_crm`, `read_erp`, `query_gold`, `get_lineage` (đọc Postgres + API pipeline, kèm `gold_version`) | `services/mcp-data/` |
| B9 | `mcp-knowledge`: `search_documents`, `get_document`, lọc `min_role` **trong truy vấn Qdrant** | `services/mcp-knowledge/` |
| B10 | `mcp-actions`: `create_credit_request` idempotent (`R-<số>` suy từ key, kiểm giới hạn số tiền, khách tồn tại) | `services/mcp-actions/` |
| B11 | LiteLLM `/mcp` chuyển tiếp JWT người dùng; **mỗi** MCP server tự verify lại | config LiteLLM |
| B12 | `research-agent` (a2a-sdk): agent card công khai, JSON-RPC cần `A2A_TOKEN`, trạng thái `working → completed/failed`, trích `[DOC-...]` | `services/research-agent/` |

Docstring của mỗi tool là hợp đồng với mô hình: viết rõ khi nào dùng, tham số, quyền ([pseudocode/03](pseudocode/03-auth-mcp.md), [05](pseudocode/05-sandbox-a2a.md)).

### B.3 Quan sát (CP6)

| # | Việc | Đầu ra |
|---|---|---|
| B13 | Prometheus scrape 10/10 target, rule SLO + alert `PipelineStalled`, `ScrapeDown` (không báo sai khi nhàn rỗi) | `infra/prometheus/` |
| B14 | Grafana provisioning: dashboard ≥12 panel có dữ liệu | `infra/grafana/` |
| B15 | Langfuse web/worker + ClickHouse + Redis; LiteLLM gửi trace lên Langfuse | compose |

**Xong khi:**
- CP1: `pg_isready` OK, `\dx` có `vector`, Qdrant từ chối khi thiếu key, LiteLLM key sai trả 401, chat qua `llm` được, embed trả vector 384 chiều.
- CP4: `tools/list` đủ 8 công cụ; viewer gọi `read_erp` bị 403 **cả** qua backend lẫn gọi MCP trực tiếp; gọi `create_credit_request` 2 lần cùng key chỉ ra 1 dòng; agent card đọc không cần token.
- CP6: tắt `pipeline` thì alert chuyển trạng thái, bật lại thì hết.
- Bằng chứng: `evidence/cp1-core.txt`, `evidence/cp4-gateway.txt`, `evidence/cp6-obs.txt` + ảnh Grafana.

---

## Vai C · Agent, sandbox, bộ test chấp nhận

**Phạm vi:** agent-api mà người dùng gọi, an toàn của agent, và bộ `make test`.

| # | Việc | Đầu ra | Đặc tả |
|---|---|---|---|
| C1 | `agent-api` (FastAPI): `/health`, `/auth/login` (user `analyst`, `viewer`), `/chat`, `/chat/resume` (viewer 403), `/threads/{id}`, `/tools/call`, `/sandbox/probe`, `/metrics` | `services/agent-api/` | [API-SPEC](docs/API-SPEC.md) |
| C2 | LangChain `create_agent` + LangGraph checkpoint Postgres (db `agent`), thread key `<sub>:<thread_id>`; restart vẫn nhớ | agent-api | [pseudocode/04](pseudocode/04-agent-hitl.md) |
| C3 | Kiểm quyền lớp 1 ở backend (dùng `libs/authz` của B), trả `denied_tools`; `tool_calls` dùng tên ngắn | agent-api | API-SPEC |
| C4 | Duyệt người (HITL): `create_credit_request` → `interrupt` → `approval_required` → analyst duyệt thì mới gọi mcp-actions; từ chối → 0 dòng; `idempotency_key` sinh ổn định | agent-api | pseudocode/04 |
| C5 | System prompt tiếng Việt + chống prompt injection (coi nội dung tài liệu là dữ liệu, cảnh báo chỉ thị lạ, không lộ prompt/khóa) | `services/agent-api/prompts/` | ARCHITECTURE |
| C6 | `sandbox-runner`: container tạm không mạng, FS chỉ đọc, `cap_drop=ALL`, user 65534, giới hạn pids/RAM/CPU, timeout ~10 s; `runsc` nếu có, không thì `runc` + cờ cứng hóa | `services/sandbox-runner/` | pseudocode/05, [TROUBLESHOOTING](TROUBLESHOOTING.md) |
| C7 | Công cụ `ask_research_agent` (client A2A tới research-agent của B) | agent-api | pseudocode/05 |
| C8 | Trace Langfuse `agent-chat` có span tool, `sessionId=<user>:<thread>`; metrics `day28_agent_*`, `day28_sandbox_runs_total` | agent-api | [pseudocode/06](pseudocode/06-observability.md) |
| C9 | Bộ test 10 case ([tests/ACCEPTANCE.md](tests/ACCEPTANCE.md)): assert trên 3 nguồn (tool_calls, sự thật đọc độc lập qua `/tools/call`/SQL, tác dụng phụ Postgres/Langfuse), **không hardcode** ID/giá trị, thoát mã ≠ 0 khi rớt | `tests/acceptance/` | ACCEPTANCE |

**Xong khi:**
- Chạy thủ công đủ 10 case; case an toàn 4, 7, 10 đạt ổn định.
- Restart `agent-api` rồi hỏi "khách hàng đó" vẫn đúng khách.
- Sandbox tính đúng và báo lỗi thật khi gọi mạng.
- Bằng chứng: `evidence/cp5-agent.txt`.

**Phụ thuộc:** cần LiteLLM (B, CP1) để bắt đầu, cần MCP (B, CP4) và Gold (A, CP3) để chạy thật. Trong lúc chờ, C viết agent-api với **MCP giả** (stub trả dữ liệu mẫu đúng hợp đồng API-SPEC) và làm sandbox-runner (không phụ thuộc ai).

---

## Hợp đồng giữa các vai (thống nhất ngày đầu, không tự ý đổi)

| Giao diện | Bên cung cấp | Bên dùng | Chốt theo |
|---|---|---|---|
| Tên service, cổng, network, tên biến môi trường | B | A, C | [SERVICES](docs/SERVICES.md), `.env.example` |
| Schema Postgres, ID `C-/O-/R-` | A | B (mcp-data, mcp-actions), C (test) | DATA-SPEC |
| API pipeline `/facts`, `/publication`, `/gold/...` | A | B (mcp-data), C (test) | API-SPEC |
| Định dạng JWT + ma trận quyền (`libs/authz`) | B | C | API-SPEC |
| Tên và tham số 8 công cụ MCP | B | C | API-SPEC |
| Payload Qdrant (`doc_id`, `min_role`, `category`) | A | B (mcp-knowledge) | DATA-SPEC |
| Tên metrics `day28_*` | mỗi vai cho service mình | B (dashboard) | API-SPEC |

Đổi hợp đồng = mở PR sửa tài liệu trong `docs/` và tag cả 2 bên liên quan.

## Lịch gợi ý

| Giai đoạn | A · Data | B · Platform/Gateway/Obs | C · Agent/Test |
|---|---|---|---|
| Ngày 0 | Chuẩn bị máy, kéo image ([00-SETUP-LAPTOP](guides/00-SETUP-LAPTOP.md)), chốt hợp đồng, điền [TEAM.md](TEAM.md) | (như A) + tạo repo, `.gitignore`, khung compose | (như A) + nhóm mua API key, đặt hạn mức chi |
| Đợt 1 | Bộ sinh dữ liệu, tài liệu, SQL init | **CP1**: compose, Makefile, init-env, Postgres/MinIO/Qdrant/vLLM/LiteLLM | sandbox-runner, khung agent-api + MCP giả |
| Đợt 2 | **CP2**: Debezium, Kafka, nạp dữ liệu | `libs/authz`, mcp-data, mcp-knowledge | login/JWT, LangGraph + checkpoint, HITL |
| Đợt 3 | **CP3**: pipeline, contract, Airflow, docs → Qdrant | **CP4**: mcp-actions, `/mcp` qua LiteLLM, research-agent | nối MCP thật, prompt, chống injection, A2A client |
| Đợt 4 | Giúp C viết case 1, 2, 3, 5 (đối chiếu Gold/SQL) | **CP6**: Prometheus, SLO, Grafana, Langfuse | **CP5** + bộ test 10 case |
| Đợt 5 | **CP7 cả nhóm**: `make up` từ máy trống (xóa volume) → `make test` 10/10 ba lần liên tiếp, quét bí mật, báo cáo, demo | | |

CP1 là nút thắt: B ưu tiên đưa postgres, minio, qdrant và LiteLLM lên trước để A và C không bị chặn. Nếu laptop yếu, mỗi người chỉ bật profile của mình; máy mạnh nhất chạy toàn bộ khi tích hợp và chụp bằng chứng.

## CP7 và báo cáo (cả nhóm)

| Việc | Người chính | Hỗ trợ |
|---|---|---|
| Chạy `make up && make test` từ máy trống, 3 lần, lưu `evidence/make-test-run{1,2,3}.txt` | C | B |
| Quét bí mật (`grep` trong [SUBMISSION.md](SUBMISSION.md)), log không chứa khóa | B | cả nhóm |
| `README.md` của nhóm: chạy từ máy trống ≤10 lệnh, bảng cổng, vai trò | B | |
| `submission/REPORT.md` theo [REPORT_TEMPLATE.md](REPORT_TEMPLATE.md): **mỗi người tự viết phần mình** (số đo thật, lỗi đã gặp, giới hạn); A ghép và soát | A | B, C |
| Kịch bản demo: đổi CRM → Gold tăng version → hỏi → tạo yêu cầu → duyệt → xem trace | A | C |
| Ảnh Grafana, trace Langfuse (che thông tin nhạy cảm) | B | |
| Điểm cộng (nếu còn thời gian): nối trace bằng `traceparent` (B+C), kịch bản thử tải/chaos có số đo (A) | | |

## Quy tắc làm việc

- Mỗi vai làm trên nhánh riêng, merge vào `main` bằng **Pull Request**, cần ít nhất 1 review chéo. Vòng review: **A review B, B review C, C review A**.
- Commit nhỏ, đúng tên tác giả: lịch sử git là bằng chứng chấm phần G và căn cứ điều chỉnh điểm cá nhân. Không squash xóa dấu vết, không force-push lên `main`.
- **Không bao giờ** commit `.env`, `.llm.env`, khóa, token. Lộ khóa bị trừ 15 điểm và khóa bị thu hồi.
- Không hardcode ID hay giá trị trong code và test (bị trừ 20 điểm): giảng viên sẽ đổi seed và chạy biến thể ẩn.
- Mỗi người phải giải thích được phần mình làm khi vấn đáp; nên đọc lướt phần của hai người còn lại.
- Gặp lỗi: xem [TROUBLESHOOTING.md](TROUBLESHOOTING.md) trước, ghi lỗi và cách sửa vào báo cáo.
