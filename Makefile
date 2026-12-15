# Makefile chung (Ngày 0). Mục tiêu bắt buộc theo docs/SERVICES.md:
#   models, up, test, verify, stop, status
# Mỗi vai thêm file make/<vai>.mk (A: data.mk, B: platform.mk, C: agent.mk), được include tự động.
# `test` và `verify` không có lệnh ở đây: mỗi .mk thêm điều kiện tiên quyết, vd. `verify: data-verify`.
# Windows: chạy trong Git Bash, cần GNU make (vd. `winget install ezwinports.make`).

SHELL   := bash
COMPOSE ?= docker compose

.DEFAULT_GOAL := help
.PHONY: help env-check up stop status down models test verify

help:
	@echo "make up | stop | status | test | verify | models"

env-check:
	@test -f .env || { echo "Thiếu .env: chạy scripts/init-env.sh (hoặc cp .env.example .env rồi điền bí mật)"; exit 1; }

# Idempotent: gọi lại trên hệ đang chạy chỉ tạo lại container có cấu hình đổi.
up: env-check
	$(COMPOSE) up -d --build --wait

stop:
	$(COMPOSE) stop

status:
	$(COMPOSE) ps --format 'table {{.Name}}\t{{.Status}}\t{{.Ports}}'

# Xóa container (giữ volume). Muốn chạy từ máy trống: $(COMPOSE) down -v
down:
	$(COMPOSE) down

# B định nghĩa trong make/platform.mk (tải mô hình embedding vào ./models).
models:

test:

verify:

-include make/*.mk
