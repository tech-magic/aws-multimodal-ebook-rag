import os
import json
import asyncio
from pathlib import Path
from typing import List, Optional
import boto3
import fitz  # PyMuPDF
import numpy as np
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer
from lightrag import LightRAG, QueryParam
from lightrag.utils import EmbeddingFunc

app = FastAPI(title="Bookstore LightRAG Service")

AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
BEDROCK_MODEL_ID = os.getenv("BEDROCK_MODEL_ID", "us.amazon.nova-pro-v1:0")
HF_MODEL_NAME = os.getenv("HF_EMBEDDING_MODEL", "BAAI/bge-m3")
EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "1024"))
EFS_ROOT = Path(os.getenv("EFS_ROOT", "/mnt/efs"))

bedrock = boto3.client("bedrock-runtime", region_name=AWS_REGION)
embed_model = SentenceTransformer(HF_MODEL_NAME)
_rag_instances: dict[str, LightRAG] = {}


async def hf_embed(texts: list[str]) -> np.ndarray:
    loop = asyncio.get_running_loop()
    vecs = await loop.run_in_executor(
        None, lambda: embed_model.encode(texts, normalize_embeddings=True)
    )
    return np.array(vecs, dtype=np.float32)


async def bedrock_nova_complete(
    prompt: str,
    system_prompt: Optional[str] = None,
    history_messages: list = [],
    **kwargs,
) -> str:
    messages = []
    for msg in history_messages:
        role = "user" if msg.get("role") == "user" else "assistant"
        messages.append({"role": role, "content": [{"text": msg["content"]}]})
    messages.append({"role": "user", "content": [{"text": prompt}]})

    body = {
        "messages": messages,
        "inferenceConfig": {"maxTokens": 2048, "temperature": 0.2},
    }
    if system_prompt:
        body["system"] = [{"text": system_prompt}]

    loop = asyncio.get_running_loop()
    resp = await loop.run_in_executor(
        None,
        lambda: bedrock.converse(
            modelId=BEDROCK_MODEL_ID,
            messages=body["messages"],
            system=body.get("system", []),
            inferenceConfig=body["inferenceConfig"],
        ),
    )
    return resp["output"]["message"]["content"][0]["text"]


async def get_book_rag(book_id: str) -> LightRAG:
    if book_id not in _rag_instances:
        work_dir = EFS_ROOT / "indexes" / "lightrag" / book_id
        work_dir.mkdir(parents=True, exist_ok=True)
        rag = LightRAG(
            working_dir=str(work_dir),
            workspace=book_id,
            llm_model_func=bedrock_nova_complete,
            embedding_func=EmbeddingFunc(
                embedding_dim=EMBEDDING_DIM,
                max_token_size=8192,
                func=hf_embed,
            ),
            kv_storage="PGKVStorage",
            vector_storage="PGVectorStorage",
            graph_storage="PGGraphStorage",
            doc_status_storage="PGDocStatusStorage",
        )
        await rag.initialize_storages()
        _rag_instances[book_id] = rag
    return _rag_instances[book_id]


class IndexRequest(BaseModel):
    book_id: str
    title: str
    pdf_path: str


class QueryRequest(BaseModel):
    question: str
    book_ids: List[str]
    mode: str = "hybrid"


@app.post("/index")
async def index_ebook(req: IndexRequest):
    pdf_file = Path(req.pdf_path)
    if not pdf_file.exists():
        raise HTTPException(status_code=404, detail=f"PDF not found: {req.pdf_path}")

    rag = await get_book_rag(req.book_id)
    doc = fitz.open(str(pdf_file))
    page_docs = []
    for idx, page in enumerate(doc, start=1):
        text = page.get_text("text").strip()
        if text:
            stamped = (
                f"[SOURCE_BOOK_ID={req.book_id} | BOOK_TITLE={req.title} | PAGE={idx}]\n"
                f"{text}\n"
                f"[END_PAGE={idx}]"
            )
            page_docs.append(stamped)

    if page_docs:
        await rag.ainsert(page_docs)

    return {"status": "indexed", "book_id": req.book_id, "pages_indexed": len(page_docs)}


@app.post("/query")
async def query_ebooks(req: QueryRequest):
    if not req.book_ids:
        raise HTTPException(status_code=400, detail="Select at least one book_id")

    per_book_contexts = []
    for book_id in req.book_ids:
        rag = await get_book_rag(book_id)
        ctx = await rag.aquery(
            req.question,
            param=QueryParam(mode=req.mode, only_need_context=True),
        )
        per_book_contexts.append({"book_id": book_id, "graph_vector_context": ctx})

    return {"contexts": per_book_contexts}