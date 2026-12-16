# Include from the team Makefile. Override AGENT_PYTHON for Linux CI.
ifeq ($(OS),Windows_NT)
AGENT_PYTHON ?= python   # không ghi cứng đường dẫn máy cá nhân; đổi bằng make test AGENT_PYTHON=...
else
AGENT_PYTHON ?= python3
endif

.PHONY: test agent-test agent-smoke agent-sandbox-image
test: agent-test
agent-test:
	$(AGENT_PYTHON) tests/acceptance/acceptance.py

agent-sandbox-image:
	docker pull python:3.12-slim

agent-smoke:
	powershell -NoProfile -File mocks/agent/smoke.ps1 up
	powershell -NoProfile -File mocks/agent/smoke.ps1 test
