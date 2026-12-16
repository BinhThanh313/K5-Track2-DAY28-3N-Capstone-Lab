# services/pipeline (vai A)

FastAPI + DuckDB + Delta Lake (deltalake, trên MinIO bucket `lake`) + consumer Kafka. API theo [contracts/pipeline-api/](../../contracts/pipeline-api/README.md), metric theo [contracts/metrics.md](../../contracts/metrics.md).

## Các bước (`POST /steps/{step}`, Airflow gọi)

| Bước | Đọc → ghi | Điểm chính |
|---|---|---|
| `bronze` | Kafka `vin.*` → `bronze/cdc` | Offset đã xử lý lấy **từ chính bronze + quarantine** (không commit consumer group) → replay không trùng. Envelope sai → `quarantine/envelope`. Không có sự kiện → `changed=false` (vẫn đếm `ok`: nhịp tim). |
| `silver` | `bronze/cdc` → `silver/{accounts,orders,credit_requests}` | `ROW_NUMBER() OVER (PARTITION BY key_id ORDER BY offset_id DESC)`, bỏ `op='d'` và tombstone, `TRY_CAST` để contract bắt giá trị sai kiểu. |
| `contract` | Silver → `contracts/…`, `quarantine/contract/…` | [contracts/silver.yaml](contracts/silver.yaml): 20 check SQL trả dòng vi phạm. Vi phạm → **422**, lineage FAIL. |
| `gold` | Silver → `gold/account_facts`, `gold/region_summary` | Chỉ chạy khi contract ĐẠT cho đúng version Silver hiện tại. Định nghĩa: [docs/DEFINITIONS.md](../../docs/DEFINITIONS.md). |
| `publish` | Gold → `serving.account_features`, `manifests/latest.json` | Một transaction Postgres (role `ingest`), xóa khách không còn. Cập nhật gauge. |
| `docs_bronze/silver/contract` | `data/docs/policies.json` → `bronze/documents` → `silver/documents` | Revision = sha256(title + content); tài liệu biến mất khỏi file → `op='d'`. 7 check. |
| `docs_embed` | `silver/documents` → Qdrant `docs` | Theo [contracts/qdrant.md](../../contracts/qdrant.md): collection 384 chiều cosine + index `doc_id/category/min_role`; chỉ embed tài liệu mới/đổi revision (lô 16, kiểm 384 chiều trước khi ghi); point id `uuid5(doc_id)`; xóa point không còn trong Silver; gauge `docs_indexed`. |

Mọi bước idempotent: Silver/Gold chỉ tạo version Delta mới khi **nội dung** đổi (`lake.overwrite_if_changed`). Một khóa trong tiến trình bảo đảm chỉ một bước ghi tại một thời điểm.

## API đọc

Đọc Gold tại version **đã công bố** trong `manifests/latest.json`, không phải bản Delta mới nhất: contract fail thì câu trả lời vẫn khớp `gold_version` cũ.

## Chạy thử (từ thư mục gốc)

```bash
make cdc-up pipeline-up        # postgres, kafka, connect, minio, pipeline
make pipeline-run              # 5 bước theo thứ tự DAG
make docs-mock-up              # embed-stub (mock) + qdrant, pipeline trỏ EMBED_URL sang stub
make docs-run                  # 4 bước tài liệu
make docs-verify               # tự kiểm Qdrant -> evidence/cp3-qdrant.txt
make pipeline-get P=/publication
make pipeline-verify           # tự kiểm CP3 -> evidence/cp3-lakehouse.txt
```
