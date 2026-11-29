import os
import re
import shutil
import hashlib
import asyncio
from pathlib import Path
import asyncpg
import boto3
import httpx
import chainlit as cl
from chainlit.input_widget import Select, MultiSelect

AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
BEDROCK_MODEL_ID = os.getenv("BEDROCK_MODEL_ID", "us.amazon.nova-pro-v1:0")
DATABASE_URL = os.environ["DATABASE_URL"]
LIGHTRAG_URL = os.environ["LIGHTRAG_URL"]
PIXELRAG_URL = os.environ["PIXELRAG_URL"]
EFS_BOOKS_DIR = Path(os.getenv("EFS_ROOT", "/mnt/efs")) / "books"

bedrock = boto3.client("bedrock-runtime", region_name=AWS_REGION)


@cl.password_auth_callback
def auth_callback(username: str, password: str):
    if username == os.getenv("ADMIN_USER", "admin") and password == os.getenv("ADMIN_PASS", "bookstore2026"):
        return cl.User(identifier=username, metadata={"role": "admin"})
    return None


async def fetch_indexed_books() -> list[dict]:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        rows = await conn.fetch(
            """
            SELECT book_id, title, total_pages
            FROM public.ebooks
            WHERE pixelrag_status = 'ready'
            ORDER BY created_at DESC, title ASC
            """
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def refresh_chat_settings(select_new_book_ids: list[str] | None = None):
    """Fetches latest indexed ebooks from Postgres and updates the ChatSettings UI widget."""
    books = await fetch_indexed_books()
    book_map = {f"{b['title']} ({b['total_pages']}p)": b["book_id"] for b in books}
    cl.user_session.set("book_map", book_map)

    all_labels = list(book_map.keys())
    if select_new_book_ids:
        initial_labels = [lbl for lbl, bid in book_map.items() if bid in select_new_book_ids]
        scope_idx = 1  # Switch to "Selected Ebooks Only" when targeting newly uploaded books
        cl.user_session.set("selected_book_ids", select_new_book_ids)
    else:
        initial_labels = all_labels
        scope_idx = 0
        cl.user_session.set("selected_book_ids", list(book_map.values()))

    await cl.ChatSettings(
        [
            Select(
                id="scope_mode",
                label="Search Scope",
                values=["All Indexed Ebooks", "Selected Ebooks Only"],
                initial_index=scope_idx,
            ),
            MultiSelect(
                id="chosen_books",
                label="Choose One or More Ebooks",
                values=all_labels if all_labels else ["No ebooks indexed yet"],
                initial=initial_labels,
            ),
        ]
    ).send()


def sanitize_filename(name: str) -> str:
    stem = Path(name).stem
    clean = re.sub(r"[^a-zA-Z0-9._-]+", "_", stem).strip("_")
    return f"{clean or 'ebook'}.pdf"


async def ingest_uploaded_pdfs(pdf_files: list) -> list[str]:
    """Copies uploaded PDFs to shared EFS /mnt/efs/books and indexes them in PixelRAG + LightRAG."""
    EFS_BOOKS_DIR.mkdir(parents=True, exist_ok=True)
    newly_indexed_ids: list[str] = []

    for f in pdf_files:
        safe_name = sanitize_filename(f.name)
        dest_path = EFS_BOOKS_DIR / safe_name
        shutil.copy2(f.path, dest_path)

        book_id = "book_" + hashlib.sha1(safe_name.encode()).hexdigest()[:12]
        title = Path(safe_name).stem.replace("_", " ").title()
        payload = {"book_id": book_id, "title": title, "pdf_path": str(dest_path)}

        async with cl.Step(name=f"Indexing '{title}' ({safe_name})", type="tool") as step:
            step.input = f"Saved to EFS: `{dest_path}`\nRunning PixelRAG page rendering + LightRAG knowledge graph extraction..."
            async with httpx.AsyncClient(timeout=900.0) as client:
                pr_task = client.post(f"{PIXELRAG_URL}/index", json=payload)
                lr_task = client.post(f"{LIGHTRAG_URL}/index", json=payload)
                pr_resp, lr_resp = await asyncio.gather(pr_task, lr_task, return_exceptions=True)

            if isinstance(pr_resp, Exception) or pr_resp.status_code != 200:
                err = pr_resp if isinstance(pr_resp, Exception) else pr_resp.text
                step.output = f"PixelRAG indexing failed: {err}"
                continue

            if isinstance(lr_resp, Exception) or lr_resp.status_code != 200:
                err = lr_resp if isinstance(lr_resp, Exception) else lr_resp.text
                step.output = f"LightRAG indexing failed: {err}"
                continue

            # Mark LightRAG status ready in Postgres
            conn = await asyncpg.connect(DATABASE_URL)
            try:
                await conn.execute(
                    "UPDATE public.ebooks SET lightrag_status = 'ready' WHERE book_id = $1",
                    book_id,
                )
            finally:
                await conn.close()

            pr_data = pr_resp.json()
            lr_data = lr_resp.json()
            step.output = (
                f"Indexed **{title}** (`{book_id}`): "
                f"{pr_data.get('pages_rendered', 0)} visual pages rendered to EFS, "
                f"{lr_data.get('pages_indexed', 0)} text pages added to Apache AGE & pgvector."
            )
            newly_indexed_ids.append(book_id)

    return newly_indexed_ids


@cl.on_chat_start
async def on_chat_start():
    await refresh_chat_settings()
    actions = [
        cl.Action(
            name="upload_ebooks_action",
            payload={"action": "upload"},
            label="Upload & Index PDF Ebooks",
            description="Upload one or more PDF ebooks to EFS and index them into LightRAG + PixelRAG",
        )
    ]
    await cl.Message(
        content="Ready. Use the **paperclip icon** to attach PDFs directly or click **Upload & Index PDF Ebooks** below.",
        actions=actions,
    ).send()


@cl.action_callback("upload_ebooks_action")
async def on_upload_action(action: cl.Action):
    files = await cl.AskFileMessage(
        content="Select up to **5 PDF ebooks** (max 250 MB each) to upload to EFS and index:",
        accept={"application/pdf": [".pdf"]},
        max_size_mb=250,
        max_files=5,
        timeout=300,
    ).send()

    if not files:
        await cl.Message(content="Upload cancelled or timed out.").send()
        return

    new_ids = await ingest_uploaded_pdfs(files)
    if new_ids:
        await refresh_chat_settings(select_new_book_ids=new_ids)
        await cl.Message(
            content=f"Successfully indexed **{len(new_ids)}** ebook(s) and updated **Chat Settings**. Ask your question now!"
        ).send()


@cl.on_settings_update
async def apply_settings(settings: dict):
    book_map: dict = cl.user_session.get("book_map", {})
    if settings.get("scope_mode") == "All Indexed Ebooks":
        cl.user_session.set("selected_book_ids", list(book_map.values()))
    else:
        chosen_labels = settings.get("chosen_books", [])
        ids = [book_map[lbl] for lbl in chosen_labels if lbl in book_map]
        cl.user_session.set("selected_book_ids", ids)


@cl.on_message
async def on_message(message: cl.Message):
    # Handle PDFs attached directly via the chat input paperclip
    pdf_attachments = [
        el for el in (message.elements or [])
        if (el.mime == "application/pdf") or (el.name and el.name.lower().endswith(".pdf"))
    ]

    if pdf_attachments:
        new_ids = await ingest_uploaded_pdfs(pdf_attachments)
        if new_ids:
            await refresh_chat_settings(select_new_book_ids=new_ids)
        # If user uploaded PDFs without typing a question, stop after indexing
        if not message.content.strip():
            await cl.Message(
                content="Ebook indexing complete. You can now ask questions about the newly added book(s)."
            ).send()
            return

    book_ids = cl.user_session.get("selected_book_ids", [])
    if not book_ids:
        await cl.Message(
            content="No indexed ebooks selected. Upload a PDF or select ebooks in **Chat Settings**."
        ).send()
        return

    async with httpx.AsyncClient(timeout=120.0) as client:
        lr_task = client.post(
            f"{LIGHTRAG_URL}/query",
            json={"question": message.content, "book_ids": book_ids, "mode": "hybrid"},
        )
        pr_task = client.post(
            f"{PIXELRAG_URL}/query",
            json={"question": message.content, "book_ids": book_ids, "top_k": 3},
        )
        lr_resp, pr_resp = await asyncio.gather(lr_task, pr_task)

    lr_contexts = lr_resp.json().get("contexts", [])
    pixel_matches = pr_resp.json().get("matches", [])

    content_blocks = []
    elements = []
    citation_lines = []

    for idx, match in enumerate(pixel_matches, start=1):
        img_path = match["efs_image_path"]
        label = f"{match['book_title']} - Page {match['page_number']}"
        citation_lines.append(
            f"- **[{idx}] {label}** (Visual match: {match['similarity']:.2f}): {match['page_caption'][:180]}..."
        )
        if os.path.exists(img_path):
            with open(img_path, "rb") as f:
                content_blocks.append({"image": {"format": "png", "source": {"bytes": f.read()}}})
            elements.append(cl.Image(name=label, path=img_path, display="inline"))

    graph_text = "\n\n".join(
        f"Book ID: {c['book_id']}\n{c['graph_vector_context']}" for c in lr_contexts
    )

    prompt_text = f"""You are an authoritative research assistant answering from indexed PDF ebooks.
Use ONLY the LightRAG Knowledge Graph/Vector context and the attached PixelRAG page images.
Every factual statement MUST cite the exact ebook title and page number in brackets, e.g. [Book Title, Page 42].

### LightRAG Context:
{graph_text}

### PixelRAG Matched Pages:
{chr(10).join(citation_lines)}

### User Question:
{message.content}
"""
    content_blocks.append({"text": prompt_text})

    loop = asyncio.get_running_loop()
    nova_resp = await loop.run_in_executor(
        None,
        lambda: bedrock.converse(
            modelId=BEDROCK_MODEL_ID,
            messages=[{"role": "user", "content": content_blocks}],
            inferenceConfig={"maxTokens": 2048, "temperature": 0.2},
        ),
    )
    answer_text = nova_resp["output"]["message"]["content"][0]["text"]

    full_response = (
        f"{answer_text}\n\n---\n### Page References & Visual Previews\n"
        + ("\n".join(citation_lines) if citation_lines else "No page images matched.")
    )

    await cl.Message(content=full_response, elements=elements).send()