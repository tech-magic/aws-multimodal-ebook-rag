# AWS Multimodal Ebook RAG Platform

A multimodal PDF ebook retrieval-augmented generation (RAG) platform deployed on AWS using **Chainlit**, **LightRAG**, **PixelRAG**, **Amazon Bedrock Nova Pro** (`us.amazon.nova-pro-v1:0`), **PostgreSQL (`pgvector` + `Apache AGE`)**, **Amazon EFS**, **Terraform**, and **Ansible**.

---

## Architecture Overview

* **Chainlit UI (`chainlit` node):** Public-facing chat interface with multi-book selection (`All Indexed Ebooks` vs. specific titles), direct PDF upload & live indexing, inline page screenshots, and persistent PostgreSQL chat history.
* **LightRAG (`lightrag` private node):** Extracts entities, relationships, and semantic text chunks per ebook into PostgreSQL (`Apache AGE` knowledge graph + `pgvector`) using `BAAI/bge-m3` embeddings and Amazon Bedrock Nova Pro.
* **PixelRAG (`pixelrag` private node):** Renders PDF pages into high-resolution PNG screenshots on Amazon EFS and indexes page-level visual descriptions and embeddings into `pgvector`.
* **PostgreSQL (`postgres` private node):** PostgreSQL 16 engine configured with `pgvector` and `Apache AGE` extensions.
* **Amazon EFS:** Shared persistent storage mounted across nodes at `/mnt/efs` for `/books`, `/screenshots`, and `/indexes`.

---

## Deployment Execution

### Step 1: Configure Terraform Environment Variables & Provision AWS Infrastructure (5–8 min)

Instead of passing secrets directly on the command line, configure your Terraform variables using the provided `.env.example` template (`TF_VAR_*` environment variables are automatically read by Terraform).

1. **Create and populate your `.env` file:**
   ```bash
   cd terraform
   cp .env.example .env
   ```
   Open `terraform/.env` in your editor and replace the placeholder values with your AWS credentials, EC2 key pair name, private key path, and PostgreSQL password:
   ```bash
   export TF_VAR_aws_access_key="YOUR_AWS_ACCESS_KEY"
   export TF_VAR_aws_secret_key="YOUR_AWS_SECRET_KEY"
   export TF_VAR_key_pair_name="YOUR_EC2_KEYPAIR_NAME"
   export TF_VAR_ssh_private_key_path="~/.ssh/id_rsa"
   export TF_VAR_db_password="StrongPostgresPassword2026"
   ```

2. **Load the environment variables into your terminal session:**
   ```bash
   set -a
   source .env
   set +a
   ```

3. **Initialize and apply Terraform:**
   ```bash
   terraform init
   terraform apply
   ```

> **Verification:** `terraform apply` outputs `chainlit_url` and automatically generates `../ansible/inventory.ini` with your public and private EC2 IP addresses.

---

### Step 2: Verify AWS Bedrock Nova Pro Model Access (1 min)

Confirm that **Amazon Nova Pro** (`us.amazon.nova-pro-v1:0`) is enabled in your AWS account:

1. Open the **AWS Console** and switch the region to **US East (N. Virginia) `us-east-1`**.
2. Navigate to **Amazon Bedrock → Model access**.
3. Verify that **Amazon Nova Pro** is enabled.

> **Verification:** Model status displays **Access granted** in `us-east-1`.

---

### Step 3: Deploy Containers & Initialize PostgreSQL via Ansible (10–15 min)

Run the Ansible playbook using the Terraform-generated inventory to mount Amazon EFS, build all Docker images, initialize the PostgreSQL `pgvector` + `Apache AGE` database schemas, and start all services:

```bash
cd ../ansible
ansible-galaxy collection install community.docker ansible.posix
ansible-playbook -i inventory.ini site.yml
```

> **Verification:** Running `docker ps` on each respective host shows `bookstore-postgres`, `bookstore-lightrag`, `bookstore-pixelrag`, and `bookstore-chainlit` running with status `Up`.

---

### Step 4: Upload PDF Ebooks & Run Indexing (Varies by book count)

You can index PDF ebooks either directly through the **Chainlit Web UI** or via the **CLI batch script**:

#### Option A: Upload Directly in the Chainlit UI (Recommended)
1. Open the `chainlit_url` output from Step 1 in your browser and sign in.
2. Click the **paperclip attachment icon** in the chat bar or click **Upload & Index PDF Ebooks**.
3. Select up to 5 PDF files (max 250 MB each). Chainlit copies them to `/mnt/efs/books/`, triggers PixelRAG and LightRAG indexing in parallel, and automatically refreshes **Chat Settings**.

#### Option B: Batch Upload via EFS & CLI Script
1. Copy your PDF files into `/mnt/efs/books/` on the Chainlit bastion host.
2. Update `LIGHTRAG_URL` and `PIXELRAG_URL` in `scripts/ingest_ebooks.py` to match the private IPs in `ansible/inventory.ini`, then run:
   ```bash
   python3 scripts/ingest_ebooks.py
   ```

> **Verification:** Querying `SELECT book_id, title, pixelrag_status FROM public.ebooks;` in PostgreSQL returns `ready`, and opening `chainlit_url` displays your indexed ebooks inside **Chat Settings**.