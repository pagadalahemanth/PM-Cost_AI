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

These are future capabilities; this initial foundation does not implement
them. Cost calculations will be deterministic Python logic, data retrieval
will provide verified facts, and AI will be used to explain those facts rather
than replace the calculations.

## Planned architecture and technology

- Python 3.12+ with a standard `src/` package layout
- pytest for automated tests
- A planned API layer, application services, domain rules, repositories, and
  AI components
- PostgreSQL with pgvector is a planned database foundation for a later step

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
- `scripts/`: local helper scripts

## Local setup

From the project root in PowerShell:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m pytest
```

For a new local checkout, initialize Git with:

```powershell
git init -b main
git status
```

No database, LLM credentials, or external service is required for this
foundation.
