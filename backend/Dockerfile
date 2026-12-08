FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TOKENIZERS_PARALLELISM=false

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libheif-dev \
        tesseract-ocr \
        tesseract-ocr-eng \
        tesseract-ocr-swa \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-worker.txt ./
RUN pip install --no-cache-dir -r requirements-worker.txt

COPY app ./app
COPY scripts ./scripts
COPY migrations ./migrations
COPY policies ./policies
COPY sql ./sql
COPY alembic.ini worker.py ./
RUN python scripts/preload_embedding_model.py

CMD ["python", "worker.py"]
