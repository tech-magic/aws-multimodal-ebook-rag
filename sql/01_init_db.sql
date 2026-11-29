-- Enable vector and graph extensions
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS age;
LOAD 'age';
SET search_path = ag_catalog, "$user", public;

-- Pre-create LightRAG knowledge graph namespace
SELECT create_graph('bookstore_kg');

-- 1. Catalog of indexed PDF ebooks
CREATE TABLE IF NOT EXISTS public.ebooks (
    book_id         TEXT PRIMARY KEY,
    title           TEXT NOT NULL,
    filename        TEXT NOT NULL,
    efs_pdf_path    TEXT NOT NULL,
    total_pages     INTEGER NOT NULL,
    lightrag_status TEXT DEFAULT 'pending',
    pixelrag_status TEXT DEFAULT 'pending',
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- 2. PixelRAG page-level visual & OCR index (maps directly to EFS screenshots)
CREATE TABLE IF NOT EXISTS public.ebook_pages (
    id                  BIGSERIAL PRIMARY KEY,
    book_id             TEXT NOT NULL REFERENCES public.ebooks(book_id) ON DELETE CASCADE,
    page_number         INTEGER NOT NULL,
    efs_image_path      TEXT NOT NULL,
    page_caption        TEXT,
    visual_embedding    vector(1024),
    UNIQUE (book_id, page_number)
);

CREATE INDEX IF NOT EXISTS idx_ebook_pages_book_id ON public.ebook_pages(book_id);
CREATE INDEX IF NOT EXISTS idx_ebook_pages_vec ON public.ebook_pages
    USING hnsw (visual_embedding vector_cosine_ops);

-- 3. Chainlit Official PostgreSQL Data Layer Schema
CREATE TABLE IF NOT EXISTS public.users (
    "id" UUID PRIMARY KEY,
    "identifier" TEXT NOT NULL UNIQUE,
    "metadata" JSONB NOT NULL DEFAULT '{}'::jsonb,
    "createdAt" TEXT
);

CREATE TABLE IF NOT EXISTS public.threads (
    "id" UUID PRIMARY KEY,
    "createdAt" TEXT,
    "name" TEXT,
    "userId" UUID REFERENCES public.users("id") ON DELETE CASCADE,
    "userIdentifier" TEXT,
    "tags" TEXT[],
    "metadata" JSONB DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS public.steps (
    "id" UUID PRIMARY KEY,
    "name" TEXT NOT NULL,
    "type" TEXT NOT NULL,
    "threadId" UUID NOT NULL REFERENCES public.threads("id") ON DELETE CASCADE,
    "parentId" UUID,
    "streaming" BOOLEAN NOT NULL DEFAULT FALSE,
    "waitForAnswer" BOOLEAN DEFAULT FALSE,
    "isError" BOOLEAN DEFAULT FALSE,
    "metadata" JSONB DEFAULT '{}'::jsonb,
    "tags" TEXT[],
    "input" TEXT,
    "output" TEXT,
    "createdAt" TEXT,
    "start" TEXT,
    "end" TEXT,
    "generation" JSONB,
    "showInput" TEXT,
    "language" TEXT,
    "indent" INT
);

CREATE TABLE IF NOT EXISTS public.elements (
    "id" UUID PRIMARY KEY,
    "threadId" UUID REFERENCES public.threads("id") ON DELETE CASCADE,
    "type" TEXT,
    "url" TEXT,
    "chainlitKey" TEXT,
    "name" TEXT NOT NULL,
    "display" TEXT,
    "objectKey" TEXT,
    "size" TEXT,
    "page" INT,
    "language" TEXT,
    "forId" UUID,
    "mime" TEXT,
    "props" JSONB DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS public.feedbacks (
    "id" UUID PRIMARY KEY,
    "forId" UUID NOT NULL,
    "threadId" UUID NOT NULL,
    "value" INT NOT NULL,
    "comment" TEXT
);