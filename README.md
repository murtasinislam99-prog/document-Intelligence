# AI-Powered Document Intelligence System

## Setup
Needs Python 3.12 and Tesseract.

    pip install -r requirements.txt
    export API_KEY=change-me                # protects the API
    export ANTHROPIC_API_KEY=...            # optional; without it, rule-based extraction
    uvicorn app.main:app                    # UI http://localhost:8000, API docs /docs
    python -m pytest
    python evaluate.py


## Architecture
```mermaid
flowchart LR
  UI[React UI] --> API[FastAPI]
  API --> FS[(File store)]
  API --> DB[(SQLite)]
  DB --> W[Background worker]
  W --> T[PDF text / Tesseract OCR / pandas]
  T --> X[LLM or rule extraction]
  X --> V[Validation and cross-check]
  V --> DB
```

## Database schema
```mermaid
erDiagram
  documents ||--o{ history : has
  documents { int id PK
    text filename
    text path
    text status
    text text
    json result
    json errors
    text method
    real seconds
    bool needs_review
    text created_at }
  history { int id PK
    int document_id FK
    text event
    text detail
    text at }
```

## API
POST /api/documents (upload) · GET /api/documents (status, search, mode, review) · GET /api/documents/{id} ·
PATCH /api/documents/{id} (corrections) · POST /api/documents/{id}/reprocess. Header: X-API-Key.

## Design decisions
- Python end to end: OCR and data libraries live there. React is loaded from a CDN, so there is no build step.
- SQLite and a database-backed queue keep setup to one process. Queued jobs survive restarts.
- Missing values stay null. Invalid or inconsistent records are flagged for review.
- Cross-verification: documents sharing invoice number and supplier (for example PDF and Excel) are compared on total.

## Known limitations
- "Similar text" search is character n-gram TF-IDF. It tolerates typos but is NOT true semantic search; use embeddings with a vector database.
- One worker, search computed in memory: not suited to thousands of documents a day. Next step: PostgreSQL + pgvector, Redis queue, several workers.
- One invoice per file. Column-style tables (one invoice per row) are not mapped by the rule extractor.
- OCR is English only, with basic image cleanup (no deskew or denoise).
- A shared API key is basic security: no users, roles, TLS, rate limits or malware scanning. Upload size is checked after the request is received.
- With the LLM enabled, document text is sent to an external provider.
- LLM extraction and the browser UI have no automated tests.

## AI-assisted development disclosure
The code, tests, synthetic evaluation and documentation were generated with Claude (Anthropic) from the assignment PDF.
Development prompt: the assignment PDF and recruiter email, with "give me ready all the necessary files to submit".
The runtime extraction prompt is `PROMPT` in `app/pipeline.py`.
