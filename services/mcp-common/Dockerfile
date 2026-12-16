# Dockerfile chung cho mcp-data / mcp-knowledge / mcp-actions. Build context = gốc repo.
#   build: { context: .., dockerfile: services/mcp-common/Dockerfile, args: { SERVICE_DIR: mcp-data, MODULE: mcp_data } }
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

COPY services/mcp-common/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt

COPY libs/authz /opt/authz
RUN pip install --no-deps /opt/authz

ARG SERVICE_DIR
ARG MODULE
COPY services/mcp-common/mcpkit /app/mcpkit
COPY services/${SERVICE_DIR}/${MODULE} /app/${MODULE}

ENV APP_MODULE=${MODULE}.server:app
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=6 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"
CMD ["sh", "-c", "exec uvicorn \"$APP_MODULE\" --host 0.0.0.0 --port 8000 --workers 1 --no-access-log"]
