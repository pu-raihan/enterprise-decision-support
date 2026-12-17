# Enterprise Decision Support System

A Windows-native enterprise decision support system for structured, evidence-aware, and human-controlled strategic decision-making.

## Purpose

The project supports a workflow for interpreting organisational context, analysing evidence, identifying and assessing risks, evaluating strategic alternatives, and preparing recommendations. It is designed to preserve evidence provenance and to keep important decisions under human review.

## Technology Direction

- Python 3.13
- FastAPI backend
- LangGraph orchestration
- Vue 3 with TypeScript frontend
- SQLAlchemy 2.x and Alembic; PostgreSQL is the intended production database
- Native Windows development; Docker is not required

## Repository Layout

- `backend/` — FastAPI application and backend tests
- `simulated-erp/` — simulated enterprise data sources and integration tests
- `frontend/` — Vue 3 and TypeScript application
- `evaluation/` — scenarios, baselines, metrics and results
- `docs/` — architecture and project documentation

Domain models, application services, orchestration and optional SQL aggregate persistence are implemented. The API, frontend and external integrations remain planned.

## High-Level Architecture

The planned Vue frontend and FastAPI backend will expose the implemented LangGraph orchestration and deterministic decision-support functions. The optional SQL repository persists complete validated decision aggregates; graph checkpoints are still in memory.

## Database configuration and migrations

Install the project and test dependencies in a Python 3.13-compatible environment with `python -m pip install -e ".[test]"`. Configure a PostgreSQL database separately; copy the placeholders in `.env.example` into your environment or secret manager. The application does not load `.env` automatically. In PowerShell, set `DATABASE_URL` in the current process to your configured `postgresql+psycopg://` URL, URL-encoding special characters in credentials. No credential or URL is hardcoded in the application.

Run migrations from the repository root:

```powershell
python -m alembic upgrade head
python -m alembic current
# Destructive: removes the initial table and all its data
python -m alembic downgrade base
```

Create the repository explicitly; existing services default to in-memory storage if it is not injected:

```python
from backend.application.application_facade import ApplicationFacade
from backend.application.decision_request_service import DecisionRequestService
from backend.persistence import (
	SQLAlchemyDecisionRequestRepository,
	create_database_engine,
	create_session_factory,
	validate_database_connection,
)

engine = create_database_engine()  # Reads DATABASE_URL; does not create tables.
validate_database_connection(engine)
repository = SQLAlchemyDecisionRequestRepository(create_session_factory(engine))
facade = ApplicationFacade(decision_request_service=DecisionRequestService(repository=repository))
# Dispose the engine when the application shuts down.
```

Automated persistence tests use temporary SQLite files and require no PostgreSQL server or Docker. PostgreSQL deployment is supported by configuration and the migration, but has not been verified against a live server in these tests. Aggregate snapshots are not an append-only audit log; graph checkpoints are not persisted. See `docs/architecture.md` for transaction and concurrency limitations.

## Controlled local evidence ingestion

M4.2 provides an explicit source-adapter contract and a bounded local adapter for `.txt`, `.md`, `.json` and `.csv` items. Configure a permitted root and pass relative item references explicitly; the adapter does not scan directories, follow symlinks or remote links, execute content, or interpret embedded instructions. Provide source attribution, evidence type and authorization metadata explicitly. A configured source is not automatically authorized; existing `EvidenceRecord` validation still rejects unsupported authorizations or provenance.

`EvidenceIngestionService` adds new evidence through the validated request aggregate and the injected in-memory or SQLAlchemy repository. Stable request/source/item IDs make identical re-ingestion return a duplicate; changed content for the same source identity is rejected. Errors do not expose source file content. Only the local fixture/development adapter is implemented; no ERP, CRM, cloud, regulatory website or other remote source integration is included.

Run the isolated, synthetic M4.2 tests with `python -m pytest backend/tests/application/test_evidence_ingestion_m42.py -q`. Run all backend tests with `python -m pytest backend -q`. These tests use no external network, credentials, Docker or live PostgreSQL server.

## Planned Milestones

- **M0 — Foundation:** repository structure, source-control configuration and architecture documentation.
- **M1 — Backend and orchestration foundation:** FastAPI structure, LangGraph workflow design and deterministic tool boundaries.
- **M2 — Evidence and ERP simulation:** authorised source integration, provenance and simulated enterprise data.
- **M3 — Risk and MCDA workflow:** structured risks and alternatives, human-reviewed criteria, weights and scores.
- **M4 — Audit and human governance:** intermediate-output recording, approval events and stopping controls.
- **M5 — Evaluation:** common scenarios, baseline comparison and requirement-oriented measures.
- **M6 — Integrated decision review:** end-to-end frontend, backend and workflow validation.

See `docs/architecture.md` for the R1–R8 requirement mapping.
