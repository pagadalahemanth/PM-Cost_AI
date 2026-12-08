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

## Planned capabilities

- **Cost Variance & Lineage Copilot:** explain changes using retrieved
  calculation facts and traceable cost drivers.
- **Supplier quotation ingestion:** extract and match quotation details, with
  uncertain matches flagged for human review.
- **Formula and policy RAG:** retrieve relevant synthetic policies and
  formulas, and support what-if exploration.

These AI capabilities are future work. The deterministic calculation engine
and synthetic relational costing workflow are implemented; future AI will
explain retrieved calculation facts rather than replace the calculations.

## Planned architecture and technology

- Python 3.12+ with a standard `src/` package layout
- pytest for automated tests
- A planned API layer, application services, domain rules, repositories, and
  AI components
- PostgreSQL 16 with pgvector 0.8.7 for relational storage and future vector
  search

The intended flow is for an API to validate a request, application services
to coordinate work, repositories to retrieve data, domain logic to apply
business rules, and the AI layer to explain verified results.

## Project layout

- `src/pkg_cost_ai/`: application package
  - `api/`: future API endpoints
  - `domain/`: business entities and core rules
  - `services/`: application workflows
  - `repositories/`: data access
  - `ai/`: future LLM, tools, and retrieval components
  - `core/`: shared configuration and infrastructure
- `tests/`: automated tests
- `data/synthetic/`: fictional datasets only
- `docs/architecture/` and `docs/decisions/`: architecture notes and decisions
- `infra/postgres/init/`: PostgreSQL initialization scripts
- `compose.yaml`: local PostgreSQL and pgvector service
- `scripts/`: local helper scripts

## Database foundation

PostgreSQL stores structured records and supports SQL queries. pgvector is a
PostgreSQL extension that adds vector storage and similarity search, allowing
the future application to keep structured data and embeddings in one database.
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
structures, packaging mappings, and immutable cost calculations.

Costing uses pure Python `Decimal` calculations with six-place
`ROUND_HALF_UP` rounding. Repositories load effective-dated inputs and persist
immutable calculation snapshots; the synthetic dataset can be created with
`python scripts/seed_synthetic_data.py`.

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
SELECT extname, extversion FROM pg_extension WHERE extname = 'vector';
```

To stop the service while preserving database data, run `docker compose down`.
Avoid `docker compose down -v` unless you intentionally want to delete the
database volume.

For a new local checkout, initialize Git with:

```powershell
git init -b main
git status
```

No LLM credentials or external application services are required for this
foundation.
