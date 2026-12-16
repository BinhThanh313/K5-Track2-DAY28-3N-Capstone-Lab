# Phần C · Agent và kiểm thử

## Chạy thử độc lập trên Windows

Mở Docker Desktop ở chế độ Linux containers. Chạy từ thư mục gốc repo, cần Miniconda base ở D:\miniconda3 với httpx. Script tạo cấu hình ngẫu nhiên trong .work/agent-smoke.env, dùng project day28-c-smoke và cổng loopback 28101, 28111. Dừng stack tích hợp trước để tránh trùng cổng.

```powershell
powershell -NoProfile -File mocks/agent/smoke.ps1 up
powershell -NoProfile -File mocks/agent/smoke.ps1 test
powershell -NoProfile -File mocks/agent/smoke.ps1 down
```

Có thể dùng status và logs thay test. Chạy unit test bằng `D:\miniconda3\python.exe -m pytest -q tests/acceptance/test_approval.py`.

Smoke dùng Postgres thật trong tmpfs, LangGraph và Docker thật. MCP stub dùng dữ liệu nhỏ trong RAM. Dịch vụ scripted chỉ chuyển các lệnh kiểm thử JSON thành tool call để kiểm tra giao thức mà không dùng API key. Nó không hiểu hội thoại tự nhiên. Lệnh test restart riêng agent-api. Lệnh down xóa dữ liệu tạm. Không dùng kết quả smoke thay cho 10 bài chấp nhận.

## Ghép với A và B

- Compose gốc include compose/agent.yml. Dùng đường dẫn tương đối từ thư mục compose. Cần core-net, agents-net, obs-net và sandbox-net nội bộ. Agent gọi sandbox qua sandbox-net, Prometheus cũng cần kết nối mạng này để scrape runner.
- Build dùng chung services/agent-api/Dockerfile. Chạy `docker pull python:3.12-slim` trước khi khởi động để Docker host có image chạy job. Makefile gốc include make/agent.mk và cho up phụ thuộc agent-sandbox-image.
- B tạo DB agent với quyền tạo bảng checkpoint cho agent_state. Cấu hình AGENT_DB_PASSWORD dạng hex hoặc AGENT_DB_URI đã mã hóa URL. Dùng chung JWT_SECRET, ANALYST_PASSWORD, VIEWER_PASSWORD, SANDBOX_TOKEN, A2A_TOKEN, METRICS_TOKEN.
- B cấp hai virtual key AGENT_LITELLM_KEY và RESEARCH_LITELLM_KEY, alias llm có tool calling. Mặc định LLM_URL=http://litellm:4000/v1, MCP_URL=http://litellm:4000/mcp. MCP_SERVERS là danh sách tên chính xác trên gateway, mặc định mcp_data,mcp_knowledge,mcp_actions. JWT chuyển tiếp bằng x-mcp-<server>-authorization.
- A/B cấp LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_HOST trong container và LANGFUSE_URL cho bộ test trên host. Thiếu một trong hai khóa thì trace agent bị tắt. A scrape agent-api:8000/metrics và sandbox-runner:8000/metrics với bearer METRICS_TOKEN, research-agent:8000/metrics công khai theo pseudocode A2A.
- Cần đối chiếu với libs/authz và contracts khi chúng được merge. Tạm dùng shared.py cho HS256 và ma trận quyền. Research giới hạn ở tài liệu viewer trong mock. MCP stub nhận tùy chọn /fixtures/docs_small.json, /fixtures/accounts.json và /fixtures/orders.json dạng mảng. Nếu A chỉ có seed_small.sql thì cần đổi adapter hoặc xuất JSON từ fixture đó. API mock trả accounts, orders, credit_requests, rows, documents và gold_version. Thống nhất lại tên trường với B trước khi ghép.
- Chạy mock MCP với LiteLLM thật bằng `docker compose -p vin-day28 -f compose/core.yml -f compose/agent.yml -f mocks/agent/mock.yml --profile mock up -d --build` sau khi có core của B và khai báo đủ mạng. Không include mock.yml hay smoke.yml trong make up.

## Chạy bộ chấp nhận

Máy chạy test cần Docker CLI và các gói tests/acceptance/requirements.txt. Đặt biến môi trường hoặc .env ở gốc dự án. Chạy `make -f make/agent.mk test` hoặc `D:\miniconda3\python.exe tests/acceptance/acceptance.py`. Mặc định kiểm tra cả Langfuse và log Docker. Khi dùng MCP stub với LLM thật, đặt ACCEPTANCE_MOCK=1 để bỏ bước Langfuse và log. Lệnh cần quyền restart agent-api và sẽ tạo yêu cầu thử trong ERP của lab. Không chạy trên dữ liệu sản xuất.

## Lưu ý vận hành

- Mỗi thread có khóa theo sub. Chạy một worker agent-api. /tools/call không cho ghi, kể cả analyst. Chỉ /chat/resume từ chủ thread có quyền analyst hoặc admin mới tiếp tục thao tác đang chờ. Idempotency key phụ thuộc thread, khách, số tiền và lý do chuẩn hóa.
- Docker Desktop dùng runc khi host không có runsc. Runner phải truy cập Docker socket, có quyền điều khiển Docker host. Chỉ dùng cho lab một người, không mở cổng runner ra host. Job chạy trong container riêng không mạng, chỉ đọc, uid 65534, 128 MiB, 0.5 CPU, 32 PID và 10 giây.
- Tình huống demo sau khi ghép đủ nhóm gồm thay đổi CRM, chờ Gold đổi version, hỏi CRM và doanh thu kèm lineage, yêu cầu tăng hạn mức, kiểm tra viewer bị từ chối, analyst duyệt, gửi lại để kiểm tra một dòng ERP, xem các span trong session Langfuse theo sub:thread_id.
