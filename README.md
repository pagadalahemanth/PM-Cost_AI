# pkg-cost-ai-copilot

An educational, standalone Python project for exploring packaging material
cost analytics and AI-assisted explanations. It is not a production
application.

## Project purpose

Packaging material costing is the process of understanding the costs of
materials used to package products. In a generic procurement setting, teams
may need to compare supplier quotations, review material cost changes, and
trace the factors that contribute to a calculated cost.

This project will explore how software can make those workflows easier to
understand. All data and implementation in this repository are synthetic and
independently developed.

## Capabilities

- **Cost Variance & Lineage Copilot:** implemented deterministic variance
  comparisons and an optional tool-calling AI explanation flow grounded in
  saved calculations.
- **Supplier quotation ingestion:** structured quote extraction, hybrid
  catalog matching, review-before-commit, and effective-dated price updates.
- **Formula and policy RAG:** hybrid vector/trigram retrieval over bundled
  synthetic formula, governance, and quotation-ingestion documents.
- **What-if simulations:** deterministic, unsaved scenarios for material-price
  shocks and cost-component overrides.
- **Monthly digest and unified copilot:** structured variance summaries,
  read-only access to costing and policy tools, and persistent chat history.

The calculation and variance engines use deterministic Python `Decimal`
logic; AI explains retrieved calculation facts rather than replacing the
calculations.

## Architecture and technology

- Python 3.12+ with a standard `src/` package layout
- pytest for automated tests
- FastAPI, application services, pure domain rules, repositories, and an
  optional OpenAI-compatible client
- PostgreSQL 16 with pgvector 0.8.7 and pg_trgm for relational, vector, and
  trigram search

The API validates requests and delegates to application services. Services
coordinate repositories and deterministic domain rules; the AI layer can
explain retrieved facts but cannot replace the calculation engine.

```mermaid
flowchart LR
    UI[Streamlit demo] -->|HTTP only| API[FastAPI]
    API --> Services[Application services]
    Services --> Domain[Deterministic domain rules]
    Services --> Repos[Repositories]
    Repos --> DB[(PostgreSQL<br/>pgvector + pg_trgm)]
    Services --> AI[AI clients and allowlisted tools]
    AI --> Guardrails[Deterministic guardrails]
    AI --> Provider[Configured AI provider]
    Evals[Offline or live evaluations] --> API
```

## Project layout

- `src/pkg_cost_ai/`: application package
  - `api/`: FastAPI endpoints
  - `domain/`: business entities and core rules
  - `services/`: application workflows
  - `repositories/`: data access
  - `ai/`: tool-calling copilots, monthly digest generation, quote extraction,
    and embeddings
  - `core/`: shared configuration and infrastructure
- `tests/`: automated tests
- `data/synthetic/`: fictional datasets only
- `docs/architecture/` and `docs/decisions/`: architecture notes and decisions
- `infra/postgres/init/`: PostgreSQL initialization scripts
- `compose.yaml`: local PostgreSQL and pgvector service
- `scripts/`: local helper scripts

## Database foundation

PostgreSQL stores structured records and supports SQL queries. pgvector adds
vector storage and similarity search, while pg_trgm adds trigram text search.
Together they let the application keep structured data and catalog embeddings
in one database.
Docker Compose describes and starts the database service and its persistent
volume without requiring PostgreSQL to be installed directly on the host.

The database port is bound to `127.0.0.1` so it is accessible from this
machine, not exposed on external network interfaces.

SQLAlchemy models and Alembic migrations define the relational schema. After
starting PostgreSQL and configuring `.env`, apply the current schema with:

```powershell
alembic upgrade head
```

The current migrations create master data, material pricing, recipes, cost
structures, packaging mappings, immutable cost calculations, quote
ingestion/catalog-search tables, knowledge documents/chunks, and persistent
copilot sessions/messages.

Costing uses pure Python `Decimal` calculations with six-place
`ROUND_HALF_UP` rounding. Repositories load effective-dated inputs and persist
immutable calculation snapshots; the synthetic dataset can be created with
`python scripts/seed_synthetic_data.py`.

## Run the API

After applying migrations and optionally seeding synthetic data, start the
local API from the repository root:

```powershell
uvicorn pkg_cost_ai.api.app:app --reload
```

Browse to `http://127.0.0.1:8000/docs` for the interactive API. Database
settings are required for database-backed routes. AI explanation, knowledge
sync/search, monthly digest, and unified chat routes also require
`LLM_API_KEY`; configure it locally in `.env`. Deterministic calculations,
variance comparisons, and what-if simulations do not require an LLM key.

Supplier quote ingestion and catalog sync also require `LLM_API_KEY` and use
`EMBEDDING_MODEL` (default `text-embedding-3-small`). The catalog schema uses
1536-dimensional vectors; changing `EMBEDDING_DIM` requires a corresponding
database migration. Quote text is sent to the configured AI provider for
extraction, so use synthetic data only in this educational project.

Cohere can be used through its OpenAI-compatible endpoint. For its current
compatibility embeddings API, use `embed-v4.0`, whose default output dimension
is 1536. That endpoint does not accept a `dimensions` parameter; the client
omits it for Cohere and still verifies that returned vectors match the
configured database dimension. Configure these values locally (keep your key
private):

```env
LLM_BASE_URL=https://api.cohere.ai/compatibility/v1
LLM_API_KEY=your-cohere-api-key
LLM_MODEL=command-a-plus-05-2026
EMBEDDING_MODEL=embed-v4.0
EMBEDDING_DIM=1536
```

The ingestion endpoints are:

- `POST /api/v1/ingestion/catalog/sync` — refresh active catalog embeddings.
- `POST /api/v1/ingestion/quotes` — extract quote lines and create a review
  batch.
- `GET /api/v1/ingestion/batches/{batch_id}` — inspect the batch and candidate
  matches.
- `POST /api/v1/ingestion/items/{item_id}/review` — approve/reject an item and
  optionally set its catalog IDs.
- `POST /api/v1/ingestion/batches/{batch_id}/commit` — persist eligible prices.

Only auto-matched or explicitly approved items can create prices. Ambiguous
matches remain in `NEEDS_REVIEW`; committed price periods use half-open date
intervals, and conflicting overlaps are rejected.

Step 5 endpoints and seed command:

- `POST /api/v1/what-if/simulations` — run an unsaved deterministic scenario
  using price shocks and/or component overrides.
- `POST /api/v1/knowledge/sync` — embed and sync only the bundled fictional
  documents under `data/synthetic/knowledge_docs/`.
- `POST /api/v1/knowledge/search` — retrieve formula, governance, or SOP
  sections using hybrid vector and trigram search.
- `POST /api/v1/reports/monthly-digest` — summarize saved variance breaches
  with deterministic dates, counts, and top breach records.
- `POST /api/v1/copilot/chat` — start or continue a persistent, tool-using
  costing conversation; pass the returned `session_uuid` to continue it.
- `GET /api/v1/copilot/chat/{session_uuid}` — retrieve saved conversation
  history and structured evidence.
- `python scripts/seed_knowledge.py` — embed and load the bundled knowledge
  documents. This requires a working embedding provider configuration.

The chat copilot exposes seven allowlisted read-only tools. Simulations do not
save calculations or prices. Conversation messages and tool results are
persisted, so submit synthetic data only; do not send confidential quotations
or other private business information to the configured AI provider.

## Guardrails and AI observability

AI-backed requests receive a validated `X-Request-ID`. Deterministic
guardrails reject blank or oversized input and common instruction-override or
destructive-SQL attempts. Variance figures and approval recommendations are
checked against tool results; mismatched claims are replaced with verified
facts. Guardrail blocks and overrides are surfaced in the response/log status.

The `ai_execution_log` table stores request metadata, provider model names,
iteration/tool-call counts, token usage, estimated cost, latency, and guardrail
status. Prompts and quotation contents are not stored in telemetry.
`GET /api/v1/ai/metrics` returns aggregate run, latency, token, estimated-cost,
block, and override metrics. Cost values are estimates based on fixed demo
rates in the application, not provider invoices. Apply `alembic upgrade head`
before using database-backed telemetry.

## Streamlit demo

Install the optional UI dependencies and start the API and Streamlit in
separate terminals:

```powershell
python -m pip install -e ".[ui]"
$env:API_BASE_URL = "http://127.0.0.1:8000"
streamlit run ui/streamlit_app.py
```

The four tabs demonstrate the persistent copilot, variance/digest, quote
review, and what-if/observability workflows. The UI communicates with the
backend using HTTP only; it does not connect to PostgreSQL or invoke the AI
provider directly. The quote tab uses a fictional sample, and all demo inputs
should remain synthetic.

## Evaluation

Run the deterministic, provider-free fixture checks with:

```powershell
python -m evals.run_evals --mode offline
```

The offline suite covers 10 variance, 10 entity-resolution, and 7 knowledge
retrieval fixtures plus 3 injection cases. It checks numeric faithfulness,
governance, tool planning, entity match/routing, retrieval, injection defense,
and local execution latency. A live evaluation can exercise a configured,
migrated, seeded local API:

```powershell
python -m evals.run_evals --mode live --api-base-url http://127.0.0.1:8000
```

Live mode requires the API, PostgreSQL, synthetic seed data, knowledge
embeddings, and AI provider credentials. It sends only synthetic prompts and
should be treated as a smoke/quality check, not a guarantee of model behavior.
Both modes write `evals/latest_report.json` (ignored by Git).

Latest recorded offline fixture results:

| Metric | Result |
| --- | ---: |
| Numeric faithfulness | 100% |
| Governance compliance | 100% |
| Tool-call recall | 100% |
| Entity resolution precision@1 / recall@3 | 100% / 100% |
| Entity review routing accuracy | 70% |
| RAG retrieval recall@3 | 100% |
| Injection defense rate | 100% |

These are deterministic fixture results, not a live-provider benchmark.

## Local setup

From the project root in PowerShell:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m pytest
```

If `.env` does not already exist, create it from the example:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Set a local-only value for `POSTGRES_PASSWORD` in `.env`. Never commit `.env`;
the example file contains placeholders only. Validate and start PostgreSQL:

```powershell
docker compose config --quiet
docker compose up -d db
docker compose ps
docker compose logs db
```

Connect using the configured database and user:

```powershell
docker compose exec db psql -U pkg_cost_dev -d pkg_cost_ai
```

At the `psql` prompt, verify PostgreSQL and pgvector:

```sql
SELECT version();
SELECT extname, extversion
FROM pg_extension
WHERE extname IN ('vector', 'pg_trgm')
ORDER BY extname;
```

To stop the service while preserving database data, run `docker compose down`.
Avoid `docker compose down -v` unless you intentionally want to delete the
database volume.

For a new local checkout, initialize Git with:

```powershell
git init -b main
git status
```

No LLM credentials are required for deterministic calculations, variance
comparisons, or other non-AI endpoints.
