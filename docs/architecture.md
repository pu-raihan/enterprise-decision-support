# High-Level Architecture

## Status

Milestone M0 establishes the repository foundation and architecture boundary only. It does not implement application code, agents, API endpoints, database models or a database.

PostgreSQL is planned for persistence but is **not implemented in M0**. Docker is not part of the native Windows development approach and is **not implemented in M0**.

## Architectural Context

The target system separates presentation, application coordination, workflow orchestration, deterministic capabilities and controlled evidence sources:

```text
Vue 3 / TypeScript frontend
        |
        | browser/API boundary
        v
FastAPI backend
        |
        v
LangGraph workflow orchestration
        |
        +-- specialised agent roles
        +-- authorised tool boundaries
        +-- deterministic calculation/check functions
        |
        v
Simulated ERP and later authorised enterprise sources

PostgreSQL (planned) <- evidence, intermediate outputs,
                        audit events and approvals
```

### Planned Components

- **Frontend:** Vue 3 and TypeScript presentation and human-review interface.
- **Backend:** FastAPI application boundary, request handling and workflow coordination.
- **Orchestration:** LangGraph stateful workflow with limited, specialised roles and explicit stopping conditions.
- **Deterministic capabilities:** specialised tools or deterministic functions for calculations and formal checks.
- **Evidence sources:** authorised sources such as a simulated ERP in M0 planning, with provenance retained as data is interpreted.
- **Persistence:** PostgreSQL is planned for later storage of evidence, intermediate outputs, tool calls, audit events and approvals. It is not configured or implemented in M0.
- **Runtime platform:** native Windows development using Python 3.13 and the Node.js ecosystem for the Vue/Vite frontend. Docker is not used.

## Data and Decision Boundaries

The architecture will distinguish:

1. **Retrieved facts:** values obtained from authorised sources.
2. **Calculated values:** results produced by deterministic tools or functions.
3. **Assumptions:** explicitly stated premises or unresolved inputs.
4. **Generated interpretations:** agent-generated analysis that is not itself a retrieved or calculated fact.

Source identity and provenance will remain associated with evidence. Material generated interpretations and assumptions will require the human checkpoints specified below.

## R1–R8 Requirement Mapping

### R1 — Structured decision workflow

**Requirement:** A structured workflow shall cover context interpretation, evidence analysis, risk identification and assessment, strategic-alternative evaluation, and recommendation preparation.

**Planned architecture mapping:** FastAPI will coordinate a LangGraph workflow whose stages correspond to these activities. The frontend will present stage outputs and allow human review where required.

**M0 status:** Planned; not implemented.

### R2 — Authorised evidence and provenance

**Requirement:** The system shall use authorised information sources and preserve evidence provenance; retrieved facts, calculated values, assumptions and generated interpretations shall be distinguished.

**Planned architecture mapping:** Source adapters and the simulated ERP will provide controlled evidence. Provenance metadata and typed evidence classes will identify source-derived facts, calculation outputs, assumptions and interpretations. Planned PostgreSQL persistence will retain the relationships between them.

**M0 status:** Planned; not implemented.

### R3 — Defined risk and alternative structures

**Requirement:** Risks and strategic alternatives shall use defined structures. Agents may propose MCDA criteria, weights and scores, but human review and approval are required before formal ranking.

**Planned architecture mapping:** LangGraph agent roles will produce structured risk and alternative outputs. Deterministic MCDA support may calculate formal rankings only after the frontend presents proposed criteria, weights and scores for explicit human approval.

**M0 status:** Planned; not implemented.

### R4 — Deterministic calculations and formal checks

**Requirement:** Specialised tools or deterministic functions shall be used for calculations and formal checks where appropriate.

**Planned architecture mapping:** Narrow, auditable calculation and validation tools will be separated from language-model interpretation. LangGraph nodes will invoke these capabilities through explicit tool boundaries rather than performing formal results through unconstrained generation.

**M0 status:** Planned; not implemented.

### R5 — Least-privilege and bounded agent behavior

**Requirement:** Agent roles, tool permissions, task scope and stopping conditions shall be limited.

**Planned architecture mapping:** Each LangGraph agent role will have a defined responsibility, allowed tools and bounded task input/output. FastAPI and workflow configuration will enforce explicit stopping conditions and prevent unapproved scope expansion or tool use.

**M0 status:** Planned; not implemented.

### R6 — Human governance checkpoints

**Requirement:** Human checkpoints shall cover material uncertainties, risk review, MCDA approval and final recommendation review.

**Planned architecture mapping:** LangGraph checkpoints pause the workflow for frontend-mediated human decisions at uncertainty resolution, risk review, criteria/weight/score approval, and final recommendation review. Approval state must be recorded before the workflow proceeds.

**M0 status:** Planned; not implemented.

### R7 — Auditability and intermediate records

**Requirement:** Intermediate outputs, tool calls, evidence, errors and approval events shall be recorded.

**Planned architecture mapping:** The planned audit record will associate workflow state transitions with evidence references, tool invocations and outputs, errors and human approval events. PostgreSQL is the planned persistence mechanism.

**M0 status:** Planned; not implemented.

### R8 — Defined evaluation against a baseline

**Requirement:** Evaluation shall use a defined baseline, common scenarios and measures for efficiency, recommendation quality, risk identification, consistency and constraint adherence.

**Planned architecture mapping:** `evaluation/scenarios/` will hold common scenarios, `evaluation/baseline/` will hold the comparison baseline, `evaluation/metrics/` will define common measures, and `evaluation/results/` will retain comparable outputs and measurements.

**M0 status:** Planned; not implemented.

## Human-Controlled Workflow

The target workflow is:

1. Interpret context and identify authorised evidence.
2. Analyse evidence and distinguish facts, calculations, assumptions and interpretations.
3. Identify and assess risks through a structured representation.
4. Pause for human review of material uncertainties and risks.
5. Propose strategic alternatives and MCDA criteria, weights and scores.
6. Require human approval before formal ranking.
7. Prepare a recommendation with supporting evidence and limitations.
8. Require final human review and approval.

## Implementation Boundaries for M0

M0 includes repository structure, ignore rules and architecture documentation only.

The following are explicitly deferred:

- Application code
- FastAPI API endpoints
- LangGraph agents and workflow nodes
- Database models
- PostgreSQL installation, configuration and implementation
- Docker configuration and containers
- Dependency installation
- Frontend or backend implementation

## M2.1 Application Validation Boundary

M2.1 introduces an application-layer aggregate validation service. The service accepts an immutable `DecisionRequestAggregateInput` containing the complete in-memory collections associated with one `DecisionRequest`, then coordinates the existing deterministic integration validators and returns a single `IntegrationValidationReport`.

This boundary is intentionally narrow:

- Domain schemas remain in `backend/domain/`.
- Integration relationship checks remain in `backend/integration/`.
- `AggregateValidationService` only supplies the aggregate collections to those validators and combines their issues in a fixed execution order.
- No persistence, HTTP API, LangGraph orchestration, LLM calls or external integration are introduced.
- Workflow orchestration may reuse this service later as a deterministic aggregate-checking capability, but it is not itself an orchestration implementation.

## M2.2 Decision Request Application Boundary

M2.2 introduces `DecisionRequestService` as the controlled application interface for creating, retrieving and status-changing `DecisionRequestAggregateInput` instances. The service validates every aggregate before create or replacement, preserves the original aggregate after failures and does not expose repository state directly.

The `InMemoryDecisionRequestRepository` is a technology-neutral, process-local repository keyed by `DecisionRequest.id`. It isolates storage from the application service and deep-copies aggregates on insertion, replacement and retrieval. External persistence remains deferred.

Application exceptions distinguish duplicate IDs, missing requests, aggregate validation failures and invalid status values. Aggregate validation failures retain the original `IntegrationValidationReport`. The domain currently defines the permitted `DecisionStatus` values but no explicit lifecycle transition table, so M2.2 safely permits all enum values and does not invent transition rules.

## M2.3 Decision Workflow Application Boundary

M2.3 adds `DecisionWorkflowService` as the deterministic application boundary for workflow executions associated with a `DecisionRequest`. The service retrieves aggregates through `DecisionRequestService`, creates `WorkflowExecution` records owned by the requested decision, and replaces aggregates only through `DecisionRequestService.replace_aggregate()` after complete aggregate validation.

Workflow initialization uses the existing `WorkflowExecution` schema with `workflow_version = "1.0.0"`, `status = "Running"`, matching aware UTC creation/start timestamps, no completion timestamp, and no initial stage. The domain defines workflow statuses and permits an optional free-text `current_stage`, but it does not define a stage enum or stage-transition table. M2.3 therefore does not introduce stage progression; `advance_stage()` reports this limitation explicitly.

The current `DecisionRequest` and `WorkflowExecution` domain models, and all integration validators, define no request-status eligibility rule for workflow creation. M2.3 therefore preserves workflow creation for every valid `DecisionRequest` status rather than inventing restrictions.

No separate workflow lifecycle transition table is defined by the domain model. The service adds no request-status or workflow-status transition rules. The in-memory repository remains process-local and provides no concurrency guarantees.

## M2.4 Approval and Final Decision Services

M2.4 provides `ApprovalService` and `FinalHumanDecisionService` as narrow application boundaries. `ApprovalService` records, retrieves and lists existing `ApprovalRecord` entities while preserving request and optional workflow ownership. `FinalHumanDecisionService` records and retrieves explicitly supplied `FinalHumanDecision` entities; it never generates a decision and it performs no alternative execution or enterprise action.

Both services add records to the existing aggregate and replace it only through `DecisionRequestService.replace_aggregate()`. Complete aggregate validation remains the consistency boundary. Duplicate identifiers, out-of-scope references, missing requests and missing records use typed application exceptions. `FinalHumanDecision` remains distinct from `DecisionRecommendation`: recommendations are agent-prepared workflow outputs, while final decisions are explicit human-review records.

The approval domain permits `Approve`, `Reject`, `Modify`, `Defer` and `Escalate` actions, and requires approved/modified snapshots for the corresponding `Approve`/`Modify` actions. The domain and integration validators do not define action-to-final-outcome consistency or resolve `ApprovalRecord.target_entity_type`/`target_entity_id` against an entity collection. Those relationships are therefore documented but not enforced by M2.4; applications must supply consistent synthetic data without treating it as a domain rule.

## M2.5 Application Interface

M2.5 provides `ApplicationFacade` to coordinate M2.1–M2.4 services without duplicating their logic. The facade supports creating and retrieving request aggregates, starting workflows, retrieving workflows, recording and retrieving approvals and final decisions, and retrieving current aggregate validation state. Its dependencies are injectable for testing.

The repository remains in-memory and process-local. It provides no concurrency, durability or cross-process guarantees. The facade adds no stage policy, request-status eligibility, workflow-status transition, autonomous approval or alternative-execution behaviour. FastAPI, persistence, LangGraph, LLM, Azure and external enterprise integrations remain future capabilities, not implementations of M2.

The facade uses one `DecisionRequestService` instance for all created supporting services. Injected supporting services must be backed by the same request service; a mismatched custom validator or request service dependency is rejected explicitly. `get_current_aggregate()` uses the request service's validation instance, so validation and storage operations share the same policy.

## M3.1 Orchestration Foundation

M3.1 establishes `backend/orchestration/` as a deterministic boundary for future agentic workflows. It introduces Pydantic-validated workflow state, execution context, reusable agent and tool contracts, explicit tool permission checks, typed orchestration errors, and a minimal LangGraph graph. The graph validates state, performs a bounded deterministic analysis step, and reaches either completion or a human checkpoint.

Orchestration state is a reference-oriented representation: it carries identifiers for the decision, workflow, context, evidence, risks, alternatives, agent executions and tool calls rather than duplicating complete domain entities. Execution metadata is limited to primitive values. Existing M1 domain schemas and M2 application services remain the source of domain and aggregate consistency.

Agent and tool contracts are provider-agnostic. The tool registry enforces both tool identifier and required-capability permissions before invocation. M3.1 includes a deterministic test agent and bounded test tool, but no specialised enterprise agents, live model provider, external integration or unrestricted execution mechanism.

The LangGraph foundation pauses at a pending human checkpoint and never resumes as approved from a missing or invalid response. A matching approval response is required for later continuation; rejection or invalid response stops the workflow. This checkpoint is an orchestration contract only; M3.1 does not create `ApprovalRecord` or `FinalHumanDecision` entities automatically.

M3.1 currently uses deterministic in-memory state replay: every dictionary or `WorkflowState` instance is revalidated before graph execution, and state changes are produced through validated immutable updates. Pending checkpoints block subsequent graph work. A matching approval resumes only the checkpoint continuation; rejection is terminal; mismatched or missing responses do not infer approval. Resolved checkpoints are not reusable. This is not LangGraph durable interrupt/resume support and no checkpointer or persistent graph state is implemented.

M3.2–M3.4 may implement specialised agents, evidence/risk/alternative analysis, MCDA proposal generation and recommendation preparation. Those capabilities, durable audit storage, LangGraph persistence, FastAPI exposure and external integrations remain deferred.

## M3.2 Enterprise Context, Evidence and Risk Analysis

M3.2 adds deterministic, provider-independent context interpretation, evidence assessment and risk analysis agents. Each agent uses the M3.1 agent contract and execution context, with explicit identity, role, capability and task-scope checks.

Context interpretation uses the supplied `DecisionRequest` and `DecisionContext` only. It labels objective, scope and constraints as explicitly supplied statements, separately records assumptions, missing information and ambiguities, and does not introduce unsupported enterprise data. The highest-version context is authoritative; ties use a deterministic ID ordering. Differences from older versions are treated as superseded history, not unresolved conflicts. Disagreements within the highest version are retained as ambiguities.

Evidence assessment reports provenance, explicit authorisation, integrity checkability, completeness, relevance, supplied confidence and reliability separately. It does not infer factual correctness from authorisation or reliability from relevance. The domain validates content-hash syntax, but the prototype has no canonical payload serialization for recomputing hashes; integrity is therefore classified as not checkable, not verified. Synthetic evidence remains synthetic. Low supplied confidence is preserved as a reliability limitation; medium or high confidence alone does not establish reliability, which remains unknown. Relevance uses token overlap against the supplied objective and source metadata, not semantic analysis. Conflict comparisons require the same source reference and both reporting-period boundaries, with differing payloads.

Risk analysis produces structured risk assessments and existing `RiskRecord` models only when it identifies a bounded adverse evidence indicator, a material evidence-quality concern, or an explicitly unvalidated decision-critical assumption. Relevant, complete, authorised, positive evidence does not itself produce a risk. A constraint alone does not produce a risk; a constraint comparison is supported only for explicitly labelled cost and budget values in the same currency. Adverse evidence detection is a conservative deterministic marker heuristic that may miss or misclassify nuanced language; it is not advanced semantic risk understanding. Likelihood and impact remain `InsufficientEvidence` unless a defensible assessment is supplied. No numerical risk score or strategic ranking is generated. Risks retain a basis category, evidence IDs and uncertainty in the assessment and record description.

Budget comparison fails closed unless there is exactly one recognised cost field and one budget constraint consisting solely of a supported budget-upper-bound phrase, one supported currency code and one finite amount. The current supported currency subset is EUR, USD, GBP, CHF, JPY, CAD, AUD and INR; unrecognised codes, multiple cost fields, dates, ranges, currency conversion and other ambiguous forms are not compared. Adverse-marker negation is evaluated separately for each occurrence in individual payload text values using a small fixed list of negation words and modifiers; it is not a general natural-language negation detector.

Missing information is not automatically a risk. Non-critical gaps remain clarification items; selected decision-critical gaps and unresolved latest-version context conflicts trigger human review without forcing a `RiskRecord`. Human review is also triggered by relevant unauthorised evidence, same-source/same-full-period conflicts, explicitly material unvalidated assumptions, and evidence-supported potential risks whose likelihood and impact remain unassessable. Not every missing assumption summary or ordinary constraint creates a risk or checkpoint.

Matching contexts are deterministically ordered by version and ID, with the highest version used authoritatively. Disagreements between equally authoritative records in objectives, scopes, constraints, stakeholders, assumptions, horizons, data cutoff or status are preserved with source IDs as ambiguities; differences from older versions are not. Out-of-request contexts are rejected.

LangGraph coordinates M3.2 as `validate → context interpretation → evidence processing → risk analysis → human checkpoint/complete`. Pending checkpoints block subsequent execution and no `ApprovalRecord` or `FinalHumanDecision` is created automatically. Generated risk records can be accepted only through `DecisionRequestService.replace_aggregate()` and complete M2 aggregate validation. No specialised M3.3 alternative or M3.4 recommendation functionality is implemented.

M3.2 records deterministic agent-execution identifiers as orchestration-state references for the three analysis roles. It does not create or persist `AgentExecution` or `ToolCallEvent` domain records; durable audit recording remains outside this milestone.
