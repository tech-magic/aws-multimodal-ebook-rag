FROM python:3.11-slim

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir \
    chainlit \
    asyncpg \
    boto3 \
    httpx \
    pillow

COPY services/chainlit/app.py /app/app.py
COPY services/chainlit/chainlit.md /app/chainlit.md
COPY services/chainlit/.chainlit /app/.chainlit

EXPOSE 8000
CMD ["chainlit", "run", "app.py", "--host", "0.0.0.0", "--port", "8000"]