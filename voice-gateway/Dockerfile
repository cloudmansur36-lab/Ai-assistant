# syntax=docker/dockerfile:1
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN addgroup --system robinx && adduser --system --ingroup robinx robinx
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
USER robinx
EXPOSE 8080
# Long-lived WebSocket service: Cloud Run needs session affinity, a high request
# timeout and a minimum instance count (see docs/DEPLOYMENT.md).
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --ws-ping-interval 20 --ws-ping-timeout 20"]
