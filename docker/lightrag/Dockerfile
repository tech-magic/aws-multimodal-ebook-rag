FROM python:3.11-slim

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev curl && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir \
    "lightrag-hku[api]" \
    boto3 \
    asyncpg \
    psycopg[binary] \
    sentence-transformers \
    torch --index-url https://download.pytorch.org/whl/cpu \
    pymupdf \
    fastapi \
    uvicorn

COPY services/lightrag/server.py /app/server.py
EXPOSE 9621
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "9621"]