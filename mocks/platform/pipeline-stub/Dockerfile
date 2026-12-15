# Mock của B (profile mock): pipeline-stub + load-docs-small. Build context = mocks/platform/pipeline-stub.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN pip install starlette==1.10.0 uvicorn==0.57.0 "psycopg[binary]==3.3.10" httpx==0.29.0
WORKDIR /app
COPY pipeline_stub.py load_docs.py ./
USER 10001
CMD ["uvicorn", "pipeline_stub:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
