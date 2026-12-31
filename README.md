# DocVerify AI

DocVerify helps an independent reviewer check uploaded documents. It extracts PDF text or uses OCR, classifies the document, extracts fields with page quotes, and retrieves versioned knowledge passages from pgvector. The reviewer dashboard shows the AI findings alongside the evidence used for each check. A reviewer records the final decision separately.

## Run locally on Windows

I use PowerShell, Git, and Docker Desktop with Linux containers. Python, PostgreSQL, Tesseract, and Ollama run inside the containers. VS Code is optional for running the application.

### 1. Clone the repository

For a fresh copy, run these commands from the directory where you want the project.

```powershell
git clone https://github.com/rohit-rayavarapu/docverify.git
Set-Location .\docverify
```

For an existing checkout, open PowerShell in the folder containing `compose.yaml`. Run the remaining commands there.

### 2. Create the local configuration

On a fresh installation I generate a local database password. This command preserves an existing `.env` file. Keep the file private and retain it between restarts.

```powershell
if (-not (Test-Path -LiteralPath .\.env)) {
    $dbPassword = [Guid]::NewGuid().ToString('N')
    Set-Content -LiteralPath .\.env -Encoding ascii -Value "POSTGRES_PASSWORD=$dbPassword"
}
```

If you supply your own `.env`, it must define `POSTGRES_PASSWORD`. The app database and vector database use this setting. The default chat model is `qwen2.5:3b`.

### 3. Start the services

Start Docker Desktop and wait for its engine to be ready. Then run:

```powershell
docker compose config --services
docker compose up -d --build --wait
docker compose ps
```

The service list should include `frontend`, `backend`, `ai-service`, `db`, `vector-db`, and `ollama`. On the first start with empty database volumes, PostgreSQL runs the application migrations from `backend/db/migrations` and the vector database runs the SQL files in `backend/db/vector`. These initialization scripts run when their respective database volumes are first initialized.

### 4. Download the models and build the knowledge index

The first download requires internet access. I use Qwen for the chat tasks and Nomic for embeddings. Wait for each download to finish before indexing.

```powershell
docker compose exec -T ollama ollama pull qwen2.5:3b
docker compose exec -T ollama ollama pull nomic-embed-text:latest
docker compose exec -T ollama ollama list
docker compose exec -T ai-service python /app/index_knowledge.py
```

Check what was stored:

```powershell
'SELECT count(DISTINCT source_id) AS sources, count(*) AS chunks, vector_dims(embedding) AS dimensions FROM public.knowledge_chunks GROUP BY vector_dims(embedding);' | docker compose exec -T vector-db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

For the Phase 3 demo, expect six sources and 768-dimensional embeddings. The sources cover category rules, transcript completeness, institution recognition, grade conversion, English requirements, and a fictional revoked credential. Run the indexer again after changing the knowledge files and rebuilding the AI service.

### 5. Create separate applicant and reviewer accounts

Open the frontend:

```powershell
Start-Process 'http://127.0.0.1:8080'
```

1. Use the registration form to create `applicant.demo@example.com` with a password of your choice. Log out if signed in.
2. Register `reviewer.demo@example.com` with a separate password. Log out before changing its role.
3. On a fresh local demo database, I assign the reviewer role with this command. Run it from the project directory after registration.

```powershell
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U docverify -d docverify -c "UPDATE users SET role = 'Reviewer' WHERE lower(email) = 'reviewer.demo@example.com' AND role = 'Applicant' RETURNING email, role;"
```

The first run should return the email and `Reviewer`. If it returns zero rows, check the registered email and current role:

```powershell
docker compose exec -T db psql -U docverify -d docverify -c "SELECT email, role FROM users WHERE lower(email) = 'reviewer.demo@example.com';"
```

On an installation that already has an administrator, the administrator can assign the reviewer role from the user list. For the walkthrough, keep the applicant and reviewer as separate accounts so the reviewer can access the applicant's submission.

### 6. Upload a test PDF

In Notepad, paste the following fictional transcript. Choose **File → Print → Microsoft Print to PDF** and save it as `demo-transcript.pdf`.

```text
Transcript
Applicant: Jordan Example
Institution: Northbridge Demo College
Final grade: 87/100
```

Sign in as the applicant. Enter an application title such as **Phase 3 demo**, select **Academic transcript (grades)**, choose the PDF, and click **Upload files**. Confirm that the file appears as **Pending**, then log out. For a second upload test, change the sample content before printing another PDF because duplicate file content is detected.

### 7. Generate and read a verification report

Sign in as the reviewer. In **Pending reviews**, find `demo-transcript.pdf` and select **View report → Generate report**. The first request runs extraction, classification, field extraction, verification, and report generation. Allow time for the local models to respond.

For this sample, check the following:

- The category and completeness findings cite page 1. The institution check cites the Northbridge demo registry.
- The demo grade table converts `87/100` to `B`. Open the grade finding to inspect its document quote and versioned rule citation.
- The backend reads the English requirement from the application record. For this walkthrough, leave the requirement unset. The English check then shows **Needs Review**. When English is required, DocVerify compares the cited IELTS Academic overall band with the minimum in the retrieved policy. With the four other applicable checks fully cited, the expected evidence coverage is **80% (4/5)**. The demo revocation check does not apply to this transcript.
- Close and reopen the report. The saved report should have the same generation timestamp. Technical details identify the configured model and report prompt version.

Evidence coverage is the percentage of applicable checks with both document evidence and a knowledge citation. The report's overall status can be **Verified**, **Needs Review**, or **Rejected**. Its status and coverage support the human decision. Generating the report leaves the reviewer's **Approve** and **Reject** actions available.

The demo revocation check recommends **Rejected** for a cited exact match to the fictional issuer and revoked credential number in record `DV-REV-001`. A category mismatch by itself goes to **Needs Review**.

### 8. Stop and restart

I stop the project with:

```powershell
docker compose down
```

The named volumes retain accounts, uploads, reports, vectors, and downloaded models. To resume, run:

```powershell
docker compose up -d --wait
Start-Process 'http://127.0.0.1:8080'
```

## Diagnostics

- **Docker cannot connect to its engine:** Start Docker Desktop and wait for it to be ready.
- **Compose cannot find its configuration:** Run the commands in the directory containing `compose.yaml` and `compose.override.yaml`.
- **Report generation fails:** Check the service status, model list, and logs with the commands below. If the vector table is empty, run the indexer in step 4.
- **The reviewer queue is empty:** Check that the upload is pending and that a separate applicant account submitted it.

```powershell
docker compose ps -a
docker compose exec -T ollama ollama list
docker compose logs --tail 50 backend ai-service ollama
```

For API testing, open the backend's Swagger UI:

```powershell
Start-Process 'http://127.0.0.1:8001/docs'
```

After authenticating as an independent reviewer, use `POST /api/reviewer/documents/{document_id}/report` to generate or reuse the report and `GET` on the same path to read it. An eligible document with no saved report returns `null` on GET. Use the ID assigned to your own test upload.

## System architecture

Applicants upload documents through the frontend. Reviewers use the same frontend to inspect the AI report and record their decision.

```mermaid
flowchart TD
    U["Applicant or reviewer"] --> F["Frontend"]
    F --> B["Backend API"]
    B --> D["PostgreSQL application database"]
    B --> A["AI service"]
    A --> O["Ollama models"]
    A --> V["PostgreSQL vector database"]
```

## Entity-relationship diagram

Each edge is labeled with the referencing column in the application database. The separate vector database stores knowledge passages and their embeddings.

```mermaid
erDiagram
    document_extractions ||--o| document_classifications : "document_id"
    document_extractions ||--o| document_fields : "document_id"
    documents ||--o| document_extractions : "document_id"
    documents ||--o| document_verification_reports : "document_id"
    users ||--o{ applications : "applicant_id"
    applications ||--o{ documents : "application_id, applicant_id"
    users ||--o{ documents : "applicant_id"
    users |o--o{ documents : "reviewed_by"
    users ||--o{ login_sessions : "user_id"
```

## RAG and AI architecture

The indexer embeds versioned knowledge passages. During verification, retrieved passages supply the policy evidence and saved document pages supply the page evidence.

```mermaid
flowchart TD
    K["Versioned knowledge files"] --> I["Chunk and embed passages"]
    I --> V["pgvector knowledge index"]
    Q["Verification query"] --> R["Retrieve relevant passages"]
    V --> R
    P["PDF text or OCR pages"] --> E["Classify and extract cited fields"]
    E --> C["Run verification checks"]
    R --> C
    C --> S["Validate citations and save report"]
    S --> H["Human review"]
```

[Phase 3 RAG architecture PDF](docs/phase3/DocVerify-Phase3-RAG.pdf)

## CI/CD and local deployment

GitHub Actions runs the project CI checks, the IELTS regression tests and the Chromium applicant-upload-to-reviewer-report test. The regression tests cover an overall band at the policy minimum, a below-minimum score and a conflicting issuer score. Open the Actions tab for the result on the commit being deployed.

For local deployment, update the checkout to the intended merged revision and run `docker compose up -d --build --wait` from the repository root. Check the services with `docker compose ps`, then open the frontend and generate a sample report. The setup instructions cover database initialization, model downloads and knowledge indexing for a fresh installation.


## Project documentation

- [Phase 3 RAG architecture](docs/phase3/DocVerify-Phase3-RAG.pdf)
- [Phase 4 evaluation and testing report](docs/phase4/DocVerify-Phase-4-Evaluation-and-Testing-Report.pdf)
- [API documentation](docs/phase5/API.md)
- [OpenAPI specification](docs/phase5/openapi.json)

## Recorded presentation

[Watch the DocVerify AI presentation and live demo on Google Drive](https://drive.google.com/file/d/1La7Woya96t5JJsuCrD839nFVx2uBFjTQ/view?usp=drive_link)
