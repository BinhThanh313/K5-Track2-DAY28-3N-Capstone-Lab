# Hợp đồng công cụ MCP · 3 server của B

Người viết: vai B (cài đặt trong `services/mcp-*`). Người dùng: C (agent-api, `mocks/agent/mcp-stub`, test).
Nguồn: [docs/API-SPEC.md](../docs/API-SPEC.md), [pseudocode/03](../pseudocode/03-auth-mcp.md). Ma trận quyền ở dạng code: [libs/authz/authz/roles.py](../libs/authz/authz/roles.py) (**nguồn sự thật**; bảng dưới phải khớp).
Hình dạng dữ liệu Gold lấy nguyên từ [pipeline-api](pipeline-api/README.md); tài liệu theo [qdrant.md](qdrant.md); bảng nguồn theo [schema.sql](schema.sql).

## Kết nối và xác thực

| Server | URL nội bộ | Cổng host | Công cụ |
|---|---|---|---|
| mcp-data | `http://mcp-data:8000/mcp` | 28112 | `describe_dataset`, `read_crm`, `read_erp`, `query_gold`, `get_lineage` |
| mcp-knowledge | `http://mcp-knowledge:8000/mcp` | 28113 | `search_documents`, `get_document` |
| mcp-actions | `http://mcp-actions:8000/mcp` | 28114 | `create_credit_request` |

- MCP streamable HTTP tại `/mcp` (stateless, trả JSON). `GET /health` -> `{"status":"ok"}` và `GET /metrics` không cần token.
- **Gọi trực tiếp:** header `Authorization: Bearer <JWT người dùng>`. Thiếu/sai/hết hạn -> **HTTP 401** trước khi vào MCP.
- **Qua LiteLLM** (cách agent-api dùng): `POST http://litellm:4000/mcp` với
  - `Authorization: Bearer <virtual key của service>` (vd. `AGENT_LITELLM_KEY`)
  - `x-mcp-mcp_data-authorization`, `x-mcp-mcp_knowledge-authorization`, `x-mcp-mcp_actions-authorization`: `Bearer <JWT người dùng>`
  - LiteLLM chuyển tiếp JWT tới từng server; tên công cụ có tiền tố server: `mcp_data-read_crm`, `mcp_actions-create_credit_request`... (agent-api rút gọn thành tên ngắn).
- Mỗi server **tự verify JWT** bằng `libs/authz` (HS256, `iss=vin-day28`, bắt buộc `exp/sub/role`, không nhận `alg=none`) và lấy vai trò **từ token**, không từ tham số.

## Kết quả và lỗi

Thành công: `isError: false`, `structuredContent` = object JSON mô tả bên dưới (cùng JSON đó dạng text trong `content[0].text`).
Lỗi: `isError: true`, `content[0].text` là JSON:

```json
{"error": {"code": "forbidden", "message": "vai trò 'viewer' không được dùng 'read_erp'"}}
```

| `code` | Khi nào | Gợi ý agent-api `/tools/call` | nhãn metric `outcome` |
|---|---|---|---|
| `forbidden` | vai trò không có quyền (ma trận dưới) | **403** | `denied` |
| `unauthorized` | token sai (hiếm: thường bị chặn 401 ở tầng HTTP) | 401 | `denied` |
| `invalid_argument` | sai kiểu, ngoài khoảng, sai độ dài | 400 | `invalid` |
| `not_found` | không có bản ghi; tài liệu vượt `min_role` cũng trả mã này (không lộ sự tồn tại) | 404 | `invalid` |
| `conflict` | cùng `idempotency_key` nhưng khác khách/số tiền | 409 | `invalid` |
| `upstream_error` | pipeline/Qdrant/Postgres/LiteLLM lỗi | 502 | `error` |

Tham số sai kiểu cơ bản (vd. chuỗi cho `limit`) bị SDK MCP từ chối trước khi vào tool: `isError: true`, text không phải JSON.

## Ma trận quyền

| Công cụ | viewer | analyst | admin | research | Nơi chạy |
|---|---|---|---|---|---|
| describe_dataset | ✓ | ✓ | ✓ | ✓ | mcp-data |
| read_crm | ✓ | ✓ | ✓ | | mcp-data |
| read_erp | | ✓ | ✓ | | mcp-data |
| query_gold | ✓ | ✓ | ✓ | | mcp-data |
| get_lineage | ✓ | ✓ | ✓ | | mcp-data |
| search_documents | ✓ | ✓ | ✓ | ✓ | mcp-knowledge |
| get_document | ✓ | ✓ | ✓ | ✓ | mcp-knowledge |
| create_credit_request | | ✓ | ✓ | | mcp-actions |
| run_python | ✓ | ✓ | ✓ | | agent-api -> sandbox-runner (C) |
| ask_research_agent | | ✓ | ✓ | | agent-api -> research-agent (C) |

Tài liệu nhìn thấy theo [qdrant.md](qdrant.md): viewer -> `viewer`; analyst -> `viewer, analyst`; admin -> cả ba; research -> `viewer, analyst`. Lọc **trong truy vấn Qdrant** (`authz.visible_min_roles(role)`).

## Công cụ

Tiền là `int` VND. Thời điểm là chuỗi ISO 8601 UTC (`...Z`). Không có dòng nào khớp -> `count: 0, rows: []` (không phải lỗi).

### describe_dataset(name?: str)
`name` ∈ `crm.accounts | erp.orders | erp.credit_requests | gold.account_facts | gold.region_summary`; bỏ trống = tất cả; tên lạ -> `not_found`.
```json
{"datasets": [{"name": "crm.accounts", "description": "...", "source": "postgres|gold",
               "columns": [{"name": "credit_vnd", "type": "bigint", "description": "..."}]}]}
```

### read_crm(account_id?, region?, segment?, limit? = 20)
Postgres `crm.accounts`. `segment` ∈ `sme|mid|enterprise`; `limit` 1..1000.
```json
{"count": 1, "rows": [{"id": "C-1001", "display_name": "...", "region": "...", "segment": "sme",
                       "status": "active", "credit_vnd": 300000000, "updated_at": "..."}]}
```

### read_erp(account_id?, kind = "orders" | "credit_requests", status?, limit? = 20)
Mới nhất trước (`updated_at DESC`). `status` theo miền của `kind`; `limit` 1..1000.
```json
{"kind": "orders", "count": 2,
 "rows": [{"id": "O-...", "account_id": "C-...", "amount_vnd": 12000000, "status": "confirmed",
           "ordered_at": "...", "updated_at": "..."}]}
```
`kind=credit_requests`: rows có `id, account_id, requested_vnd, reason, status, idempotency_key, created_at, updated_at`.

### query_gold(view = "account_facts" | "region_summary", account_id?)
Gold **đã công bố**, gọi API pipeline (`/facts/{id}`, `/gold/region_summary`, `/publication`). `account_facts` cần `account_id`; `region_summary` không nhận `account_id` (`invalid_argument`).
```json
{"view": "account_facts", "gold_version": 17, "published_at": "...",
 "rows": [{"account_id": "C-1001", "display_name": "...", "region": "...", "segment": "mid", "status": "active",
           "credit_vnd": 1500000000, "confirmed_order_count": 12, "confirmed_total_vnd": 845000000,
           "open_request_count": 1, "source": "gold/account_facts"}]}
```
Khách không có trong Gold -> `rows: []` nhưng vẫn có `gold_version`. `region_summary` rows giữ nguyên trường của [region_summary.json](pipeline-api/region_summary.json).

### get_lineage(limit? = 10)
`limit` 1..100. `events` giữ nguyên định dạng OpenLineage của [lineage_events.json](pipeline-api/lineage_events.json).
```json
{"gold_version": 17, "published_at": "...", "events": [{"eventType": "COMPLETE", "job": {"name": "pipeline.gold"}, "...": "..."}]}
```

### search_documents(query, top_k? = 4, category?)
Embed `query` qua `POST litellm/v1/embeddings` (model `embed`, 384 chiều, key `MCP_LITELLM_KEY`), truy vấn Qdrant `docs` có filter vai trò (+ `category`). `query` 1..1000 ký tự, `top_k` 1..20.
```json
{"count": 2, "documents": [{"doc_id": "DOC-CREDIT-01", "title": "...", "category": "credit", "min_role": "viewer",
                            "score": 0.83, "content": "toàn văn"}]}
```

### get_document(doc_id)
```json
{"doc_id": "DOC-CREDIT-01", "title": "...", "category": "credit", "min_role": "viewer", "revision": "sha256...", "content": "..."}
```
Không tồn tại **hoặc** vượt quyền -> `not_found` (cùng thông điệp).

### create_credit_request(account_id, requested_vnd, reason, idempotency_key)
Chỉ gọi **sau khi analyst/admin đã duyệt** (agent-api lo phần duyệt).
- `0 < requested_vnd <= 5_000_000_000`; `reason` 1..500 ký tự; `idempotency_key` 8..80 ký tự `[A-Za-z0-9._:-]`.
- `request_id = "R-" + str(1_000_000_000 + int(sha256(idempotency_key).hexdigest()[:15], 16) % 9_000_000_000)` (quy ước trong `schema.sql`).
- `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING` bằng vai trò `agent_app` (chỉ INSERT + SELECT), trong một transaction.
- Gọi lại cùng key, cùng khách và số tiền -> bản ghi cũ, `created: false, idempotent_replay: true`; khác -> `conflict`.
- Khách không tồn tại -> `not_found`.
```json
{"request_id": "R-6616891718", "status": "submitted", "created": true, "idempotent_replay": false}
```
Metric: `day28_credit_requests_total{result=created|replay|rejected}`.
