# make/data.mk · vai A (Data + Giám sát). Được Makefile chung include tự động.
# Windows: chạy trong Git Bash; đổi trình Python bằng `make data-gen PYTHON=py`.

PYTHON    ?= python
# Git Bash (Windows): giữ nguyên đường dẫn Linux khi gọi docker exec
export MSYS_NO_PATHCONV := 1
DATA_SEED ?= 28
SEED_SQL  := data/out/seed.sql
DOCS_JSON := data/docs/policies.json

.PHONY: data-gen data-check docs-check data-load data-verify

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

data-verify: data-check docs-check

verify: data-verify
