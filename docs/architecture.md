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

M3.3 and M3.4 add callable deterministic analysis and persistence boundaries described below. M3.5 composes them into an in-process, checkpointed graph. Durable audit storage, durable graph persistence, FastAPI exposure and external integrations remain deferred.

## M3.2 Enterprise Context, Evidence and Risk Analysis

M3.2 adds deterministic, provider-independent context interpretation, evidence assessment and risk analysis agents. Each agent uses the M3.1 agent contract and execution context, with explicit identity, role, capability and task-scope checks.

Context interpretation uses the supplied `DecisionRequest` and `DecisionContext` only. It labels objective, scope and constraints as explicitly supplied statements, separately records assumptions, missing information and ambiguities, and does not introduce unsupported enterprise data. The highest-version context is authoritative; ties use a deterministic ID ordering. Differences from older versions are treated as superseded history, not unresolved conflicts. Disagreements within the highest version are retained as ambiguities.

Evidence assessment reports provenance, explicit authorisation, integrity checkability, completeness, relevance, supplied confidence and reliability separately. It does not infer factual correctness from authorisation or reliability from relevance. The domain validates content-hash syntax, but the prototype has no canonical payload serialization for recomputing hashes; integrity is therefore classified as not checkable, not verified. Synthetic evidence remains synthetic. Low supplied confidence is preserved as a reliability limitation; medium or high confidence alone does not establish reliability, which remains unknown. Relevance uses token overlap against the supplied objective and source metadata, not semantic analysis. Conflict comparisons require the same source reference and both reporting-period boundaries, with differing payloads.

Risk analysis produces structured risk assessments and existing `RiskRecord` models only when it identifies a bounded adverse evidence indicator, a material evidence-quality concern, or an explicitly unvalidated decision-critical assumption. Relevant, complete, authorised, positive evidence does not itself produce a risk. A constraint alone does not produce a risk; a constraint comparison is supported only for explicitly labelled cost and budget values in the same currency. Adverse evidence detection is a conservative deterministic marker heuristic that may miss or misclassify nuanced language; it is not advanced semantic risk understanding. Likelihood and impact remain `InsufficientEvidence` unless a defensible assessment is supplied. No numerical risk score or strategic ranking is generated. Risks retain a basis category, evidence IDs and uncertainty in the assessment and record description.

Budget comparison fails closed unless there is exactly one recognised cost field and one budget constraint consisting solely of a supported budget-upper-bound phrase, one supported currency code and one finite amount. The current supported currency subset is EUR, USD, GBP, CHF, JPY, CAD, AUD and INR; unrecognised codes, multiple cost fields, dates, ranges, currency conversion and other ambiguous forms are not compared. Adverse-marker negation is evaluated separately for each occurrence in individual payload text values using a small fixed list of negation words and modifiers; it is not a general natural-language negation detector.

Missing information is not automatically a risk. Non-critical gaps remain clarification items; selected decision-critical gaps and unresolved latest-version context conflicts trigger human review without forcing a `RiskRecord`. Human review is also triggered by relevant unauthorised evidence, same-source/same-full-period conflicts, explicitly material unvalidated assumptions, and evidence-supported potential risks whose likelihood and impact remain unassessable. Not every missing assumption summary or ordinary constraint creates a risk or checkpoint.

Matching contexts are deterministically ordered by version and ID, with the highest version used authoritatively. Disagreements between equally authoritative records in objectives, scopes, constraints, stakeholders, assumptions, horizons, data cutoff or status are preserved with source IDs as ambiguities; differences from older versions are not. Out-of-request contexts are rejected.

LangGraph coordinates M3.2 as `validate → context interpretation → evidence processing → risk analysis → human checkpoint/complete`. Pending checkpoints block subsequent execution and no `ApprovalRecord` or `FinalHumanDecision` is created automatically. Generated risk records can be accepted only through `DecisionRequestService.replace_aggregate()` and complete M2 aggregate validation. M3.5 invokes this graph as the first stage of the integrated workflow.

M3.2 records deterministic agent-execution identifiers as orchestration-state references for the three analysis roles. It does not create or persist `AgentExecution` or `ToolCallEvent` domain records; durable audit recording remains outside this milestone.

## M3.3 Strategic Alternative Analysis

M3.3 adds `AlternativeAnalysisAgent` for preparing proposed alternatives from explicitly supplied `AlternativeCandidate` inputs. Candidate identity, names, descriptions and qualitative assessments are caller-provided; the component does not autonomously invent or rank options. Evidence references are checked for request scope and retained with provenance limitations, but are not treated as proof that an assessment is true.

The agent returns proposed `StrategicAlternative` records and qualitative evaluations. It identifies constraints but marks compliance as not assessed and requires human review. It does not persist alternatives itself, decide feasibility, infer unsupported benefits, or perform enterprise actions. Callers must store records through the validated M2 aggregate replacement boundary.

## M3.4 Governed MCDA and Recommendation Preparation

`MCDAProposalAgent` builds a proposal only from supplied alternatives, criteria, weights, score records and calculation settings. It validates request/execution scope, exact weight totals and score ranges. Missing alternatives, criteria or score values produce typed clarification results; no score, criterion or strategic preference is fabricated. A ready proposal can be submitted through `GovernedMCDAReview`.

`GovernedMCDAReview` requires explicit approval/revision/snapshot records before formal calculation. Canonical serialization normalizes Unicode to NFC, sorts object keys, encodes finite decimals in normalized plain form, serializes UUIDs as strings, UTC timestamps with millisecond precision and a `Z` suffix, and preserves array order. SHA-256 binds approved inputs to the snapshot and approval envelope; approved values must carry the canonical input payload. The service revalidates the binding before calculation and persists the deterministic engine result only after aggregate validation succeeds. These hashes detect value changes and inconsistent records; they do not authenticate the reviewer or establish that a real human supplied the record.

The review boundary rejects provided scores without resolvable in-request evidence, requires proposal/revision values to map exactly to the approved snapshot, and enforces each criterion weight is in `[0, 1]` in addition to the domain's exact sum rule. One result is permitted per approved snapshot. These are orchestration-boundary safeguards; they do not change the authoritative M1 domain policy.

`GovernedRecommendationAnalysis` rechecks the canonical snapshot and approval binding, reproduces the MCDA result deterministically, and requires explicit scoped constraint and risk assessments before it can prepare a recommendation. Ties, incomplete rankings, unresolved/violated constraints, incomplete risk review or invalid references block recommendation creation. A prepared recommendation is marked `AwaitingReview`; this component does not approve it, record a final human decision, or initiate execution. Final approval and final-decision recording remain explicit operations through the M2 application services.

Human identity authentication, compare-and-swap concurrency, durable graph checkpointing, autonomous alternative generation, live LLM use and external actions are not implemented. M4.1 adds optional aggregate persistence as described below. The approval and recommendation data structures supplied to the prototype must not be represented as authenticated reviewer evidence.

## M3.5 Integrated Decision Workflow

`IntegratedDecisionWorkflow` compiles one LangGraph with an `InMemorySaver`. It receives an existing request and running workflow, existing running agent executions and their scoped `ExecutionContext` values, caller-supplied candidates and MCDA inputs, and explicit IDs and timestamps. The existing M2 facade remains the application boundary; start verifies ownership, permissions and aggregate validity before setting the workflow's M3.5 start marker.

The actual node sequence is:

```text
analysis (M3.2 context → evidence → risk)
        → persist_risks → [uncertainty checkpoint if needed]
        → alternatives (prepare and qualitatively evaluate supplied candidates)
        → alternative_review checkpoint → proposal
        → mcda_review checkpoint → calculate
        → recommendation_inputs checkpoint (explicit constraint/risk assertions and attach)
        → recommendation_review checkpoint → final_decision checkpoint → END
```

Rejection at uncertainty, alternative, MCDA or recommendation review routes to `END` with stopped status; MCDA and recommendation deferrals loop to a new checkpoint. The M3.2 graph retains its own uncertainty checkpoint and is resumed with its existing typed human-response mechanism, without re-running analysis agents. The M3.3 agent always requests alternative review. Generic uncertainty/alternative responses use the existing `HumanCheckpointResponse` approve/reject semantics; no unsupported `ApprovalRecord` checkpoint type is invented.

Every interrupt exposes its checkpoint ID, kind and relevant review material. `start`, `get_state` and `resume` return LangGraph state snapshots; `resume` accepts `CheckpointResponse`, verifies the current checkpoint ID, revalidates the aggregate and agent scopes, and validates the specific payload before resuming with `Command(resume=...)`. Missing, mismatched and stale responses are rejected while the pending checkpoint remains available. Intermediate typed domain objects are serialized as JSON strings in graph state; the M2 aggregate retains accepted domain records. Only the wrapper methods provide locking and prevalidation; direct calls to the exposed compiled graph bypass that wrapper and are not a supported application entry point.

The MCDA checkpoint presents the exact stored proposal. The response must supply a valid existing approval record and, for approval, an approved snapshot and optional human revision. The proposal must remain identical to the presented proposal, the snapshot must cover the reviewed alternatives, and `GovernedMCDAReview` validates revision equality, evidence, approval linkage, approved values and canonical input/envelope hashes before writing. Its deterministic calculation boundary rechecks those bindings. The recommendation boundary rechecks them again and reproduces the result before preparing a recommendation. Before recommendation review and final decision, the graph rechecks the generated recommendation and its supporting inputs, and verifies that the accepted review record was not changed.

The recommendation-input checkpoint requires explicit caller-supplied scope and constraint/risk assertions; blockers leave it paused. Recommendation review requires a scoped `FinalRecommendationReview` approval targeting the recommendation. An approval does not create a decision: a separate checkpoint requires an explicitly supplied `FinalHumanDecision`, linked to this recommendation and its review approval, which the M2 `FinalHumanDecisionService` records. The final decision's workflow relationship is indirect through its recommendation and approval; the domain decision schema has no workflow ID. No enterprise action is performed.

Each accepted approval or final decision uses existing validated M2 service/review boundaries. Graph state and workflow IDs prevent ordinary same-instance replay and duplicated records; an M3.5 marker on the workflow prevents another graph instance from starting that workflow from scratch. Matching generated risks and alternatives are idempotent while conflicting identities fail. These safeguards are not transactional across graph checkpoint and aggregate writes and do not provide cross-process concurrency or crash consistency. `InMemorySaver` and the instance lock are process-local: restarting the process or losing the graph instance loses resumability, even if M4.1 aggregate persistence is enabled.

Invalid checkpoint submissions fail before resuming and can be corrected; node or service failures propagate, mark the graph and workflow failed when possible, and stop downstream processing. Failure-status persistence can itself fail and is reported as an exception note; no rollback across separate writes is promised. The workflow record is Running while paused because existing agent boundaries require it, and becomes Completed, Stopped or Failed at terminal outcomes. Existing agent execution records are supplied by the caller and remain caller-managed; M3.2 execution identifiers and graph checkpoints are retained in state, but no new durable audit events or `ToolCallEvent` records are fabricated. No tools are invoked by this integrated flow. Review records and hashes attest to supplied data consistency, not an authenticated human identity.

## M4.1 Database Persistence Foundation

The SQLAlchemy 2.x persistence layer lives outside the domain and application models. The database module constructs an engine, session factory and explicit session scope from an injected URL or the `DATABASE_URL` environment variable. Missing configuration fails explicitly. The standard `postgresql://` URL is normalized to the psycopg 3 driver; SQLite URLs are supported for isolated tests. Connections are checked explicitly and schemas are not created during startup. The example environment file contains placeholders only and is not automatically loaded.

`SQLAlchemyDecisionRequestRepository` implements the existing `DecisionRequestRepository` contract. Inject it into `DecisionRequestService`, then supply that service to `ApplicationFacade`; the original in-memory repository remains the default. Before every insert and replacement the repository strictly revalidates the complete Pydantic aggregate and runs the existing aggregate integration validator; retrieval checks the snapshot version and root ID, reconstructs the complete aggregate and runs the same validation. The service's validation remains in effect as well. Database errors propagate; duplicate primary keys are translated to the existing duplicate-request error.

The `decision_request_aggregates` table has a UUID primary key, positive integer schema version and non-null text payload. A versioned, explicitly tagged JSON snapshot stores the complete aggregate rather than duplicating domain models as ORM entities. This preserves decimal text and precision, UUIDs, aware UTC timestamps including microseconds, enums, tuples, sets and nested evidence JSON without SQLite/PostgreSQL JSON or floating-point coercion. Each field is encoded, decoded, strictly reconstructed and checked for silent serialization changes. Unsupported versions, malformed snapshots and mismatched row IDs fail closed. Schema evolution requires an explicit codec/version migration; changing domain models without migrating stored snapshots may prevent old rows from loading.

Every repository operation uses its own short-lived session and transaction, committed on success, rolled back on failure, and closed in either case. `session_scope` also permits an explicit multi-statement transaction for separately supplied database operations. A facade operation may perform multiple repository calls, however: the read/validate/replace sequence is not one transaction, `replace` has upsert semantics, and there is no compare-and-swap, optimistic version check or cross-process locking. Concurrent updates can overwrite one another. Aggregate relationships are validated by the application, not database foreign keys; snapshots are mutable replacements, not an append-only audit log. Backups, access controls, encryption, retention and operational database configuration are deployment responsibilities. Sensitive aggregate data is stored in the payload as supplied.

Alembic owns schema creation and changes. After setting `DATABASE_URL` in the process environment, run `python -m alembic upgrade head`; `python -m alembic downgrade base` removes the initial table and its data, and `python -m alembic current` reports the applied revision. Back up data before downgrade. The migration and ORM metadata are exercised against temporary SQLite databases, and PostgreSQL DDL is compiled in tests; no live PostgreSQL server or production concurrency behavior is verified by those tests.

Only decision aggregates are persisted. LangGraph's `InMemorySaver` is unchanged: graph checkpoints, pending human responses and cross-process workflow resumption are not durable, and graph-state and aggregate writes are not a single transaction. Persisted approval records and hashes do not authenticate reviewer identity. These limitations must be addressed before treating the system as production-ready.

## M4.2 Evidence Source Integration and Ingestion

`EvidenceSourceAdapter` is a small protocol: adapters expose a `SourceAdapterContract` and implement `retrieve(request, query)`, returning typed `EvidenceSourceItem` values. Queries identify explicit item references; adapters do not receive aggregate mutation or persistence capabilities. Source-level failures use typed `EvidenceSourceError` values with source ID, safe item reference and error code. Adapter registration identifies capabilities, not source authorization.

`LocalEvidenceSource` supports explicitly named `.txt`, `.md`, `.json` and `.csv` files below one configured root. It does not recursively enumerate folders, and an empty query reads nothing. Relative references are checked against traversal and absolute/drive paths; symlink components are rejected. The adapter caps bytes read, requires UTF-8, requires JSON objects with unique keys and CSV rows matching unique nonblank headers, and reports empty, malformed, missing, oversized or unsupported items without returning file contents in exception messages. It does not execute content, interpret embedded instructions, follow links or fetch remote URLs. This is a bounded fixture/development adapter, not a document management service.

`EvidenceIngestionService` resolves a configured adapter, validates the request aggregate, retrieves only the requested item IDs, revalidates each typed source item, and maps the supplied source metadata onto existing `EvidenceRecord` fields. The metadata contract carries the existing source type/name/owner, creator, evidence type, explicit authorization boolean/reference, observation/reporting periods, data-quality information, confidence/sensitivity and each existing typed provenance variant. The service supplies request/evidence UUID, retrieval/creation timestamps and a deterministic lowercase SHA-256 `content_hash` over a versioned canonical evidence payload; the hash covers the evidence type, source and authorization metadata, observations/reporting period, structured payload, data quality, confidence/sensitivity, creator and type-specific provenance. Record status and supersession are not included. It does not infer a fact classification or manufacture attribution/authorization.

The domain remains authoritative. An authorized `RetrievedFact` still requires an eligible registered source category and an explicit authorization reference. An unapproved item is not promoted: callers may explicitly provide a valid `UserAssumption` or `SyntheticData` classification and the corresponding existing provenance, otherwise domain validation rejects the item. Synthetic data stays unauthorized and must satisfy the existing dataset-reference rule. A registry entry or configured adapter alone never flips `is_authorised`. Authorization values supplied in metadata remain caller assertions; this milestone adds no identity/authorization service and cannot verify who granted them.

Evidence IDs are UUIDv5 values derived from request ID, adapter source ID and source item ID. Reingesting an identical item returns it as a duplicate without replacing it. Reusing the same identity or `(source_type, source_reference)` with changed content/metadata raises a conflict; duplicates are not silently overwritten. New records are staged together, added to the existing complete aggregate, then passed through `DecisionRequestService.replace_aggregate()` and the existing integration validation before persistence. SQLAlchemy repository sessions commit or roll back each replacement; a failed write is not reported as success. Reads, retrieval and replacement are separate operations, so multi-request ingestion is not atomic with external sources and concurrent aggregate updates retain the M4.1 lost-update limitation.

Ingested records are accepted directly by the existing M3.2 `EvidenceProcessingAgent` and `RiskAnalysisAgent`; ingestion does not introduce another relevance, reliability or risk engine. M3.2 continues to report integrity as not checkable because no shared verifier recomputes existing records' hashes. Successful retrieval does not establish evidence reliability or factual correctness. This implementation supplies only the local adapter/protocol; SAP, Salesforce, ERP, CRM, regulatory websites, cloud document stores, OCR, remote access and live source authorization are not implemented. Run the synthetic offline coverage with `python -m pytest backend/tests/application/test_evidence_ingestion_m42.py -q` and the complete suite with `python -m pytest backend -q`.
