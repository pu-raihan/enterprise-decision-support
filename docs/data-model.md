# M1.1 Domain Model Specification

## Status

This document specifies the logical domain model for milestone M1.1. It is not a database schema and introduces no application code, Pydantic or SQLAlchemy models, API endpoints, database tables or dependencies.

PostgreSQL remains planned but is not implemented. Docker remains outside the native Windows development approach.

## Common conventions

- Every entity identifier is a UUID.
- Every timestamp is stored in UTC and named with an explicit UTC convention in an implementation, for example `created_at_utc`.
- Deletion is not used. Entities use status transitions and, where necessary, superseded or invalidated states.
- Required values are mandatory. Optional values may be absent.
- References are logical foreign keys unless explicitly described as an evidence or event reference collection.
- Cardinalities describe the domain model, not physical table structure.
- Approval snapshots and recommendation/decision records are immutable once finalized.

## Category registry

Decision categories use extensible category identifiers rather than a fixed application enum.

A category registration contains:

- `category_id`: stable external identifier
- `display_name`: human-readable name
- `description`
- `details_entity_type`: category-specific entity or extension identifier
- `is_active`: registry status
- `prototype_status`: `Implemented` or `RegisteredNotImplemented`
- `introduced_at`: UTC timestamp

Initial category registry entries:

| `category_id` | Display name | Prototype status |
|---|---|---|
| `market_expansion` | Market Expansion | Implemented in the initial prototype |
| `investment_selection` | Investment Selection | Registered; not implemented |
| `supplier_selection` | Supplier Selection | Registered; not implemented |
| `operational_optimisation` | Operational Optimisation | Registered; not implemented |

A category registry entry must exist before a `DecisionRequest.category_id` can use it. Adding a future category requires registry and category-extension definitions, not a change to the generic decision request enum. Registration alone does not implement a category workflow; only `market_expansion` has category-specific implementation in the initial prototype.

## Source registry

Evidence source categories are controlled by a source registry. Initial source categories are:

- `internal_record`: internally identified business record or document
- `authorised_erp`: ERP source approved for use
- `external_document`: authorised external report or publication
- `synthetic_dataset`: generated test or evaluation dataset
- `user_submission`: information supplied directly by a reviewer or operator
- `deterministic_function`: registered calculation or formal-check function
- `agent_generated`: output produced by a workflow agent

A source is authorised for formal conclusions only when it appears in the authorised source registry or is accompanied by an explicit human/administrative authorisation record. `is_authorised = true` is prohibited otherwise. Synthetic and public data may be used in the prototype, but their use must not silently grant enterprise-authority semantics.

## Canonicalisation and integrity

Hashing and integrity checks use deterministic canonical JSON defined as follows:

1. Input is a UTF-8 encoded JSON object containing only the specified hash boundary fields.
2. Include `schema_name` and `schema_version` at the top level of every canonical payload.
3. Object keys are sorted lexicographically by Unicode code point.
4. Strings use Unicode NFC normalization. Escaping is emitted in the shortest valid JSON representation.
5. Numbers use decimal/rational text rather than binary floating-point values.
6. Decimal values use a plain decimal string with no exponent, no leading zeros except the single zero before a decimal point, and no trailing zeros after the decimal point. Currency and unit fields remain separate.
7. Dates use `YYYY-MM-DD`.
8. UTC timestamps use ISO 8601 `YYYY-MM-DDTHH:mm:ss.sssZ`, where milliseconds are included consistently and seconds are never omitted; leap-second representations are rejected.
9. Null values are emitted explicitly as `null`; omitted optional values are not replaced with `null`.
10. Arrays retain their explicitly defined domain order. Sets are represented by sorted arrays of canonical values.
11. Whitespace outside JSON string values is removed by canonical serialisation.

The default integrity algorithm is SHA-256 over the UTF-8 bytes of the canonical JSON representation. Stored hash fields use lowercase hexadecimal SHA-256 output.

Each entity has an explicit hash boundary:

- **EvidenceRecord:** `content_hash` covers the evidence canonical payload: schema identity, evidence type, source identity and reference, source owner, authorization state, observations/retrieval periods, payload and data-quality fields. It does not cover mutable record status or later superseding relationships.
- **ToolCallEvent:** `input_hash` covers the canonical tool name, tool version, canonical input and relevant workflow/agent identifiers. `output_hash` covers the canonical tool output or a reference envelope that contains no volatile in-memory values. A tool call that produces evidence must also create or reference a corresponding evidence integrity record.
- **ApprovedMCDA:** `input_hash` covers the canonical approved criteria, approved fixed scales, weights, approved scores, alternative identifiers, normalization method and weighted-sum engine/schema versions. It does not include reviewer identity or timestamp, which are recorded separately.
- **ApprovalRecord:** `snapshot_hash` covers the canonical approved/modified snapshot and approval boundary. It must detect changes to a snapshot after approval.

No hash boundary may silently include volatile execution, wall-clock, formatting or presentation fields.

## Generic entities

### DecisionRequest

The generic entry point for a decision. It contains no market-expansion or category-specific fields.

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID, primary key |
| `title` | Required | 1–200 characters |
| `category_id` | Required | References an active category-registry entry |
| `status` | Required | Controlled status: Draft, Active, WaitingApproval, Completed, Cancelled, Superseded |
| `created_by` | Required | Stable user or service identity |
| `created_at_utc` | Required | UTC timestamp |
| `updated_at_utc` | Required | UTC timestamp |
| `requested_decision_type` | Required | Human-readable decision objective |

Relationships:

- 1 `DecisionRequest` to 1 `DecisionContext`
- 1 `DecisionRequest` to 0..1 category-specific details entity; for `market_expansion`, this is exactly 1 `MarketExpansionDetails`
- 1 `DecisionRequest` to 1..N `StrategicAlternative`
- 1 `DecisionRequest` to 0..N `EvidenceRecord`
- 1 `DecisionRequest` to 0..N `RiskRecord`
- 1 `DecisionRequest` to 0..N `WorkflowExecution`
- 1 `DecisionRequest` to 0..N `MCDAProposal`
- 1 `DecisionRequest` to 0..N `ApprovedMCDA`
- 1 `DecisionRequest` to 0..N `ApprovalRecord`
- 1 `DecisionRequest` to 0..N `DecisionRecommendation`

### DecisionContext

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `decision_request_id` | Required | Unique foreign key for the active context or non-unique for versioned contexts |
| `objective` | Required | Structured text |
| `scope` | Required | Structured text |
| `constraints` | Required | Collection; may explicitly contain a `none` constraint |
| `stakeholders` | Optional | Stable identity or role collection |
| `decision_horizon_start` | Optional | Date |
| `decision_horizon_end` | Optional | Date, not before start |
| `data_cutoff_at_utc` | Optional | UTC timestamp |
| `assumption_summary` | Optional | Text |
| `version` | Required | Positive integer |
| `status` | Required | Draft, Active, Superseded |

Historical context records remain available. New versions supersede earlier active versions.

### StrategicAlternative

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `decision_request_id` | Required | Foreign key |
| `name` | Required | 1–200 characters |
| `description` | Required | Text |
| `status` | Required | Proposed, UnderReview, Approved, Rejected, Superseded |
| `source_type` | Required | `AgentGenerated`, `HumanProposed` or `SystemImported` |
| `source_execution_id` | Optional | Foreign key to `AgentExecution` |
| `created_at_utc` | Required | UTC timestamp |

An alternative belongs to exactly one decision request.

### EvidenceRecord

An evidence record represents a typed, provenance-preserving observation or assertion. It is immutable-by-default and is superseded rather than deleted.

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `decision_request_id` | Required | Foreign key |
| `evidence_type` | Required | `RetrievedFact`, `SyntheticData`, `UserAssumption`, `CalculatedValue` or `GeneratedInterpretation` |
| `source_type` | Required | Registry-controlled source category such as internal record, authorised ERP, external document, synthetic dataset, user or deterministic function |
| `source_reference` | Required | Internal record identifier, source URI, synthetic-dataset reference or equivalent; a URI is not required |
| `source_name` | Required | Human-readable source name |
| `source_owner` | Required | Organisation, system, team or person accountable for the source |
| `is_authorised` | Required | Boolean |
| `content_hash` | Required | Cryptographic hash of the canonical evidence payload |
| `observed_at_utc` | Optional | UTC timestamp |
| `retrieved_at_utc` | Optional | UTC timestamp |
| `reporting_period_start` | Optional | Date |
| `reporting_period_end` | Optional | Date, not before start |
| `payload` | Required | Typed structured value |
| `data_quality` | Required | Structured quality assessment |
| `confidence` | Optional | `Low`, `Medium` or `High` when supported by available evidence; may be omitted when evidence does not support a meaningful confidence assessment; measures supporting-evidence strength, not risk severity |
| `sensitivity` | Optional | Public, Internal, Restricted or a controlled sensitivity registry value |
| `created_by` | Required | Stable user or agent execution identifier |
| `created_at_utc` | Required | UTC timestamp |
| `supersedes_id` | Optional | Foreign key to another evidence record |
| `status` | Required | Current, Superseded, Rejected or Invalidated |

Evidence constraints:

- `RetrievedFact` requires an authorised source and source reference.
- `SyntheticData` requires a synthetic-dataset reference and generation provenance.
- `UserAssumption` requires stable user attribution and is not described as retrieved fact.
- `CalculatedValue` requires a deterministic function/tool identifier and input evidence references.
- `GeneratedInterpretation` requires the generating agent role and workflow/agent execution references.
- `is_authorised` may not be true unless the source is present in the authorised source registry or is explicitly approved through a source-governance process.

A record may link to 0..N related evidence records. Payload, source metadata and provenance remain distinguishable.

### RiskRecord

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `decision_request_id` | Required | Foreign key |
| `title` | Required | 1–200 characters |
| `description` | Required | Text |
| `category` | Required | Controlled risk category |
| `probability_assessment` | Optional | `Low`, `Medium` or `High`; required only when `probability_state = Assessed` |
| `impact_assessment` | Optional | `Low`, `Medium` or `High`; required only when `impact_state = Assessed` |
| `probability_state` | Required | `Assessed`, `Unknown` or `InsufficientEvidence` |
| `impact_state` | Required | `Assessed`, `Unknown` or `InsufficientEvidence` |
| `qualitative_assessment` | Optional | Structured qualitative description |
| `confidence` | Optional | `Low`, `Medium` or `High` when supported by available evidence; may be omitted when evidence does not support a meaningful confidence assessment; measures supporting-evidence strength, not risk severity |
| `assessment_basis` | Required | Text identifying available evidence, assumptions and uncertainty |
| `risk_score` | Optional | Deterministic numeric or ordinal value; only when both assessments are adequate |
| `status` | Required | Identified, UnderReview, Assessed, Accepted, Mitigated, Closed, Superseded |
| `evidence_ids` | Optional | 0..N evidence references |
| `owner` | Optional | Stable user or role identifier |
| `created_by` | Required | Stable user or agent/execution identifier |
| `created_at_utc` | Required | UTC timestamp |

Initial probability and impact values are the qualitative scale `Low`, `Medium`, `High`. `Unknown` means no assessment could be made from the available information; `InsufficientEvidence` means evidence is inadequate for a responsible scale assessment. Neither is a scale value.

- **Low probability:** occurrence is assessed as unlikely under the approved qualitative scale.
- **Medium probability:** occurrence is assessed as possible or intermediate under the approved qualitative scale.
- **High probability:** occurrence is assessed as likely or substantial under the approved qualitative scale.
- **Low impact:** consequences are assessed as limited under the approved qualitative scale.
- **Medium impact:** consequences are assessed as intermediate under the approved qualitative scale.
- **High impact:** consequences are assessed as substantial under the approved qualitative scale.

Confidence is separate from risk severity and probability:

- **Low:** sparse, inconsistent, weakly sourced or highly uncertain supporting evidence.
- **Medium:** adequate evidence for a provisional assessment, but with identified gaps or uncertainty.
- **High:** strong, consistent, relevant and sufficiently authorised supporting evidence.

Confidence is Low, Medium or High when an available-evidence assessment supports it. It may be omitted when the evidence does not support a meaningful confidence assessment. Confidence measures the strength of supporting evidence, not risk severity.

A high-confidence assessment may describe a low-severity risk, and a low-confidence assessment may describe a high-severity risk.

### WorkflowExecution

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `decision_request_id` | Required | Foreign key |
| `workflow_version` | Required | Semantic or registered workflow version |
| `status` | Required | Running, WaitingApproval, Completed, Failed, Stopped, Superseded |
| `started_at_utc` | Required | UTC timestamp |
| `completed_at_utc` | Optional | UTC timestamp |
| `current_stage` | Optional | Controlled workflow-stage identifier |
| `stopping_reason` | Optional | Controlled reason |
| `error_summary` | Optional | Text |
| `created_at_utc` | Required | UTC timestamp |

A workflow execution has 0..N agent executions, tool-call event records and approval records.

### AgentExecution

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `workflow_execution_id` | Required | Foreign key |
| `agent_role` | Required | Controlled role identifier |
| `task_scope` | Required | Stage and permitted task description |
| `status` | Required | Running, Completed, Failed, Stopped, Superseded |
| `tool_permissions` | Required | Immutable permission snapshot |
| `input_reference_ids` | Optional | Evidence/context/reference collection |
| `output_summary` | Optional | Text or structured reference |
| `error_record` | Optional | Structured error reference |
| `started_at_utc` | Required | UTC timestamp |
| `completed_at_utc` | Optional | UTC timestamp |
| `stopping_reason` | Optional | Controlled reason |

### ToolCallEvent

Tool-call events are separate audit records rather than embedded free-text fields.

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `agent_execution_id` | Required | Foreign key |
| `workflow_execution_id` | Required | Foreign key |
| `tool_name` | Required | Registered tool identifier |
| `tool_version` | Required | Tool or function version |
| `started_at_utc` | Required | UTC timestamp |
| `completed_at_utc` | Optional | UTC timestamp |
| `status` | Required | Running, Completed, Failed, Rejected |
| `input_hash` | Required | Hash of canonical input |
| `output_reference` | Optional | Structured result or evidence reference |
| `output_hash` | Optional | Hash of canonical output |
| `error_record` | Optional | Structured error reference |

### ApprovalRecord

An approval record captures a human checkpoint and immutable snapshots of approved or modified values.

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `decision_request_id` | Required | Foreign key |
| `workflow_execution_id` | Optional | Foreign key |
| `action` | Required | Approve, Reject, Modify, Defer or Escalate |
| `checkpoint` | Required | Uncertainty, RiskReview, MCDAApproval or FinalRecommendationReview |
| `reviewer_id` | Required | Stable reviewer identity |
| `reviewer_role` | Required | Stable role at approval time |
| `timestamp_utc` | Required | UTC timestamp |
| `approved_values` | Optional | Immutable structured snapshot |
| `modified_values` | Optional | Immutable structured snapshot |
| `comment` | Optional | Text |
| `target_entity_type` | Required | Controlled entity type |
| `target_entity_id` | Required | Identifier of the target entity |
| `status` | Required | Active or Superseded |
| `snapshot_hash` | Required | SHA-256 of canonical approved/modified snapshot and approval boundary |

An approval is immutable. Corrections create a new approval record and supersede or invalidate the affected output through status transitions.

## Market-expansion-specific data

### MarketExpansionDetails

This is a 1:1 category extension linked to `DecisionRequest`. It is never embedded in `DecisionRequest`.

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `decision_request_id` | Required | Unique foreign key |
| `category_id` | Required | Fixed to registered `market_expansion` category |
| `expansion_objective` | Required | Text |
| `entry_strategy` | Optional | Direct, Distributor, Partnership, JointVenture or registered strategy |
| `planning_horizon_start` | Optional | Date |
| `planning_horizon_end` | Optional | Date, not before start |
| `created_at_utc` | Required | UTC timestamp |
| `updated_at_utc` | Required | UTC timestamp |

The details entity is related to 1..N `TargetMarket` records.

### TargetMarket

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `market_expansion_details_id` | Required | Foreign key |
| `market_name` | Required | 1–200 characters |
| `country_code` | Optional | ISO country code |
| `region` | Optional | Controlled or registered region value |
| `customer_segment` | Required | Structured text |
| `market_size_amount` | Optional | Decimal |
| `market_size_currency` | Conditional | Required with market size; ISO 4217 |
| `market_size_unit` | Optional | Unit for the reported measure |
| `growth_rate` | Optional | Decimal percentage |
| `source_evidence_ids` | Optional | Evidence references |
| `status` | Required | Candidate, Evaluated, Approved, Rejected, Superseded |

Multiple target markets are supported for each market-expansion request.

### MarketAssumption

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `market_expansion_details_id` | Required | Foreign key |
| `target_market_id` | Optional | Foreign key; omission means request-level assumption |
| `description` | Required | Text |
| `base_value` | Optional | Typed value |
| `unit` | Optional | Controlled unit |
| `confidence` | Optional | Controlled qualitative scale |
| `evidence_ids` | Optional | Evidence references |
| `review_status` | Required | Unreviewed, Approved, Rejected, Superseded |
| `created_at_utc` | Required | UTC timestamp |

### CompetitorObservation

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `target_market_id` | Required | Foreign key |
| `competitor_name` | Required | 1–200 characters |
| `observation` | Required | Text |
| `positioning` | Optional | Text |
| `market_share_percentage` | Optional | Decimal percentage |
| `pricing_observation_amount` | Optional | Decimal |
| `pricing_currency` | Conditional | Required with pricing; ISO 4217 |
| `evidence_ids` | Optional | Evidence references |
| `observed_at_utc` | Optional | UTC timestamp |
| `status` | Required | Current, Superseded, Invalidated |

### PartnershipInformation

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `target_market_id` | Required | Foreign key |
| `partner_name` | Required | 1–200 characters |
| `partner_type` | Required | Distributor, Reseller, Agent, JointVenture or registered type |
| `relationship_status` | Required | Candidate, Contacted, InDiscussion, Proposed, Approved, Rejected, Superseded |
| `capability_summary` | Optional | Text |
| `commercial_terms` | Optional | Structured text |
| `evidence_ids` | Optional | Evidence references |

### EstimatedEntryCost

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `target_market_id` | Required | Foreign key |
| `cost_category` | Required | MarketResearch, Legal, Setup, Operations or registered category |
| `estimated_amount` | Required | Decimal |
| `currency_code` | Required | ISO 4217 |
| `calculation_method` | Required | Registered deterministic function identifier or explicit estimate method |
| `calculation_version` | Optional | Deterministic method version |
| `reporting_period_start` | Optional | Date |
| `reporting_period_end` | Optional | Date |
| `evidence_ids` | Optional | Evidence references |
| `calculated_from` | Optional | Structured input references |
| `confidence` | Optional | Controlled qualitative scale |
| `status` | Required | Draft, Calculated, Approved, Superseded, Invalidated |

Future category details use category-specific entities linked from `DecisionRequest`; they do not add fields to `DecisionRequest`.

## MCDA entities

### MCDAProposal

Agent-authored proposed MCDA inputs. A proposal is not eligible for deterministic ranking.

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `decision_request_id` | Required | Foreign key |
| `agent_execution_id` | Required | Foreign key |
| `workflow_execution_id` | Required | Foreign key |
| `status` | Required | Proposed, Withdrawn, Superseded, Rejected |
| `calculation_method` | Required | Initially `WeightedSum` |
| `normalization_method` | Required | Explicit proposed method |
| `proposed_weight_sum` | Optional | Decimal summary |
| `created_at_utc` | Required | UTC timestamp |

The proposal may contain a criteria collection and alternative-score collection.

### MCDACriterion

An agent-proposed criterion within `MCDAProposal`.

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `proposal_id` | Required | Foreign key |
| `name` | Required | 1–200 characters |
| `description` | Required | Text |
| `direction` | Required | `Minimize` or `Maximize` |
| `weight` | Required | Decimal |
| `scale` | Required | Named fixed scale, with minimum and maximum values |
| `fixed_minimum` | Required | Decimal lower bound of the criterion scale |
| `fixed_maximum` | Required | Decimal upper bound of the criterion scale; must exceed fixed minimum |
| `status` | Required | Proposed, Superseded, Rejected |

Initial proposal weights sum to 1.0. This is a proposed constraint, not an approved snapshot.

### AlternativeScore

An agent-proposed score for one criterion and strategic alternative.

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `proposal_id` | Required | Foreign key |
| `alternative_id` | Required | Foreign key |
| `criterion_id` | Required | Foreign key |
| `proposed_score` | Optional | Decimal; omitted only when `score_status = Missing` |
| `score_status` | Required | `Provided` or `Missing` |
| `rationale` | Optional | Text |
| `evidence_ids` | Optional | Evidence references |
| `created_at_utc` | Required | UTC timestamp |

Unique constraint: `(proposal_id, alternative_id, criterion_id)`.

### HumanMCDARevision

Human-modified values are retained separately from the original agent proposal and the immutable approved snapshot. HumanMCDARevision uses typed, revision-specific entity snapshots rather than mutating proposal entities.

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `source_proposal_id` | Required | Foreign key |
| `approval_record_id` | Required | Foreign key |
| `calculation_method` | Required | Initially `WeightedSum` |
| `normalization_method` | Required | Revision-specific fixed-scale method |
| `reviewer_id` | Required | Stable reviewer identifier |
| `reviewer_role` | Required | Stable role at revision time |
| `created_at_utc` | Required | UTC timestamp |
| `status` | Required | Active or Superseded |

Typed revision entities preserve exact human changes:

- **HumanRevisionCriterion:** revision ID, approved/modified criterion key, name, description, direction, weight, fixed scale minimum, fixed scale maximum and scale validity status.
- **HumanRevisionAlternativeScore:** revision ID, strategic alternative ID, revised criterion key, decimal revised score, missing-score indicator, evidence references and rationale.

Each revision criterion's weights sum to 1.0. The original `MCDAProposal`, `MCDACriterion` and `AlternativeScore` entities remain unchanged.

### ApprovedMCDA

Immutable snapshot of the human-approved MCDA inputs. This entity is the only valid ranking input.

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `decision_request_id` | Required | Foreign key |
| `source_proposal_id` | Required | Foreign key |
| `revision_id` | Optional | Foreign key to `HumanMCDARevision` |
| `approval_record_id` | Required | Unique foreign key |
| `calculation_method` | Required | `WeightedSum` for the initial implementation |
| `normalization_method` | Required | Approved fixed-scale 0–1 normalization |
| `approved_at_utc` | Required | UTC timestamp |
| `reviewer_id` | Required | Stable reviewer identifier |
| `reviewer_role` | Required | Stable role at approval time |
| `input_hash` | Required | Hash of canonical approved inputs |
| `status` | Required | Approved, Superseded or Invalidated |
| `alternative_ids` | Required | Immutable UUID collection containing every alternative included in the approved evaluation; at least one entry, with no duplicates |

The approved snapshot contains no live references to mutable proposal values.

`alternative_ids` is the complete alternative universe for the approved evaluation. It must not be inferred from the approved score collection. Every `ApprovedAlternativeScore.alternative_id` must reference an alternative present in `alternative_ids`; a score for an unlisted alternative is invalid. An alternative may be listed in `alternative_ids` without any score records and remains a valid snapshot entry for the future engine to identify and block.

Every approved alternative is evaluated against every approved criterion. A score record may have `score_status = Missing`, or its `(alternative_id, criterion_key)` record may be absent. Both cases block formal ranking for that affected alternative. The engine must not replace Missing or absent scores with zero and must not redistribute criterion weights to compensate.

An alternative with no score records must still appear in the deterministic calculation result as a blocked alternative.

Snapshot criteria and scores are separate entities:

- `ApprovedMCDACriterion`: approved criterion key, name, description, direction, weight, fixed scale minimum, fixed scale maximum and scale validity status. The weights sum to 1.0.
- `ApprovedAlternativeScore`: approved alternative ID, approved criterion key, decimal approved score, score status (`Provided` or `Missing`), evidence references and rationale.

For `ApprovedMCDACriterion.scale_validity_status`, exactly `"Valid"` is the sole recognised value that permits a criterion to proceed to MCDA evaluation. The comparison is exact and case-sensitive. `"Invalid"`, `"valid"`, `"VALID"`, unknown values, and any other value block the affected alternative. The engine must report `InvalidScaleValidityStatus` for any value other than exactly `"Valid"`. The approved snapshot value must not be silently normalized or modified. The engine must also defensively retain the fixed-scale validity check `fixed_maximum > fixed_minimum`.

### MCDAResult

The deterministic weighted-sum engine creates a result only from an `ApprovedMCDA` identifier.

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `approved_mcda_id` | Required | Unique foreign key for the immutable input snapshot |
| `engine_version` | Required | Deterministic engine version |
| `calculation_method` | Required | `WeightedSum` and version |
| `alternative_ranking` | Required | Ordered ranking collection |
| `calculation_timestamp_utc` | Required | UTC timestamp |
| `input_hash` | Required | Hash matching `ApprovedMCDA.input_hash` |
| `status` | Required | Calculated, Invalidated or Superseded |

Each ranking item includes alternative ID, weighted score, rank and tie-handling value. Equal scores receive equal ranks. Rank progression uses competition ranking, for example scores 90, 90, 80 produce ranks 1, 1, 3.

The engine interface accepts `approved_mcda_id` only. A proposal, criterion or alternative score ID is insufficient for formal ranking.

## Recommendations and human decisions

### DecisionRecommendation

A recommendation is an evidence-supported proposed outcome prepared by the system. It is distinct from the human's final decision.

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `decision_request_id` | Required | Foreign key |
| `workflow_execution_id` | Required | Foreign key |
| `recommended_alternative_id` | Optional | Foreign key when an alternative is recommended |
| `summary` | Required | Text |
| `rationale` | Required | Text |
| `mcda_result_id` | Optional | Foreign key to the deterministic ranking used |
| `risk_ids` | Optional | Referenced risk records |
| `evidence_ids` | Optional | Referenced evidence records |
| `limitations` | Optional | Text |
| `status` | Required | Draft, Prepared, AwaitingReview, ApprovedAsRecommendation, Rejected, Superseded |
| `prepared_by` | Required | Agent execution or controlled preparer identifier |
| `created_at_utc` | Required | UTC timestamp |
| `recommendation_approval_id` | Optional | Foreign key to `ApprovalRecord` |

### FinalHumanDecision

The final human decision is separate from `DecisionRecommendation` and records what a reviewer chose, rather than what the system recommended.

| Field | Requirement | Constraints |
|---|---|---|
| `id` | Required | UUID |
| `decision_request_id` | Required | Foreign key |
| `recommendation_id` | Optional | Foreign key to the reviewed recommendation |
| `selected_alternative_id` | Optional | Foreign key; required for an alternative selection |
| `decision_outcome` | Required | Approved, ApprovedWithConditions, Deferred, Rejected or Escalated |
| `reviewer_id` | Required | Stable reviewer identity |
| `reviewer_role` | Required | Stable role at decision time |
| `approval_record_id` | Required | Foreign key |
| `rationale` | Required | Text |
| `conditions` | Optional | Structured conditions |
| `decided_at_utc` | Required | UTC timestamp |
| `status` | Required | Final, Superseded |

A final human decision may differ from the system recommendation. The relationship and any discrepancy must remain explicit. The model preserves reviewer ID and role, UTC decision time, rationale and structured conditions.

## Entity relationships

```mermaid
erDiagram
    DECISION_REQUEST ||--|| DECISION_CONTEXT : has
    DECISION_REQUEST ||--o| MARKET_EXPANSION_DETAILS : category_extension
    DECISION_REQUEST ||--|{ STRATEGIC_ALTERNATIVE : considers
    DECISION_REQUEST ||--o{ EVIDENCE_RECORD : has
    DECISION_REQUEST ||--o{ RISK_RECORD : has
    DECISION_REQUEST ||--o{ WORKFLOW_EXECUTION : runs
    DECISION_REQUEST ||--o{ MCDA_PROPOSAL : receives
    DECISION_REQUEST ||--o{ APPROVED_MCDA : approves
    DECISION_REQUEST ||--o{ APPROVAL_RECORD : records
    DECISION_REQUEST ||--o{ DECISION_RECOMMENDATION : prepares
    DECISION_REQUEST ||--o{ FINAL_HUMAN_DECISION : decides

    MARKET_EXPANSION_DETAILS ||--|{ TARGET_MARKET : includes
    MARKET_EXPANSION_DETAILS ||--o{ MARKET_ASSUMPTION : has
    TARGET_MARKET ||--o{ COMPETITOR_OBSERVATION : observes
    TARGET_MARKET ||--o{ PARTNERSHIP_INFORMATION : may_use
    TARGET_MARKET ||--o{ ESTIMATED_ENTRY_COST : estimates

    WORKFLOW_EXECUTION ||--o{ AGENT_EXECUTION : invokes
    WORKFLOW_EXECUTION ||--o{ TOOL_CALL_EVENT : audits
    WORKFLOW_EXECUTION ||--o{ APPROVAL_RECORD : checkpoints
    AGENT_EXECUTION ||--o{ TOOL_CALL_EVENT : performs

    MCDA_PROPOSAL ||--|{ MCDA_CRITERION : proposes
    MCDA_PROPOSAL ||--|{ ALTERNATIVE_SCORE : proposes
    MCDA_PROPOSAL ||--o| HUMAN_MCDA_REVISION : is_modified_by
    HUMAN_MCDA_REVISION ||--|| APPROVAL_RECORD : is_recorded_by
    HUMAN_MCDA_REVISION ||--o| APPROVED_MCDA : produces

    APPROVED_MCDA ||--|{ APPROVED_MCDA_CRITERION : snapshots
    APPROVED_MCDA ||--|{ APPROVED_ALTERNATIVE_SCORE : snapshots
    APPROVED_MCDA ||--|| MCDA_RESULT : calculates

    DECISION_RECOMMENDATION ||--o| MCDA_RESULT : supports
    DECISION_RECOMMENDATION ||--o{ RISK_RECORD : considers
    DECISION_RECOMMENDATION ||--o{ EVIDENCE_RECORD : cites
    DECISION_RECOMMENDATION ||--o| APPROVAL_RECORD : approval
    DECISION_RECOMMENDATION ||--o| FINAL_HUMAN_DECISION : is_reviewed_by

    HUMAN_MCDA_REVISION ||--|{ HUMAN_REVISION_CRITERION : defines
    HUMAN_MCDA_REVISION ||--|{ HUMAN_REVISION_ALTERNATIVE_SCORE : defines
```

### Relationship descriptions

- `DecisionRequest.category_id` references the category registry and identifies which category-specific extension is valid.
- `MarketExpansionDetails` has a unique 1:1 relationship with a market-expansion `DecisionRequest`.
- A market-expansion request has 1..N target markets. Each target market has optional competitor observations, partnership information and estimated costs.
- A target market may relate to 0..N market assumptions; assumptions may also be request-level through a null `target_market_id`.
- Evidence is associated with the decision and may be linked by risks, market facts, costs and recommendation records.
- Workflow executions own agent executions and tool-call event records. The workflow, agent executions and separate tool events provide execution provenance.
- An agent proposes MCDA inputs in `MCDAProposal`, its criterion and score entities. A human revision is preserved independently.
- `ApprovedMCDA` is an immutable snapshot that includes approved criteria and approved alternative scores. It is the only input for `MCDAResult`.
- `ApprovalRecord` is linked to the target entity and may link an MCDA revision or recommendation.
- `DecisionRecommendation` records the system's proposed outcome. `FinalHumanDecision` records the separate human outcome.
- Status transitions supersede or invalidate records; entities are not deleted.

## R1–R8 mapping

### R1 — Structured workflow

**Requirement:** Structured workflow covering context interpretation, evidence analysis, risk identification and assessment, strategic-alternative evaluation and recommendation preparation.

**Model support:** `DecisionContext`, `EvidenceRecord`, `RiskRecord`, `StrategicAlternative`, `WorkflowExecution`, `DecisionRecommendation`, `ApprovalRecord` and stage-oriented workflow execution records represent the full workflow. Stage state and `WorkflowExecution.status` establish the ordered process boundary.

### R2 — Authorised evidence and provenance

**Requirement:** Use authorised information sources and preserve evidence provenance; distinguish retrieved facts, calculated values, assumptions and generated interpretations.

**Model support:** `EvidenceRecord.evidence_type` separates retrieved facts, synthetic data, user assumptions, calculated values and generated interpretations. `source_reference`, `source_type`, `source_owner`, `is_authorised`, `content_hash`, timestamps and reporting periods preserve provenance and temporal scope.

### R3 — Risks and strategic alternatives

**Requirement:** Represent risks and strategic alternatives using defined structures. Agents propose MCDA criteria, weights and scores, subject to human review and approval before formal ranking.

**Model support:** `RiskRecord` and `StrategicAlternative` provide governed structures. `MCDAProposal`, `MCDACriterion`, `AlternativeScore`, `HumanMCDARevision` and `ApprovedMCDA` preserve separate proposal, revision and approval states. Formal ranking requires an approved snapshot.

### R4 — Deterministic tools and checks

**Requirement:** Use specialised tools or deterministic functions for calculations and formal checks where appropriate.

**Model support:** `CalculatedValue` evidence, `EstimatedEntryCost.calculation_method`, `ToolCallEvent` and `MCDAResult` bind deterministic outputs to function/tool versions and inputs. `MCDAResult` is produced only from `ApprovedMCDA`.

### R5 — Agent limitation

**Requirement:** Limit agent roles, tool permissions, task scope and stopping conditions.

**Model support:** `AgentExecution` records role, scope, permission snapshots and stopping reasons. `ToolCallEvent` provides explicit tool invocation and rejection records. `WorkflowExecution.status` and stopping reason bound execution.

### R6 — Human checkpoints

**Requirement:** Include human checkpoints for material uncertainties, risk review, MCDA approval and final recommendation review.

**Model support:** `ApprovalRecord.checkpoint` covers uncertainty, risk review, MCDA approval and final recommendation review. `ApprovalRecord.action`, reviewer identity and role, timestamp and value snapshots record the review. `FinalHumanDecision` is separate from recommendation approval.

### R7 — Intermediate and audit records

**Requirement:** Record intermediate outputs, tool calls, evidence, errors and approval events.

**Model support:** Workflow and agent executions, separate tool-call events, evidence, risk records, MCDA revisions/snapshots, recommendations and approval records preserve an auditable chain. Status transitions and superseding identifiers prevent deletion from obscuring history.

### R8 — Evaluation

**Requirement:** Evaluate against a defined baseline using common scenarios and measures for efficiency, recommendation quality, risk identification, consistency and constraint adherence.

**Model support:** Stable decision requests, typed evidence, immutable approvals, MCDA snapshots, risks and recommendation outcomes provide common structures for comparable scenarios and baselines. The evaluation subsystem can link test scenarios and result sets to these entities without embedding evaluation data in the generic request.

## Constraints and invariants

1. `DecisionRequest.category_id` must exist in the controlled category registry.
2. Category-specific entities must match the registered category.
3. `DecisionRequest` must not contain category-specific fields.
4. Evidence with `is_authorised = false` cannot be treated as authorised evidence for formal conclusions.
5. A ranking result is forbidden without an approved MCDA snapshot.
6. Agent-proposed criteria and scores cannot be mutated into approval snapshots; approved values are copied or revision-specific snapshots.
7. Human-modified MCDA values must remain distinct from the original proposal and the approval snapshot.
8. Approved weights sum to 1.0.
9. Equal MCDA scores receive equal ranks using competition ranking.
10. A final human decision is distinct from a system recommendation.
11. `ApprovalRecord.reviewer_id` and `reviewer_role` are required.
12. Approval snapshots are immutable.
13. Status transitions replace deletion.
14. Target-market market size and pricing values use an explicit decimal amount and ISO 4217 currency.
15. Qualitative probability and impact states must support `Unknown` and `InsufficientEvidence`.
16. `ApprovalRecord.snapshot_hash` is required for approved/modified snapshot integrity.
17. Evidence, tool-call and approved-MCDA hashes use their explicitly defined canonical JSON boundaries and SHA-256.
18. Ranking must use fixed criterion scales, fail on missing/out-of-range/invalid inputs and never replace missing scores with zero.
19. `MarketExpansionDetails` is required for every `DecisionRequest.category_id = market_expansion`; the general category-extension relationship remains 0..1 until a category-specific invariant is satisfied.

## Prototype redaction and retention policy

The prototype retains evidence and audit records only for synthetic/public data or data that is explicitly authorised for prototype use.

- Secrets, credentials, private keys, access tokens and sensitive personal data must not be stored in evidence payloads or audit text.
- Sensitive payload fields must be redacted before persistence. Store a stable redaction reference or allowlisted summary and preserve the original only in an external authorised source.
- Public and synthetic data may be retained for reproducible prototype evaluation.
- Explicitly authorised internal data may be retained only within the approved prototype scope and sensitivity classification.
- Audit records such as workflow events, tool calls, approvals and integrity hashes must be preserved as audit evidence even if a corresponding payload is redacted or superseded.
- Invalidation is controlled: mark affected data and outputs `Superseded`, `Rejected` or `Invalidated`; do not delete audit history to conceal an update.
- This is a minimum prototype policy, not a claim of compliance with a complete enterprise retention or regulatory regime. Regulatory, contractual and longer-term deletion schedules remain unresolved.

## Recommendation and final decision workflow

Recommendation preparation, human recommendation review and final human decision are distinct stages:

1. **Recommendation preparation:** an authorised workflow/agent prepares `DecisionRecommendation` from the approved MCDA result, risk records and cited evidence. The result is initially `Draft` or `Prepared`, not a final decision.
2. **Human recommendation review:** a reviewer uses `ApprovalRecord.checkpoint = FinalRecommendationReview` to approve, modify, reject, defer or escalate the prepared recommendation. Recommendation approval records the reviewer, role, timestamp, rationale/comment and approved/modified snapshot.
3. **Final human decision:** a separately identified decision-maker creates `FinalHumanDecision` with the selected alternative or no alternative, decision outcome, reviewer ID and role, UTC timestamp, rationale and conditions.

Approving a recommendation does not authorise execution. It grants no authority to spend funds, enter a market, execute a contract or perform operational actions. The final human decision may approve, differ from or reject the recommendation.
