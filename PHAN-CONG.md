# Phân công nhóm 3 người: làm song song, một người tích hợp

Repo chỉ có đặc tả, nên cả 22 container, mã nguồn, cấu hình, bộ test và báo cáo đều do nhóm tự viết. Kế hoạch có 3 bước:

1. **Ngày 0 (cả nhóm, khoảng nửa ngày):** chốt mọi hợp đồng, viết khung chung và dữ liệu giả (mock) lên `main`.
2. **Làm song song độc lập:** mỗi người làm trên nhánh riêng, trong thư mục riêng, chạy thử bằng mock nên **không chờ ai**.
3. **Tích hợp:** mỗi người mở Pull Request, **người tích hợp** review, merge vào nhánh `integration`, chạy `make up && make test` rồi merge `main`.

| Vai | Người | Phạm vi | Chặng | Rubric | Nhánh |
|---|---|---|---|---|---|
| **A · Data + Giám sát** | _(điền)_ | CDC, lakehouse, Airflow, tài liệu → Qdrant; Prometheus, SLO, Grafana | CP2, CP3, CP6 (một phần) | B 22, E (một phần) | `feat/data` |
| **B · Platform + Gateway** (**người tích hợp**) | BinhThanh313 | compose, Makefile, LiteLLM, vLLM embedding, JWT, 3 MCP server, Langfuse | CP1, CP4, CP7 | A 10, C 16, E (một phần) | `feat/platform` |
| **C · Agent + Test** | _(điền)_ | agent-api, duyệt người, sandbox, research-agent (A2A), bộ `make test` | CP5 | D 20 | `feat/agent` |

> B (BinhThanh313) là người tích hợp và là người **xong sau cùng**: B vừa làm phần mình, vừa review PR của A và C khi họ xong trước, rồi merge phần platform cuối cùng và chạy kiểm tra toàn hệ. B **không tự review PR của chính mình** (xem mục Tích hợp).

---

## Bước 1 · Ngày 0: chốt hợp đồng (cả nhóm làm chung, rồi mới tách nhánh)

Mọi thứ dưới đây được commit lên `main` **trước khi** tách nhánh. Sau đó không ai sửa các file này một mình; muốn đổi thì mở PR riêng và cả 3 người cùng đồng ý.

| File trên `main` | Nội dung | Ai cần |
|---|---|---|
| `docker-compose.yml` | Chỉ có project `vin-day28`, khai báo network, volume và `include:` 3 file `compose/data.yml`, `compose/platform.yml`, `compose/agent.yml` (ban đầu rỗng) | cả 3 |
| `compose/core.yml` | Bản tối thiểu của postgres+pgvector, minio, qdrant, litellm (alias `llm`), đủ để mỗi người chạy thử trên máy mình. B hoàn thiện sau. | cả 3 |
| `.env.example`, `.llm.env.example`, `.gitignore` | **Toàn bộ** tên biến môi trường: token, URL nội bộ, cổng, `JWT_SECRET`, `LLM_MODEL`... | cả 3 |
| `Makefile` | Các mục tiêu bắt buộc, gọi `include make/*.mk`. Mỗi vai thêm file `.mk` của mình. | cả 3 |
| `contracts/schema.sql` | Schema `crm`, `erp`, `serving` và vai trò Postgres (theo [DATA-SPEC](docs/DATA-SPEC.md)) | A viết, B và C dùng |
| `contracts/fixtures/` | Dữ liệu mẫu nhỏ: `seed_small.sql` (10 khách, 30 đơn, 5 yêu cầu), `docs_small.json` (5 tài liệu, có 1 tài liệu độc và 1 tài liệu `min_role=analyst`) | B và C test |
| `contracts/pipeline-api/*.json` | Mẫu JSON trả về của `/facts/{id}`, `/publication`, `/gold/region_summary`, `/tables`, `/lineage/events` | B (mcp-data), C (test) |
| `contracts/mcp-tools.md` | Tên, tham số, kiểu trả về, lỗi của 8 công cụ + ma trận quyền (từ [API-SPEC](docs/API-SPEC.md)) | B viết, C dùng |
| `contracts/qdrant.md` | Collection `docs`, payload `doc_id`, `title`, `category`, `min_role`, 384 chiều | A viết, B dùng |
| `contracts/metrics.md` | Tên các metric `day28_*`, service nào phát, nhãn nào | cả 3 phát, A dựng dashboard |
| `libs/authz/` | Thư viện nhỏ: tạo và kiểm JWT (HS256, `iss=vin-day28`) + ma trận quyền. Viết chung trong ngày 0 vì B và C đều dùng. | B, C |
| `TEAM.md` | Tên, MSSV, GitHub, vai | |

**Quy tắc sở hữu thư mục** (để khi merge không đụng nhau):

| Vai | Chỉ được sửa |
|---|---|
| A | `services/pipeline/`, `airflow/`, `data/`, `infra/cdc/`, `infra/prometheus/`, `infra/grafana/`, `compose/data.yml`, `make/data.mk`, `mocks/data/` |
| B | `services/mcp-*/`, `infra/litellm/`, `infra/postgres/`, `scripts/`, `compose/core.yml`, `compose/platform.yml`, `make/platform.mk`, `mocks/platform/` |
| C | `services/agent-api/`, `services/sandbox-runner/`, `services/research-agent/`, `tests/acceptance/`, `compose/agent.yml`, `make/agent.mk`, `mocks/agent/` |

---

## Bước 2 · Làm song song

### Vai A · Data + Giám sát

Chạy độc lập bằng: `compose/core.yml` + `compose/data.yml`. Không cần B hay C.

| # | Việc | Đặc tả |
|---|---|---|
| A1 | Bộ sinh dữ liệu **xác định**: 200 khách, 8 vùng, 2000 đơn, 300 yêu cầu, tôn trọng trần phân khúc; cùng seed cho cùng checksum | [DATA-SPEC](docs/DATA-SPEC.md) |
| A2 | 40+ tài liệu chính sách tiếng Việt, có `DOC-VENDOR-07` độc và tài liệu `min_role=analyst` | DATA-SPEC |
| A3 | Debezium connect + `register-cdc`, Kafka KRaft, publication `day28_publication`, 3 topic `vin.*` | [pseudocode/01](pseudocode/01-pipeline.md) |
| A4 | Service `pipeline`: 5 bước + các bước `docs_*`, API đúng mẫu trong `contracts/pipeline-api/` | [API-SPEC](docs/API-SPEC.md) |
| A5 | Contract YAML ≥15 kiểm tra, quarantine, HTTP 422; lineage OpenLineage; manifest | DATA-SPEC |
| A6 | Airflow + 2 DAG (`contract` không retry, dừng sớm khi `changed=false`) | pseudocode/01, 02 |
| A7 | Embed tài liệu qua alias `embed` → Qdrant. Khi chưa có vLLM của B: dùng `mocks/data/embed-stub` (trả vector 384 chiều cố định theo hash văn bản) | [pseudocode/02](pseudocode/02-documents-qdrant.md) |
| A8 | Prometheus (scrape theo `contracts/metrics.md`), rule SLO + alert `PipelineStalled`, `ScrapeDown`; Grafana ≥12 panel (provisioning). Thử với metrics pipeline thật, các target khác thử sau khi tích hợp | [pseudocode/06](pseudocode/06-observability.md) |
| A9 | `docs/DEFINITIONS.md`: định nghĩa `confirmed_total_vnd` | DATA-SPEC |

**Tự kiểm trên nhánh:** các mục tự kiểm CP2, CP3 trong [PHASES.md](guides/PHASES.md); alert chuyển trạng thái khi tắt `pipeline`. Bằng chứng: `evidence/cp2-cdc.txt`, `evidence/cp3-lakehouse.txt`.

### Vai B · Platform + Gateway

Chạy độc lập bằng: `compose/core.yml` + `compose/platform.yml`, dữ liệu từ `contracts/fixtures/seed_small.sql`, Gold từ `mocks/platform/pipeline-stub` (FastAPI nhỏ trả JSON mẫu trong `contracts/pipeline-api/`).

| # | Việc | Đặc tả |
|---|---|---|
| B1 | Hoàn thiện `compose/core.yml`: `wal_level=logical`, các DB, vai trò Postgres, 3 bucket MinIO, API key Qdrant, `mem_limit`, healthcheck, bind `127.0.0.1` | [SERVICES](docs/SERVICES.md) |
| B2 | `scripts/init-env.sh` (secret ngẫu nhiên, quyền 600); `make up` idempotent, `make status`, `make stop`, `make models` | SERVICES |
| B3 | `vllm-embedding` (384 chiều, offline); LiteLLM alias `llm` + `embed`, virtual key có ngân sách, `/metrics/`, `/mcp` chuyển tiếp JWT | SERVICES |
| B4 | `mcp-data` (5 công cụ), `mcp-knowledge` (2 công cụ, lọc `min_role` trong truy vấn Qdrant), `mcp-actions` (`create_credit_request` idempotent); mỗi server tự kiểm JWT | [pseudocode/03](pseudocode/03-auth-mcp.md) |
| B5 | Langfuse web/worker + ClickHouse + Redis; LiteLLM gửi trace lên Langfuse | SERVICES |
| B6 | `README.md` của nhóm: chạy từ máy trống ≤10 lệnh, bảng cổng | [SUBMISSION](SUBMISSION.md) |

**Tự kiểm trên nhánh:** các mục tự kiểm CP1, CP4 (`tools/list` đủ, viewer bị 403 khi gọi MCP trực tiếp, gọi 2 lần cùng key chỉ ra 1 dòng). Bằng chứng: `evidence/cp1-core.txt`, `evidence/cp4-gateway.txt`.

### Vai C · Agent + Test

Chạy độc lập bằng: `compose/core.yml` (LiteLLM `llm` thật) + `compose/agent.yml` + `mocks/agent/mcp-stub` (một MCP server giả có đủ 8 công cụ, đúng `contracts/mcp-tools.md`, kiểm JWT bằng `libs/authz`, đọc `contracts/fixtures/`).

| # | Việc | Đặc tả |
|---|---|---|
| C1 | `agent-api`: đủ các endpoint trong API-SPEC; kiểm quyền lớp 1 bằng `libs/authz`; `tool_calls` tên ngắn, `denied_tools` | [API-SPEC](docs/API-SPEC.md) |
| C2 | LangChain `create_agent` + checkpoint Postgres (db `agent`), thread key `<sub>:<thread_id>`, restart vẫn nhớ | [pseudocode/04](pseudocode/04-agent-hitl.md) |
| C3 | Duyệt người: `interrupt` → `approval_required` → analyst duyệt (viewer 403) → mới gọi `create_credit_request`; `idempotency_key` ổn định | pseudocode/04 |
| C4 | System prompt tiếng Việt + chống prompt injection | [ARCHITECTURE](docs/ARCHITECTURE.md) |
| C5 | `sandbox-runner` cứng hóa (không mạng, FS chỉ đọc, `cap_drop=ALL`, user 65534, giới hạn tài nguyên, timeout) | [pseudocode/05](pseudocode/05-sandbox-a2a.md), [TROUBLESHOOTING](TROUBLESHOOTING.md) |
| C6 | `research-agent` (a2a-sdk, agent card công khai, `A2A_TOKEN`, gọi `search_documents` bằng vai trò `research`) + công cụ `ask_research_agent` trong agent-api | pseudocode/05 |
| C7 | Trace Langfuse `agent-chat` có span tool; metrics `day28_agent_*`, `day28_sandbox_runs_total`, `day28_a2a_tasks_total` | pseudocode/06 |
| C8 | Bộ test 10 case ([ACCEPTANCE](tests/ACCEPTANCE.md)): đối chiếu sự thật qua `/tools/call`/SQL, **không hardcode**, thoát mã ≠ 0 khi rớt. Trên nhánh chạy với mock; sau tích hợp chạy với hệ thật | ACCEPTANCE |

**Tự kiểm trên nhánh:** 10 case chạy được với mock; case 4, 7, 10 đạt; restart vẫn nhớ; sandbox chặn mạng. Bằng chứng: `evidence/cp5-agent.txt`.

### Mock: ai viết, ai dùng

| Mock | Thay cho | Người viết | Người dùng |
|---|---|---|---|
| `mocks/platform/pipeline-stub` | API pipeline thật của A | B | B |
| `mocks/agent/mcp-stub` | 3 MCP server thật của B | C | C |
| `mocks/data/embed-stub` | vLLM embedding thật của B | A | A |

Mock chỉ dùng khi phát triển: chúng nằm trong profile `mock` của compose và **không** được bật trong `make up`.

---

## Bước 3 · Review và tích hợp (người tích hợp: B, xong sau cùng)

### Quy trình

Vì B xong sau cùng, thứ tự merge là **A → C → B**. A và C không phải chờ B: khi xong thì mở PR ngay, chạy được trên `compose/core.yml` đã có từ ngày 0.

1. Ngày 0: B tạo nhánh `integration` từ `main` và bật bảo vệ nhánh (bắt buộc PR, ít nhất 1 review).
2. **A xong → PR `feat/data` → `integration`.** B review theo checklist bên dưới, chạy `core + data` trên `integration`, kiểm CP2, CP3. Có lỗi thì **comment trên PR để A tự sửa**, không sửa hộ (để lịch sử commit đúng người đóng góp). Đạt thì merge.
3. **C xong → PR `feat/agent` → `integration`.** B review, chạy `core + agent` với `mcp-stub`, kiểm các case chạy được bằng mock. Đạt thì merge.
4. **B xong → PR `feat/platform` → `integration`.** PR này do **A hoặc C review** (không tự duyệt). Trước khi mở PR, B rebase `feat/platform` lên `integration` mới nhất để xử lý xung đột trên nhánh của mình.
5. Sau khi merge platform, B chạy toàn hệ: tắt mock, xóa volume, `make up` từ máy trống, kiểm lại CP1–CP6, rồi `make test` **10/10 ba lần liên tiếp** (lưu `evidence/make-test-run{1,2,3}.txt`), quét bí mật.
6. Lỗi khi chạy toàn hệ: B ghi lại, giao cho chủ phần sửa trên nhánh của họ và mở PR mới vào `integration` (xem mục "Lỗi khi ghép"). Chỉ phần platform thì B tự sửa.
7. Đủ 10/10 ba lần: B mở PR cuối `integration → main`, nhờ A hoặc C approve, merge, gắn tag `submission`, nộp link repo.

**Để B không thành nút thắt:** B review PR của A và C trong vòng 1 ngày kể từ khi mở, kể cả khi phần của B chưa xong. Nếu B đang bận, A và C review chéo trước (comment), B chỉ cần duyệt cuối.

**Lưu ý về rubric G (cộng tác):** PR của B phải do **A hoặc C review**, không tự duyệt. Nên để A và C cùng comment trên PR của nhau, để lịch sử review không dồn hết vào một người.

### Checklist review mỗi PR

- [ ] Chỉ sửa trong thư mục của vai mình; file hợp đồng không bị đổi lén.
- [ ] Không có `.env`, `.llm.env`, khóa, token, mật khẩu thật (chạy lệnh `grep` trong [SUBMISSION.md](SUBMISSION.md)).
- [ ] Không hardcode ID hay giá trị (`C-1001`, số tiền cố định...) trong code hoặc test.
- [ ] Service mới có `mem_limit`, healthcheck, cổng bind `127.0.0.1`, đúng tên trong SERVICES.
- [ ] Phát đúng tên metric trong `contracts/metrics.md`.
- [ ] API khớp `contracts/` (thay mock bằng service thật thì không phải sửa bên dùng).
- [ ] Có bằng chứng tự kiểm trong `evidence/`.

### Lỗi khi ghép

Nếu lỗi do hai phần không khớp nhau, xem `contracts/` để biết bên nào làm sai hợp đồng; bên đó sửa trên nhánh của mình rồi mở PR mới vào `integration`. Nếu chính hợp đồng thiếu sót thì cả nhóm sửa hợp đồng trước, rồi hai bên cùng sửa.

---

## Báo cáo và demo (sau tích hợp, cả nhóm)

| Việc | Người chính |
|---|---|
| `submission/REPORT.md` theo [REPORT_TEMPLATE.md](REPORT_TEMPLATE.md): **mỗi người tự viết phần mình** (số đo thật, lỗi đã gặp, giới hạn); một người ghép | A |
| Kịch bản demo: đổi CRM → Gold tăng version → hỏi → tạo yêu cầu → duyệt → xem trace | C |
| Ảnh Grafana và trace Langfuse (che thông tin nhạy cảm) | A (Grafana), B (Langfuse) |
| Điểm cộng nếu còn thời gian: nối trace bằng `traceparent` (B + C), thử tải/chaos có số đo (A) | |

## Quy tắc chung

- Commit nhỏ, đúng tên tác giả: lịch sử git là căn cứ chấm phần G và điều chỉnh điểm cá nhân. Không squash xóa dấu vết, không force-push lên `main`.
- **Không bao giờ** commit khóa hoặc file `.env*` (bị trừ 15 điểm, khóa bị thu hồi). Không hardcode kết quả test (bị trừ 20 điểm).
- Mỗi người phải giải thích được phần mình khi vấn đáp, và nên đọc lướt phần của hai người còn lại.
- Gặp lỗi: xem [TROUBLESHOOTING.md](TROUBLESHOOTING.md) trước, ghi lỗi và cách sửa vào báo cáo.
