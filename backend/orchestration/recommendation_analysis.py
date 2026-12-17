"""Scoped recommendation preparation; never a decision, approval or execution.

Assessments are caller assertions, not independently verified facts. Canonical
snapshot hashes bind reviewed MCDA values but do not authenticate the reviewer.
The M2 repository does not provide authorization or compare-and-swap writes.
"""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from backend.application.decision_request_service import AggregateValidationFailure, DecisionRequestService
from backend.application.validation_service import DecisionRequestAggregateInput
from backend.calculations.mcda_engine import DeterministicMCDAEngine, InMemoryApprovedMCDAResolver
from backend.domain.common import (
    AssessmentState, DecisionContextStatus, FrozenBaseModel, RiskStatus, StrategicAlternativeStatus,
    UTCDateTime, UUIDValue,
)
from backend.domain.evidence import EvidenceStatus, EvidenceType
from backend.domain.mcda import MCDARankingStatus, MCDAResultStatus
from backend.domain.recommendation import DecisionRecommendation, DecisionRecommendationStatus
from backend.domain.workflow import AgentExecutionStatus, WorkflowStatus
from backend.orchestration.contracts import AgentContract, ExecutionContext
from backend.orchestration.mcda_binding import (
    approved_input_hash,
    approval_snapshot_hash,
    bound_approved_values,
)
from backend.orchestration.mcda_review import _check_review, _one


TASK_SCOPE = "Prepare a governed recommendation from approved MCDA"


class RecommendationAnalysisError(ValueError):
    """The supplied material fails the recommendation boundary."""


class ConstraintOutcome(StrEnum):
    SATISFIED = "Satisfied"
    VIOLATED = "Violated"
    UNRESOLVED = "Unresolved"


class RiskReviewOutcome(StrEnum):
    REVIEWED = "Reviewed"
    NO_IDENTIFIED_RISKS = "NoIdentifiedRisks"
    UNRESOLVED = "Unresolved"


class ConstraintAssessment(FrozenBaseModel):
    context_id: UUIDValue
    constraint_index: int = Field(ge=0)
    alternative_id: UUIDValue
    outcome: ConstraintOutcome
    rationale: str = Field(min_length=1)

    @field_validator("rationale")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("rationale must not be blank")
        return value


class RecommendationAnalysisInput(FrozenBaseModel):
    approved_mcda_id: UUIDValue
    mcda_result_id: UUIDValue
    recommendation_id: UUIDValue
    created_at_utc: UTCDateTime
    context_ids: tuple[UUIDValue, ...] = ()
    evidence_ids: tuple[UUIDValue, ...] = ()
    risk_ids: tuple[UUIDValue, ...] = ()
    constraint_review_complete: bool = False
    constraint_assessments: tuple[ConstraintAssessment, ...] = ()
    risk_review: RiskReviewOutcome = RiskReviewOutcome.UNRESOLVED
    risk_review_rationale: str | None = None

    @field_validator("risk_review_rationale")
    @classmethod
    def nonblank_rationale(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("risk review rationale must not be blank")
        return value

    @model_validator(mode="after")
    def unique_references(self) -> RecommendationAnalysisInput:
        for field in ("context_ids", "evidence_ids", "risk_ids"):
            values = getattr(self, field)
            if len(values) != len(set(values)):
                raise ValueError(f"Duplicate {field}")
        keys = [(x.context_id, x.constraint_index, x.alternative_id) for x in self.constraint_assessments]
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate constraint assessments")
        return self


class RecommendationAnalysisResult(FrozenBaseModel):
    approved_mcda_id: UUIDValue
    mcda_result_id: UUIDValue
    context_ids: tuple[UUIDValue, ...]
    evidence_ids: tuple[UUIDValue, ...]
    risk_ids: tuple[UUIDValue, ...]
    preferred_alternative_id: UUIDValue | None = None
    recommendation: DecisionRecommendation | None = None
    blockers: tuple[str, ...] = ()
    limitations: tuple[str, ...]
    requires_human_review: bool = True


class GovernedRecommendationAnalysis:
    """Analyze explicitly selected aggregate records; optionally attach via M2."""

    contract = AgentContract(
        agent_id="enterprise-recommendation-analyzer",
        role="RecommendationAnalyzer",
        responsibility="Prepare a scoped recommendation for human review",
        permitted_capabilities=("analyze_recommendation",),
        permitted_tool_ids=(),
    )

    def __init__(self, decision_requests: DecisionRequestService) -> None:
        self._requests = decision_requests

    def _load(self, request_id: UUID) -> DecisionRequestAggregateInput:
        aggregate = DecisionRequestAggregateInput.model_validate(self._requests.get_by_id(request_id).model_dump())
        report = self._requests.validation_service.validate(aggregate)
        if not report.is_valid:
            raise AggregateValidationFailure(report)
        return aggregate

    def analyze(self, context: ExecutionContext, input: RecommendationAnalysisInput) -> RecommendationAnalysisResult:
        context = ExecutionContext.model_validate(context.model_dump())
        input = RecommendationAnalysisInput.model_validate(input.model_dump())
        return self._analyze(self._load(context.decision_request_id), context, input)

    def attach(self, context: ExecutionContext, input: RecommendationAnalysisInput) -> RecommendationAnalysisResult:
        context = ExecutionContext.model_validate(context.model_dump())
        input = RecommendationAnalysisInput.model_validate(input.model_dump())
        aggregate = self._load(context.decision_request_id)
        result = self._analyze(aggregate, context, input)
        if result.recommendation is None:
            return result
        if any(item.id == input.recommendation_id for item in aggregate.recommendations):
            raise RecommendationAnalysisError("Duplicate recommendation ID")
        data = aggregate.model_dump()
        data["recommendations"] = aggregate.recommendations + (result.recommendation,)
        updated = DecisionRequestAggregateInput.model_validate(data)
        self._requests.replace_aggregate(context.decision_request_id, updated)
        return result

    def _analyze(self, aggregate: DecisionRequestAggregateInput, context: ExecutionContext,
                 input: RecommendationAnalysisInput) -> RecommendationAnalysisResult:
        if (context.agent_id != self.contract.agent_id or context.agent_role != self.contract.role
                or context.task_scope != TASK_SCOPE):
            raise PermissionError("Agent identity, role or task scope does not match the contract")
        if not set(self.contract.permitted_capabilities).issubset(context.allowed_capabilities):
            raise PermissionError("Missing agent capability")
        if not set(input.context_ids).issubset(context.context_ids):
            raise PermissionError("Context reference is outside execution scope")
        if not set(input.evidence_ids).issubset(context.evidence_ids):
            raise PermissionError("Evidence reference is outside execution scope")
        workflow = _one(aggregate.workflows, context.workflow_execution_id, "workflow")
        agent = _one(aggregate.agents, context.agent_execution_id, "agent")
        if (context.decision_request_id != aggregate.request.id
            or workflow.decision_request_id != aggregate.request.id
                or agent.workflow_execution_id != workflow.id or agent.agent_role != context.agent_role
                or agent.task_scope != context.task_scope):
            raise RecommendationAnalysisError("Execution chain is outside the request or task scope")
        if workflow.status != WorkflowStatus.RUNNING or agent.status != AgentExecutionStatus.RUNNING:
            raise RecommendationAnalysisError("Recommendation workflow and agent must be running")

        snapshot = _one(aggregate.approved_mcdas, input.approved_mcda_id, "snapshot")
        result = _one(aggregate.mcda_results, input.mcda_result_id, "result")
        proposal = _one(aggregate.mcda_proposals, snapshot.source_proposal_id, "proposal")
        approval = _one(aggregate.approvals, snapshot.approval_record_id, "approval")
        revision = (_one(aggregate.mcda_revisions, snapshot.revision_id, "revision")
                    if snapshot.revision_id is not None else None)
        _check_review(aggregate.request.id, proposal, approval, revision, snapshot)
        if snapshot.input_hash != approved_input_hash(snapshot):
            raise RecommendationAnalysisError("Approved MCDA input hash is not canonical")
        if approval.approved_values != bound_approved_values(snapshot):
            raise RecommendationAnalysisError("Canonical approval values do not bind this approved snapshot")
        if approval.snapshot_hash != approval_snapshot_hash(snapshot, approval):
            raise RecommendationAnalysisError("Canonical approval envelope hash does not match")
        if result.approved_mcda_id != snapshot.id or result.input_hash != snapshot.input_hash:
            raise RecommendationAnalysisError("Result source or input hash does not match snapshot")
        if result.status != MCDAResultStatus.CALCULATED:
            raise RecommendationAnalysisError("Result is not calculated and current")
        engine = DeterministicMCDAEngine(
            InMemoryApprovedMCDAResolver({snapshot.id: snapshot}),
            id_factory=lambda: result.id, timestamp_factory=lambda: result.calculation_timestamp_utc,
        )
        if engine.calculate(snapshot.id) != result:
            raise RecommendationAnalysisError("Result differs from deterministic snapshot calculation")

        contexts = tuple(_one(aggregate.contexts, id_, "context") for id_ in input.context_ids)
        evidence = tuple(_one(aggregate.evidence_records, id_, "evidence") for id_ in input.evidence_ids)
        risks = tuple(_one(aggregate.risks, id_, "risk") for id_ in input.risk_ids)
        if any(item.status != DecisionContextStatus.ACTIVE for item in contexts):
            raise RecommendationAnalysisError("Only active contexts are eligible")
        if any(item.status != EvidenceStatus.CURRENT for item in evidence):
            raise RecommendationAnalysisError("Only current evidence is eligible")
        if any(item.status == RiskStatus.SUPERSEDED for item in risks):
            raise RecommendationAnalysisError("Superseded risks are not eligible")
        alternatives = tuple(_one(aggregate.alternatives, id_, "alternative") for id_ in snapshot.alternative_ids)

        blockers: list[str] = []
        if not contexts or set(input.context_ids) != {x.id for x in aggregate.contexts if x.status == DecisionContextStatus.ACTIVE}:
            blockers.append("Active context scope is absent or incomplete.")
        if set(input.risk_ids) != {x.id for x in aggregate.risks if x.status != RiskStatus.SUPERSEDED}:
            blockers.append("Risk scope is incomplete.")
        if any(x.status in (StrategicAlternativeStatus.REJECTED, StrategicAlternativeStatus.SUPERSEDED) for x in alternatives):
            blockers.append("An approved-snapshot alternative is no longer eligible.")
        if not evidence:
            blockers.append("No supporting evidence was explicitly supplied.")
        referenced_evidence = {id_ for score in snapshot.alternative_scores for id_ in score.evidence_ids}
        referenced_evidence.update(id_ for risk in risks for id_ in (risk.evidence_ids or ()))
        if not referenced_evidence.issubset(input.evidence_ids):
            blockers.append("Score or risk evidence is absent from the explicitly supplied scope.")

        top = [item for item in result.alternative_ranking if item.rank == 1]
        ranks = [item.rank for item in result.alternative_ranking]
        has_ties = len(ranks) != len(set(ranks))
        winner = (top[0].alternative_id if result.ranking_status == MCDARankingStatus.COMPLETE
                  and len(top) == 1 and not has_ties else None)
        if winner is None:
            blockers.append("The ranking is partial, unavailable or contains ties.")
        expected = {(c.id, i, winner) for c in contexts for i in range(len(c.constraints))} if winner else set()
        actual = {(a.context_id, a.constraint_index, a.alternative_id) for a in input.constraint_assessments}
        if (not input.constraint_review_complete or actual != expected
                or any(a.outcome != ConstraintOutcome.SATISFIED for a in input.constraint_assessments)):
            blockers.append("Constraint review is incomplete, unresolved or violated.")
        if (not input.risk_review_rationale or
                (risks and input.risk_review != RiskReviewOutcome.REVIEWED) or
                (not risks and input.risk_review != RiskReviewOutcome.NO_IDENTIFIED_RISKS) or
                any(r.status not in (RiskStatus.ACCEPTED, RiskStatus.MITIGATED, RiskStatus.CLOSED)
                    or r.probability_state != AssessmentState.ASSESSED
                    or r.impact_state != AssessmentState.ASSESSED for r in risks)):
            blockers.append("Risk review is absent, inconsistent or contains unresolved risks.")

        limitations = [
            "Human review is required; this is not a decision, approval or execution.",
            "Constraint and risk reviews are caller assertions, not independently verified.",
            "Evidence references do not establish relevance, truth or payload integrity.",
            "Snapshot input hash is compared, not independently recomputed or authenticated.",
            "Analysis covers only the explicitly supplied scope; completeness beyond the aggregate is unknown.",
        ]
        if any(x.evidence_type != EvidenceType.RETRIEVED_FACT or not x.is_authorised for x in evidence):
            limitations.append("Some evidence is not an authorised retrieved fact.")
        recommendation = None
        if not blockers and winner is not None:
            assessments = "; ".join(
                f"context {a.context_id} constraint {a.constraint_index}: {a.outcome.value} ({a.rationale})"
                for a in input.constraint_assessments
            ) or "Caller reports constraint review complete; no constraints in supplied active contexts."
            rationale = (f"Unique first rank in deterministic result {result.id} from approved snapshot {snapshot.id}. "
                         f"Caller constraint assessments: {assessments}. Caller risk review: "
                         f"{input.risk_review.value} ({input.risk_review_rationale}).")
            limitations.append("Context scope: " + ", ".join(
                f"{item.id} version {item.version} ({item.status.value})" for item in contexts
            ))
            limitations.append(f"Recommendation agent execution: {agent.id}.")
            recommendation = DecisionRecommendation(
                id=input.recommendation_id, decision_request_id=aggregate.request.id,
                workflow_execution_id=workflow.id, recommended_alternative_id=winner,
                summary="A uniquely ranked alternative is presented for human review.",
                rationale=rationale, mcda_result_id=result.id, risk_ids=input.risk_ids,
                evidence_ids=input.evidence_ids, limitations=" ".join(limitations),
                status=DecisionRecommendationStatus.AWAITING_REVIEW,
                prepared_by=context.agent_id, created_at_utc=input.created_at_utc,
            )
        return RecommendationAnalysisResult(
            approved_mcda_id=snapshot.id, mcda_result_id=result.id, context_ids=input.context_ids,
            evidence_ids=input.evidence_ids, risk_ids=input.risk_ids,
            preferred_alternative_id=winner if not blockers else None,
            recommendation=recommendation, blockers=tuple(blockers), limitations=tuple(limitations),
        )