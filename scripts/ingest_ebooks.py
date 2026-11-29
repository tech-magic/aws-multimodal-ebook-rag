import asyncio
import hashlib
from pathlib import Path
import httpx

EFS_BOOKS = Path("/mnt/efs/books")
LIGHTRAG_URL = "http://127.0.0.1:9621"
PIXELRAG_URL = "http://127.0.0.1:8010"


async def index_one(pdf: Path):
    book_id = "book_" + hashlib.sha1(pdf.name.encode()).hexdigest()[:12]
    title = pdf.stem.replace("_", " ").title()
    payload = {"book_id": book_id, "title": title, "pdf_path": str(pdf)}

    async with httpx.AsyncClient(timeout=600.0) as client:
        r1, r2 = await asyncio.gather(
            client.post(f"{PIXELRAG_URL}/index", json=payload),
            client.post(f"{LIGHTRAG_URL}/index", json=payload),
        )
        print(f"Indexed {title} ({book_id}): PixelRAG={r1.status_code}, LightRAG={r2.status_code}")


async def main():
    pdfs = sorted(EFS_BOOKS.glob("*.pdf"))
    for pdf in pdfs:
        await index_one(pdf)


if __name__ == "__main__":
    asyncio.run(main())