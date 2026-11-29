# Enterprise Decision Support System

A Windows-native enterprise decision support system for structured, evidence-aware, and human-controlled strategic decision-making.

## Purpose

The project supports a workflow for interpreting organisational context, analysing evidence, identifying and assessing risks, evaluating strategic alternatives, and preparing recommendations. It is designed to preserve evidence provenance and to keep important decisions under human review.

## Technology Direction

- Python 3.13
- FastAPI backend
- LangGraph orchestration
- Vue 3 with TypeScript frontend
- PostgreSQL for planned persistence (not implemented in M0)
- Native Windows development (no Docker in M0 or the planned foundation)

## Repository Layout

- `backend/` — FastAPI application and backend tests
- `simulated-erp/` — simulated enterprise data sources and integration tests
- `frontend/` — Vue 3 and TypeScript application
- `evaluation/` — scenarios, baselines, metrics and results
- `docs/` — architecture and project documentation

No application code, API endpoints, agents, or database models are implemented in M0.

## High-Level Architecture

The Vue frontend will present decision context and human checkpoints. The FastAPI backend will expose application workflows and coordinate LangGraph orchestration. LangGraph will organise specialised agent roles and governed tool use, while deterministic functions will handle calculations and formal checks. The simulated ERP will provide controlled test evidence. PostgreSQL is planned for later persistence of evidence, intermediate outputs, decisions and audit events.

## Planned Milestones

- **M0 — Foundation:** repository structure, source-control configuration and architecture documentation.
- **M1 — Backend and orchestration foundation:** FastAPI structure, LangGraph workflow design and deterministic tool boundaries.
- **M2 — Evidence and ERP simulation:** authorised source integration, provenance and simulated enterprise data.
- **M3 — Risk and MCDA workflow:** structured risks and alternatives, human-reviewed criteria, weights and scores.
- **M4 — Audit and human governance:** intermediate-output recording, approval events and stopping controls.
- **M5 — Evaluation:** common scenarios, baseline comparison and requirement-oriented measures.
- **M6 — Integrated decision review:** end-to-end frontend, backend and workflow validation.

See `docs/architecture.md` for the R1–R8 requirement mapping.
