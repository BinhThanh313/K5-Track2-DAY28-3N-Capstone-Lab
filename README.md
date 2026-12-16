# Capstone Day 28 · Trợ lý dữ liệu nội bộ (nhóm vin-day28)

Nền tảng "trợ lý dữ liệu nội bộ" chạy bằng Docker Compose trên laptop: CDC -> lakehouse -> Gold, tài liệu -> Qdrant, agent có duyệt người, gateway LiteLLM + 3 MCP server, quan sát bằng Prometheus/Grafana/Langfuse. Thành viên và vai: [TEAM.md](TEAM.md), chia việc: [PHAN-CONG.md](PHAN-CONG.md).

## Chạy từ máy trống

Cần: Docker Desktop (cấp >= 12 GiB RAM, 6 CPU; xem [guides/00-SETUP-LAPTOP.md](guides/00-SETUP-LAPTOP.md)), GNU make, bash (Windows: Git Bash + `winget install ezwinports.make`), khóa API của một nhà cung cấp mô hình mà LiteLLM hỗ trợ.

```bash
git clone <link-repo> vin-day28 && cd vin-day28
make init-env                       # sinh .env (bí mật ngẫu nhiên) và .llm.env từ mẫu
# điền LLM_API_KEY vào .llm.env; đổi mô hình bằng LLM_MODEL trong .env (mặc định openrouter/anthropic/claude-haiku-4.5)
make up                             # tải mô hình embedding lần đầu (make models), dựng toàn hệ, chờ healthy; gọi lại an toàn
make verify                         # tự kiểm từng chặng, ghi evidence/
make test                           # bộ chấp nhận 10 case
```

`make status` xem trạng thái, `make stop` dừng (giữ dữ liệu), `make reset` xóa sạch container + volume (hỏi lại trước khi xóa).
Không bao giờ commit `.env`, `.llm.env` (đã gitignore).

## Cổng (tất cả bind 127.0.0.1)

| Cổng | Service | Ghi chú |
|---|---|---|
| 28101 | agent-api | `/chat`, `/auth/login`, `/tools/call` ([API-SPEC](docs/API-SPEC.md)) |
| 28102 | airflow | UI, user `admin` / `AIRFLOW_ADMIN_PASSWORD` |
| 28103 / 28104 | minio | S3 API / console, `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` |
| 28105 | grafana | `admin` / `GRAFANA_ADMIN_PASSWORD` |
| 28106 | prometheus | |
| 28107 | qdrant | cần header `api-key` |
| 28108 | litellm | alias `llm`, `embed`; `/mcp`; `/metrics/` |
| 28109 | langfuse | `LANGFUSE_INIT_USER_EMAIL` / `LANGFUSE_INIT_USER_PASSWORD`, project `capstone-day28` |
| 28111 | research-agent | A2A, `/.well-known/agent-card.json` công khai |
| 28112 / 28113 / 28114 | mcp-data / mcp-knowledge / mcp-actions | MCP streamable HTTP `/mcp`, cần JWT |
| 28115 | connect (Debezium) | |
| 28116 | pipeline | cần `PIPELINE_TOKEN` |

Không publish: postgres, kafka, vllm-embedding (mạng nội bộ `models`), clickhouse, redis, sandbox-runner.

## Phát triển từng phần (không cần các vai khác)

| Vai | Lệnh | Ghi chú |
|---|---|---|
| B · Platform | `make mock-up` | thêm `pipeline-stub` (thay API pipeline), nạp `contracts/fixtures/` vào Postgres và Qdrant |
| | `make token ROLE=viewer` | in một JWT thử (1 giờ) |
| | `make verify` | CP1 + CP4 + Langfuse -> `evidence/cp1-core.txt`, `cp4-gateway.txt`, `b5-langfuse.txt` |

Hợp đồng giữa các phần nằm trong [contracts/](contracts/): schema, API pipeline, Qdrant, công cụ MCP ([mcp-tools.md](contracts/mcp-tools.md)), metrics, ngân sách RAM.

---

## Đề bài (repo học viên gốc)

Nhóm 3–6 người dựng lại **toàn bộ** một nền tảng "trợ lý dữ liệu nội bộ" chạy bằng Docker Compose trên laptop, rồi nộp **link repo công khai** lên LMS.

> Repo này **không chứa code chạy được**. Chỉ có đặc tả, pseudo code, hướng dẫn, bộ test chấp nhận (mô tả) và rubric. Compose, Dockerfile, SQL, Python, YAML cấu hình: nhóm tự viết.

## Bài toán

Một nhà phân phối thiết bị văn phòng cần trợ lý trả lời bằng tiếng Việt về khách hàng, đơn hàng, hạn mức tín dụng và chính sách nội bộ; được phép đề xuất **nâng hạn mức** nhưng chỉ ghi vào ERP sau khi người có quyền duyệt. Mọi câu trả lời phải đi qua dữ liệu thật của hệ thống (CRM/ERP -> CDC -> lakehouse Gold), có phân quyền, có vết (trace) và đo được (metrics).

## Hệ thống cần dựng (22 container, ~9 GiB RAM đo thực tế)

```
Postgres(CRM,ERP) --Debezium--> Kafka --> Bronze -> Silver -> [contract] -> Gold -> publish   (Delta trên MinIO, Airflow điều phối)
Tài liệu chính sách --> embed (LiteLLM -> vLLM embedding) --> Qdrant (lọc theo vai trò)
Agent API (FastAPI + LangChain/LangGraph, nhớ hội thoại trong Postgres, duyệt người trước khi ghi)
   -> LiteLLM gateway (alias `llm` -> nhà cung cấp mô hình của nhóm: OpenRouter, OpenAI, Anthropic...) -> 3 MCP server (data / knowledge / actions) -> Postgres, Gold, Qdrant
   -> sandbox-runner (chạy Python lạ, không mạng) ; research-agent (A2A)
Prometheus + Grafana (SLO) ; Langfuse (+ClickHouse, Redis) trace
```

![Tổng quan kiến trúc](assets/diagrams/overview.png)

## Đọc theo thứ tự

1. [guides/00-SETUP-LAPTOP.md](guides/00-SETUP-LAPTOP.md) : máy, Docker, API key mô hình của nhóm, chia vai
2. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/SERVICES.md](docs/SERVICES.md) : kiến trúc, danh sách service, cổng, phiên bản
3. [docs/DATA-SPEC.md](docs/DATA-SPEC.md), [docs/API-SPEC.md](docs/API-SPEC.md) : dữ liệu và hợp đồng API
4. [guides/PHASES.md](guides/PHASES.md) : 7 chặng với checkpoint tự kiểm
5. [pseudocode/](pseudocode/) : thuật toán từng thành phần (không phải code để chép)
6. [tests/ACCEPTANCE.md](tests/ACCEPTANCE.md) : 10 case chấp nhận + cách giảng viên chấm
7. [RUBRIC.md](RUBRIC.md), [SUBMISSION.md](SUBMISSION.md), [TROUBLESHOOTING.md](TROUBLESHOOTING.md)

## Quy trình làm việc

Một người tạo repo công khai của nhóm từ repo này (Use this template / fork), mời các bạn còn lại. Mỗi vai một nhánh, hợp nhất bằng Pull Request có review chéo (lịch sử commit là bằng chứng đóng góp). Điền [TEAM.md](TEAM.md). Không commit bí mật (`.env`, khóa mô hình): repo công khai, lộ khóa là bị trừ điểm nặng và khóa bị thu hồi.
