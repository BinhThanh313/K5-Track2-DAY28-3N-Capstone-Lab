FROM python:3.12-slim
WORKDIR /app
COPY services/agent-api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY services/agent-api/shared.py .
ARG COMPONENT=services/agent-api
COPY ${COMPONENT}/*.py ./
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 65534
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
