FROM python:3.11-slim

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev poppler-utils && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir \
    fastapi \
    uvicorn \
    pymupdf \
    pillow \
    asyncpg \
    pgvector \
    boto3 \
    torch \
    transformers \
    sentence-transformers \
    git+https://github.com/StarTrail-org/PixelRAG.git

COPY services/pixelrag/server.py /app/server.py
EXPOSE 8010
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8010"]