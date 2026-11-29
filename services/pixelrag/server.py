import os
import json
import asyncio
from pathlib import Path
from typing import List
import asyncpg
import boto3
import fitz  # PyMuPDF
from fastapi import FastAPI, HTTPException
from pgvector.asyncpg import register_vector
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer

app = FastAPI(title="Bookstore PixelRAG Service")

POSTGRES_DSN = os.environ["POSTGRES_DSN"]
EFS_ROOT = Path(os.getenv("EFS_ROOT", "/mnt/efs"))
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
BEDROCK_MODEL_ID = os.getenv("BEDROCK_MODEL_ID", "us.amazon.nova-pro-v1:0")
EMBED_MODEL_NAME = os.getenv("PIXELRAG_EMBED_MODEL", "BAAI/bge-m3")

bedrock = boto3.client("bedrock-runtime", region_name=AWS_REGION)
embedder = SentenceTransformer(EMBED_MODEL_NAME)
db_pool: asyncpg.Pool | None = None


async def init_conn(conn):
    await register_vector(conn)


@app.on_event("startup")
async def startup():
    global db_pool
    db_pool = await asyncpg.create_pool(POSTGRES_DSN, init=init_conn, min_size=2, max_size=10)


def describe_page_image_with_nova(image_bytes: bytes, title: str, page_num: int) -> str:
    resp = bedrock.converse(
        modelId=BEDROCK_MODEL_ID,
        messages=[
            {
                "role": "user",
                "content": [
                    {"image": {"format": "png", "source": {"bytes": image_bytes}}},
                    {
                        "text": (
                            f"Describe all diagrams, charts, tables, formulas, and key visual layout "
                            f"elements on page {page_num} of '{title}' for retrieval indexing."
                        )
                    },
                ],
            }
        ],
        inferenceConfig={"maxTokens": 512, "temperature": 0.1},
    )
    return resp["output"]["message"]["content"][0]["text"]


class PixelIndexRequest(BaseModel):
    book_id: str
    title: str
    pdf_path: str


class PixelQueryRequest(BaseModel):
    question: str
    book_ids: List[str]
    top_k: int = 4


@app.post("/index")
async def index_pdf_pages(req: PixelIndexRequest):
    pdf_file = Path(req.pdf_path)
    if not pdf_file.exists():
        raise HTTPException(status_code=404, detail="PDF file missing on EFS")

    out_dir = EFS_ROOT / "screenshots" / req.book_id
    out_dir.mkdir(parents=True, exist_ok=True)

    doc = fitz.open(str(pdf_file))
    total_pages = len(doc)

    async with db_pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO public.ebooks (book_id, title, filename, efs_pdf_path, total_pages, pixelrag_status)
            VALUES ($1, $2, $3, $4, $5, 'indexing')
            ON CONFLICT (book_id) DO UPDATE SET total_pages = EXCLUDED.total_pages
            """,
            req.book_id,
            req.title,
            pdf_file.name,
            str(pdf_file),
            total_pages,
        )

    loop = asyncio.get_running_loop()
    for page_num in range(1, total_pages + 1):
        page = doc[page_num - 1]
        pix = page.get_pixmap(dpi=150)
        img_path = out_dir / f"page_{page_num:04d}.png"
        pix.save(str(img_path))
        img_bytes = img_path.read_bytes()

        visual_desc = await loop.run_in_executor(
            None, describe_page_image_with_nova, img_bytes, req.title, page_num
        )
        page_text = page.get_text("text").strip()[:1500]
        combined = f"Book: {req.title} | Page {page_num}\nVisuals: {visual_desc}\nText: {page_text}"
        vec = await loop.run_in_executor(
            None, lambda: embedder.encode(combined, normalize_embeddings=True).tolist()
        )

        async with db_pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO public.ebook_pages (book_id, page_number, efs_image_path, page_caption, visual_embedding)
                VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT (book_id, page_number) DO UPDATE
                SET efs_image_path = EXCLUDED.efs_image_path,
                    page_caption = EXCLUDED.page_caption,
                    visual_embedding = EXCLUDED.visual_embedding
                """,
                req.book_id,
                page_num,
                str(img_path),
                visual_desc,
                vec,
            )

    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE public.ebooks SET pixelrag_status = 'ready' WHERE book_id = $1", req.book_id
        )

    return {"status": "indexed", "book_id": req.book_id, "pages_rendered": total_pages}


@app.post("/query")
async def search_pages(req: PixelQueryRequest):
    loop = asyncio.get_running_loop()
    q_vec = await loop.run_in_executor(
        None, lambda: embedder.encode(req.question, normalize_embeddings=True).tolist()
    )

    async with db_pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT p.book_id, e.title, p.page_number, p.efs_image_path, p.page_caption,
                   1 - (p.visual_embedding <=> $1::vector) AS similarity
            FROM public.ebook_pages p
            JOIN public.ebooks e ON e.book_id = p.book_id
            WHERE p.book_id = ANY($2::text[])
            ORDER BY p.visual_embedding <=> $1::vector
            LIMIT $3
            """,
            q_vec,
            req.book_ids,
            req.top_k,
        )

    return {
        "matches": [
            {
                "book_id": r["book_id"],
                "book_title": r["title"],
                "page_number": r["page_number"],
                "efs_image_path": r["efs_image_path"],
                "page_caption": r["page_caption"],
                "similarity": float(r["similarity"]),
            }
            for r in rows
        ]
    }