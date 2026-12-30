FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 curl ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY alembic.ini pyproject.toml ./
COPY app ./app
COPY scripts ./scripts

RUN adduser --disabled-password --gecos "" botuser \
    && mkdir -p /app/logs /app/backups /app/exports \
    && chown -R botuser:botuser /app
USER botuser

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os,sys;sys.exit(0 if os.environ.get('BOT_TOKEN') else 1)"

CMD ["sh", "-c", "python scripts/init_db.py && exec python -m app.main"]
