# make/data.mk · vai A (Data + Giám sát). Được Makefile chung include tự động.
# Windows: chạy trong Git Bash; đổi trình Python bằng `make data-gen PYTHON=py`.

PYTHON    ?= python
# Git Bash (Windows): giữ nguyên đường dẫn Linux khi gọi docker exec
export MSYS_NO_PATHCONV := 1
DATA_SEED ?= 28
SEED_SQL  := data/out/seed.sql
DOCS_JSON := data/docs/policies.json

.PHONY: data-gen data-check docs-check data-load data-verify data-ready

# A1: sinh dữ liệu nguồn xác định (200 khách, 2000 đơn, 300 yêu cầu)
data-gen:
	$(PYTHON) data/generator/generate.py --seed $(DATA_SEED) --out $(SEED_SQL)

# CP2: hai lần chạy cùng seed phải ra cùng checksum
data-check:
	@mkdir -p .work
	@$(PYTHON) data/generator/generate.py --seed $(DATA_SEED) --out .work/seed-1.sql | cut -d' ' -f1 > .work/seed-1.sha
	@$(PYTHON) data/generator/generate.py --seed $(DATA_SEED) --out .work/seed-2.sql | cut -d' ' -f1 > .work/seed-2.sha
	@if cmp -s .work/seed-1.sha .work/seed-2.sha; then \
		echo "data-check OK: seed=$(DATA_SEED) sha256=$$(cat .work/seed-1.sha)"; \
	else echo "data-check FAIL: checksum khác nhau"; exit 1; fi

# A2: kiểm bộ tài liệu chính sách
docs-check:
	$(PYTHON) data/generator/check_docs.py $(DOCS_JSON)

# Nạp seed vào Postgres đang chạy (schema đã có nhờ infra/postgres/init.sh). Idempotent.
data-load: data-gen
	$(COMPOSE) exec -T postgres psql -v ON_ERROR_STOP=1 -U postgres -d capstone < $(SEED_SQL)
	@$(COMPOSE) exec -T postgres psql -U postgres -d capstone -tAc \
		"SELECT 'accounts=' || (SELECT count(*) FROM crm.accounts) || ' orders=' || (SELECT count(*) FROM erp.orders) || ' requests=' || (SELECT count(*) FROM erp.credit_requests)"

# A3: CDC. Bật postgres + kafka + connect, đăng ký connector (idempotent), snapshot seed đã nạp.
CDC_SERVICES := postgres kafka connect
.PHONY: cdc-up cdc-register cdc-status cdc-topics cdc-verify

cdc-up:
	$(COMPOSE) up -d --wait $(CDC_SERVICES)
	$(MAKE) cdc-register

cdc-register:
	$(COMPOSE) up --no-log-prefix register-cdc
	@test "$$($(COMPOSE) ps -a --format '{{.ExitCode}}' register-cdc)" = 0 || { echo "register-cdc lỗi"; exit 1; }

cdc-status:
	@curl -fsS http://127.0.0.1:28115/connectors/vin-cdc/status; echo

cdc-topics:
	$(COMPOSE) exec -T kafka /opt/kafka/bin/kafka-get-offsets.sh --bootstrap-server localhost:9092 --topic 'vin\..*'

# Tự kiểm CP2 -> evidence/cp2-cdc.txt
cdc-verify:
	@mkdir -p evidence
	set -o pipefail; COMPOSE="$(COMPOSE)" PYTHON="$(PYTHON)" DATA_SEED=$(DATA_SEED) bash infra/cdc/verify.sh | tee evidence/cp2-cdc.txt

# A4: gọi các bước pipeline bằng tay (Airflow làm việc này mỗi phút ở giai đoạn 4).
# Token đọc từ .env, không in ra màn hình.
PIPELINE_URL_HOST := http://127.0.0.1:28116
PIPE_CURL = curl -sS -H "Authorization: Bearer $$(grep '^PIPELINE_TOKEN=' .env | cut -d= -f2-)" -H 'Content-Type: application/json'
.PHONY: pipeline-up pipeline-step pipeline-run docs-run pipeline-get

pipeline-up:
	$(COMPOSE) up -d --build --wait minio minio-init pipeline

# make pipeline-step STEP=bronze
pipeline-step:
	@$(PIPE_CURL) -X POST -d '{"airflow_run_id":"manual__$(STEP)"}' -w '  [HTTP %{http_code}]\n' $(PIPELINE_URL_HOST)/steps/$(STEP)

pipeline-run:
	@for s in bronze silver contract gold publish; do $(MAKE) --no-print-directory pipeline-step STEP=$$s; done

docs-run:
	@for s in docs_bronze docs_silver docs_contract docs_embed; do $(MAKE) --no-print-directory pipeline-step STEP=$$s; done

# make pipeline-get P=/facts/C-1001
pipeline-get:
	@$(PIPE_CURL) $(PIPELINE_URL_HOST)$(P); echo

data-verify: data-check docs-check

verify: data-verify

# Tự kiểm CP3 -> evidence/cp3-lakehouse.txt (DRIVER=airflow sau khi có Airflow ở giai đoạn 4)
DRIVER ?= manual
.PHONY: pipeline-verify
pipeline-verify:
	@mkdir -p evidence
	set -o pipefail; COMPOSE="$(COMPOSE)" PYTHON="$(PYTHON)" DRIVER=$(DRIVER) bash services/pipeline/scripts/verify_cp3.sh | tee evidence/cp3-lakehouse.txt

# A6: Airflow (UI http://127.0.0.1:28102, user admin, mật khẩu AIRFLOW_ADMIN_PASSWORD trong .env)
AIRFLOW_SERVICES := airflow-init airflow-webserver airflow-scheduler
.PHONY: airflow-up airflow-down airflow-runs
airflow-up:
	$(COMPOSE) up -d --wait $(AIRFLOW_SERVICES)

airflow-down:
	$(COMPOSE) stop airflow-webserver airflow-scheduler

airflow-runs:
	@$(COMPOSE) exec -T airflow-scheduler airflow dags list-runs -d day28_lakehouse -o plain 2>/dev/null | grep '^day28' | head -10

# A7: tài liệu -> Qdrant. Khi chưa có vllm-embedding của B: dùng embed-stub (profile mock).
EMBED_STUB_URL := http://embed-stub:8000/v1/embeddings
.PHONY: docs-mock-up docs-verify
docs-mock-up:
	$(COMPOSE) --profile mock up -d --build --wait embed-stub qdrant
	EMBED_URL=$(EMBED_STUB_URL) $(COMPOSE) up -d --build --wait pipeline

# Tự kiểm Qdrant (CP3 mục 5 + lọc vai trò) -> evidence/cp3-qdrant.txt
docs-verify:
	@mkdir -p evidence
	set -o pipefail; COMPOSE="$(COMPOSE)" bash services/pipeline/scripts/verify_docs.sh | tee evidence/cp3-qdrant.txt

# ---------------- A8: Prometheus + SLO + Grafana ----------------
PROM_IMAGE := prom/prometheus:v3.5.0
.PHONY: obs-check obs-dashboard obs-up obs-reload obs-verify

# Kiểm tĩnh, không cần hệ chạy: cú pháp luật + 7 ca test alert (báo đúng khi hỏng, im khi nhàn rỗi)
obs-check:
	docker run --rm -v "$(CURDIR)/infra/prometheus:/w" -w /w/tests --entrypoint promtool $(PROM_IMAGE) check rules ../slo.yaml
	docker run --rm -v "$(CURDIR)/infra/prometheus:/w" -w /w/tests --entrypoint promtool $(PROM_IMAGE) test rules slo_test.yaml

# Sinh lại infra/grafana/dashboards/day28.json từ build_dashboard.py
obs-dashboard:
	$(PYTHON) infra/grafana/build_dashboard.py

obs-up:
	$(COMPOSE) up -d --wait prometheus grafana

# Nạp lại cấu hình/luật Prometheus sau khi sửa file (không restart)
obs-reload:
	curl -fsS -X POST http://127.0.0.1:28106/-/reload && echo "prometheus reloaded"

# CP6: target, luật, Grafana, tắt pipeline -> ScrapeDown firing -> bật lại -> resolved
obs-verify:
	@mkdir -p evidence .work
	set -o pipefail; COMPOSE="$(COMPOSE)" PYTHON="$(PYTHON)" bash infra/prometheus/verify_cp6.sh | tee evidence/cp6-observability.txt

# Máy trống: `make up` xong chưa chắc Gold đã công bố / Qdrant đã có tài liệu (DAG chạy theo lịch).
# `make test` chờ hai điều kiện đó trước khi chạy acceptance (agent-test là bước test của C).
data-ready:
	$(PYTHON) data/wait_ready.py 600

agent-test: data-ready
