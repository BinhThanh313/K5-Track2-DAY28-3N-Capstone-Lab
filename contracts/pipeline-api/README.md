# Hợp đồng API của service `pipeline`

Người viết và cài đặt: vai A. Người dùng: B (`mcp-data`, `mocks/platform/pipeline-stub`), C (test), Airflow.

- URL nội bộ: `PIPELINE_URL` (mặc định `http://pipeline:8000`); cổng host `127.0.0.1:28116`.
- Mọi đường dẫn cần `Authorization: Bearer ${PIPELINE_TOKEN}`, **trừ** `GET /health` và `GET /metrics`. Thiếu hoặc sai token thì 401.
- Tiền tệ là số nguyên VND. Thời gian là chuỗi ISO-8601 UTC (`...Z`).
- Các file `*.json` ở đây là **ví dụ về hình dạng** dữ liệu. Giá trị trong đó chỉ để minh họa, không được dùng trong code hay test.

## Đọc dữ liệu đã công bố

Các API đọc trả dữ liệu Gold **tại phiên bản đã công bố** (`manifests/latest.json`), không phải bản Delta mới nhất. Nhờ vậy khi contract fail, Gold mới không được công bố, và câu trả lời vẫn khớp `gold_version` cũ.

| Method path | Trả về | Mẫu |
|---|---|---|
| `GET /health` | `{"status":"ok"}` | |
| `GET /publication` | phiên bản Gold đã công bố; 404 nếu chưa công bố lần nào | [publication.json](publication.json) |
| `GET /facts/{account_id}` | một dòng `gold/account_facts`; 404 nếu không có khách | [facts.json](facts.json), [facts_404.json](facts_404.json) |
| `GET /facts?region=&segment=&limit=` | danh sách (mặc định `limit=50`, tối đa 500) | [facts_list.json](facts_list.json) |
| `GET /gold/region_summary` | toàn bộ `gold/region_summary` | [region_summary.json](region_summary.json) |
| `GET /tables` | version và số dòng của từng bảng Delta | [tables.json](tables.json) |
| `GET /lineage/events?limit=20` | sự kiện OpenLineage mới nhất trước (`limit` 1..200) | [lineage_events.json](lineage_events.json) |
| `GET /metrics` | Prometheus text format | xem `contracts/metrics.md` |

Trường của `account_facts` giống bảng `serving.account_features` trong [schema.sql](../schema.sql). Định nghĩa `confirmed_*` nằm trong `docs/DEFINITIONS.md`: đơn có `status IN ('confirmed','paid')`.

## Các bước (Airflow gọi)

`POST /steps/{step}` với `step` ∈ `bronze, silver, contract, gold, publish, docs_bronze, docs_silver, docs_contract, docs_embed`, body `{"airflow_run_id": "<run_id>"}`.

| Kết quả | HTTP | Mẫu |
|---|---|---|
| Thành công, có thay đổi | 200 | [step_ok.json](step_ok.json) |
| Thành công, không có gì mới (`bronze` dừng DAG sớm) | 200 | [step_noop.json](step_noop.json) |
| Vi phạm data contract (`contract`, `docs_contract`): Airflow **không retry** | 422 | [step_contract_422.json](step_contract_422.json) |
| Lỗi khác (Kafka, MinIO...): Airflow được retry | 500 | `{"step":"...","error":"<thông điệp ngắn>"}` |
| `step` lạ | 404 | |

Mọi bước đều **idempotent**: gọi lại với cùng `airflow_run_id` hoặc khi không có dữ liệu mới thì không sinh dữ liệu trùng.
