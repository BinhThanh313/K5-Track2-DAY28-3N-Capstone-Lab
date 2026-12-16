# make/platform.mk · Chủ sở hữu: B (Platform + Gateway). Được Makefile gốc include tự động.
# Gắn vào mục tiêu chung bằng điều kiện tiên quyết (không sửa Makefile gốc):
#   env-check <- init-env      : `make up` tự sinh .env nếu chưa có
#   up        <- platform-models: tải mô hình embedding lần đầu (bỏ qua nếu đã có)
#   models    <- platform-models
#   verify    <- platform-verify: tự kiểm CP1 + CP4, lưu evidence/
.PHONY: init-env platform-models platform-verify mock-up mock-down token reset

init-env:
	@bash scripts/init-env.sh

env-check: init-env

platform-models:
	@bash scripts/download-model.sh

models: platform-models
up: platform-models

# CP1 + CP4. Kiểm cổng host bằng curl, phần cần JWT/mạng nội bộ chạy trong container mcp-data.
platform-verify:
	@bash scripts/verify-platform.sh

verify: platform-verify

# Phát triển không cần A: thêm pipeline-stub (alias `pipeline`), nạp seed_small + docs_small.
mock-up: env-check platform-models
	$(COMPOSE) --profile mock up -d --build --wait pipeline-stub
	$(COMPOSE) --profile mock run --rm seed-small
	$(COMPOSE) --profile mock run --rm load-docs-small

mock-down:
	$(COMPOSE) --profile mock stop pipeline-stub

# In một JWT thử (mặc định analyst, 1 giờ): make token ROLE=viewer
ROLE ?= analyst
token:
	@$(COMPOSE) exec -T mcp-data python -c "from authz import issue; print(issue('dev-$(ROLE)', '$(ROLE)', 3600))"

# Xóa sạch container + volume của project (kiểm "máy trống"). Hỏi lại trước khi xóa.
reset:
	@read -r -p "Xóa toàn bộ container và volume của vin-day28? [y/N] " a; [ "$$a" = y ]
	$(COMPOSE) --profile mock down -v --remove-orphans
