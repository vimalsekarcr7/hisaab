FROM python:3.11-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend/ /app/backend/
COPY frontend/ /app/frontend/
COPY eval/goldset/ /app/eval/goldset/
COPY eval/results/ /app/eval/results/

# workers are in India: "aaj" (today) must follow IST, not the container's UTC
ENV TZ=Asia/Kolkata \
    FRONTEND_DIR=/app/frontend \
    DATABASE_PATH=/app/data/hisaab.db \
    PYTHONUNBUFFERED=1

RUN mkdir -p /app/data

WORKDIR /app/backend
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('PORT','8000'), timeout=4)" || exit 1

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
