# Ngân sách RAM (đề xuất của B · người tích hợp soát khi review)

Máy tích hợp chỉ có 11,7 GiB RAM (WSL2 cấp tối đa ~9 GiB + swap). Mục tiêu tổng container **<= 8 GiB** khi chạy ổn định.
Mỗi service phải đặt `mem_limit` không vượt cột "Giới hạn" và áp dụng tinh chỉnh ở cột cuối. Đo bằng `docker stats --no-stream`, ghi số thật vào báo cáo.

| Service | Vai | Giới hạn | Tinh chỉnh bắt buộc |
|---|---|---|---|
| postgres | B | 1g | mặc định |
| minio | B | 512m | (+ minio-init 128m, chạy một lần) |
| qdrant | B | 512m | |
| vllm-embedding | B | 3g | `--max-model-len 512`, mô hình MiniLM 384 chiều, `VLLM_CPU_KVCACHE_SPACE=1` (đo ~2,7–2,9 GiB) |
| litellm | B | 1.5g | `--num_workers 1` (đo ~0,95 GiB) |
| mcp-data / mcp-knowledge / mcp-actions | B | 256m mỗi cái | 1 worker uvicorn |
| clickhouse | B | 1.5g (đo ~0,34 GiB) | `max_server_memory_usage` 1 GiB, cache nhỏ, tắt log hệ thống thừa |
| redis | B | 128m | `maxmemory 96mb` |
| langfuse-web / langfuse-worker | B | 1280m / 768m | heap Node 1024 / 512 MB (web với 512 MB bị OOM lúc khởi động; đo ~1,05 GiB / 0,37 GiB) |
| kafka | A | 768m | `KAFKA_HEAP_OPTS=-Xmx384m -Xms384m` |
| connect | A | 1g | `HEAP_OPTS=-Xmx512m -Xms256m` |
| airflow web / scheduler | A | 1g / 1g | `AIRFLOW__WEBSERVER__WORKERS=1`, LocalExecutor `PARALLELISM=4` |
| pipeline | A | 1g | DuckDB `memory_limit='512MB'` |
| prometheus / grafana | A | 256m / 256m | retention 2d |
| agent-api | C | 512m | 1 worker |
| research-agent / sandbox-runner | C | 256m mỗi cái | sandbox con: 128m, pids 64 |
