"""Bounded alternative preparation from explicitly supplied candidate material.

Evidence references identify records; they do not prove a claim. This module
does not determine constraint compliance, rank options, or approve decisions.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, field_validator, model_validator

from backend.domain.common import (
    DecisionContextStatus,
    FrozenBaseModel,
    StrategicAlternativeSourceType,
    StrategicAlternativeStatus,
    UTCDateTime,
    UUIDValue,
)
from backend.domain.decision import DecisionContext, DecisionRequest, StrategicAlternative
from backend.domain.evidence import EvidenceRecord, EvidenceStatus, EvidenceType
from backend.domain.workflow import AgentExecution, WorkflowExecution
from backend.orchestration.contracts import AgentContract, ExecutionContext


TASK_SCOPE = "Prepare and evaluate supplied strategic alternatives"


class AssessmentBasis(StrEnum):
    """The origin of a supplied assessment, not a verification of its truth."""

    REPORTED = "Reported"
    HYPOTHESIS = "Hypothesis"


class CandidateAssessment(FrozenBaseModel):
    aspect: str = Field(min_length=1)
    assessment: str = Field(min_length=1)
    basis: AssessmentBasis
    evidence_ids: tuple[UUIDValue, ...] = ()
    uncertainties: tuple[str, ...] = ()

    @field_validator("aspect", "assessment")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("assessment text must not be blank")
        return value

    @field_validator("uncertainties")
    @classmethod
    def nonblank_uncertainties(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if any(not value.strip() for value in values):
            raise ValueError("uncertainties must not be blank")
        return values

    @model_validator(mode="after")
    def unique_references(self) -> CandidateAssessment:
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("assessment evidence IDs must be unique")
        return self


class AlternativeCandidate(FrozenBaseModel):
    """A caller supplies identity, content and any qualitative assessments."""

    id: UUIDValue
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    assessments: tuple[CandidateAssessment, ...] = ()

    @field_validator("name", "description")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("candidate text must not be blank")
        return value


class AlternativeAnalysisInput(FrozenBaseModel):
    request: DecisionRequest
    workflow: WorkflowExecution
    agent_execution: AgentExecution
    contexts: tuple[DecisionContext, ...] = ()
    evidence_records: tuple[EvidenceRecord, ...] = ()
    candidates: tuple[AlternativeCandidate, ...] = ()
    created_at_utc: UTCDateTime


class EvidenceReference(FrozenBaseModel):
    evidence_id: UUIDValue
    evidence_type: EvidenceType
    status: EvidenceStatus
    explicitly_authorised: bool
    source_reference: str
    limitations: tuple[str, ...]


class QualitativeAssessment(FrozenBaseModel):
    aspect: str
    assessment: str
    basis: AssessmentBasis
    evidence: tuple[EvidenceReference, ...] = ()
    uncertainties: tuple[str, ...] = ()


class ConstraintConsideration(FrozenBaseModel):
    context_id: UUIDValue
    context_version: int
    context_status: DecisionContextStatus
    constraint: str
    # No interpretation of free text can establish compliance here.
    compliance: str = "Not assessed"


class AlternativeEvaluation(FrozenBaseModel):
    alternative_id: UUIDValue
    assessments: tuple[QualitativeAssessment, ...] = ()
    constraints: tuple[ConstraintConsideration, ...] = ()
    uncertainties: tuple[str, ...] = ()


class AlternativeAnalysisResult(FrozenBaseModel):
    alternatives: tuple[StrategicAlternative, ...] = ()
    evaluations: tuple[AlternativeEvaluation, ...] = ()
    requires_human_review: bool = True


class AlternativeAnalysisAgent:
    contract = AgentContract(
        agent_id="enterprise-alternative-analyzer",
        role="AlternativeAnalyzer",
        responsibility="Prepare and qualitatively evaluate only supplied candidates",
        permitted_capabilities=("analyze_strategic_alternatives",),
        permitted_tool_ids=(),
    )

    def analyze(
        self, context: ExecutionContext, input: AlternativeAnalysisInput,
    ) -> AlternativeAnalysisResult:
        # Revalidate nested mutable domain models and model_copy/model_construct inputs.
        context = ExecutionContext.model_validate(context.model_dump())
        input = AlternativeAnalysisInput.model_validate(input.model_dump())
        self._validate_scope(context, input)

        evidence_by_id = {record.id: record for record in input.evidence_records}
        constraints = tuple(
            ConstraintConsideration(
                context_id=item.id, context_version=item.version,
                context_status=item.status, constraint=constraint,
            )
            for item in input.contexts for constraint in item.constraints
        )
        alternatives: list[StrategicAlternative] = []
        evaluations: list[AlternativeEvaluation] = []
        for candidate in input.candidates:
            alternative = StrategicAlternative(
                id=candidate.id, decision_request_id=input.request.id,
                name=candidate.name, description=candidate.description,
                status=StrategicAlternativeStatus.PROPOSED,
                source_type=StrategicAlternativeSourceType.AGENT_GENERATED,
                source_execution_id=input.agent_execution.id,
                created_at_utc=input.created_at_utc,
            )
            assessments = tuple(
                QualitativeAssessment(
                    aspect=item.aspect, assessment=item.assessment, basis=item.basis,
                    evidence=tuple(_reference(evidence_by_id[id_]) for id_ in item.evidence_ids),
                    uncertainties=item.uncertainties,
                )
                for item in candidate.assessments
            )
            uncertainties = [
                "Candidate and assessments are supplied claims, not independently verified.",
                "Evidence references do not establish that a claim is supported.",
            ]
            if not candidate.assessments:
                uncertainties.append("No qualitative assessments were supplied.")
            if not constraints:
                uncertainties.append("No constraints were supplied; compliance is unknown.")
            else:
                uncertainties.append("Constraint applicability and compliance require human review.")
            alternatives.append(alternative)
            evaluations.append(AlternativeEvaluation(
                alternative_id=alternative.id, assessments=assessments,
                constraints=constraints, uncertainties=tuple(uncertainties),
            ))
        return AlternativeAnalysisResult(
            alternatives=tuple(alternatives), evaluations=tuple(evaluations),
        )

    def _validate_scope(self, context: ExecutionContext, input: AlternativeAnalysisInput) -> None:
        if context.agent_id != self.contract.agent_id or context.agent_role != self.contract.role:
            raise PermissionError("Agent identity or role does not match the contract")
        if context.task_scope != TASK_SCOPE:
            raise PermissionError("Task is outside the alternative analysis scope")
        if not set(self.contract.permitted_capabilities).issubset(context.allowed_capabilities):
            raise PermissionError("Missing agent capability")
        if not set(self.contract.permitted_tool_ids).issubset(context.allowed_tool_ids):
            raise PermissionError("Missing tool permission")
        if context.decision_request_id != input.request.id:
            raise ValueError("Execution context belongs outside the request")
        if (input.workflow.id != context.workflow_execution_id
                or input.workflow.decision_request_id != input.request.id):
            raise ValueError("Workflow does not match the request and execution context")
        if (input.agent_execution.id != context.agent_execution_id
                or input.agent_execution.workflow_execution_id != input.workflow.id
                or input.agent_execution.agent_role != context.agent_role
                or input.agent_execution.task_scope != context.task_scope):
            raise ValueError("Agent execution does not match the execution context and workflow")

        for items, label in ((input.contexts, "context"), (input.evidence_records, "evidence")):
            ids = [item.id for item in items]
            if len(set(ids)) != len(ids):
                raise ValueError(f"Duplicate {label} IDs")
            if any(item.decision_request_id != input.request.id for item in items):
                raise ValueError(f"{label.capitalize()} belongs outside the request")
        if not {item.id for item in input.contexts}.issubset(context.context_ids):
            raise PermissionError("Context reference is outside the execution scope")
        if not {item.id for item in input.evidence_records}.issubset(context.evidence_ids):
            raise PermissionError("Evidence reference is outside the execution scope")
        ids = [item.id for item in input.candidates]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate candidate IDs")
        supplied_evidence_ids = {item.id for item in input.evidence_records}
        if any(
            not set(assessment.evidence_ids).issubset(supplied_evidence_ids)
            for candidate in input.candidates for assessment in candidate.assessments
        ):
            raise ValueError("Assessment references absent or out-of-scope evidence")


def _reference(record: EvidenceRecord) -> EvidenceReference:
    limitations = [
        "Reference ownership does not verify relevance, content, or the assessment.",
        "Evidence quality, conflicts and payload integrity have not been independently assessed.",
    ]
    if record.evidence_type != EvidenceType.RETRIEVED_FACT:
        limitations.append("This record is not an authorised retrieved fact.")
    if not record.is_authorised:
        limitations.append("Record is not explicitly authorised.")
    if record.status != EvidenceStatus.CURRENT:
        limitations.append(f"Evidence status is {record.status.value}.")
    return EvidenceReference(
        evidence_id=record.id, evidence_type=record.evidence_type, status=record.status,
        explicitly_authorised=record.is_authorised, source_reference=record.source_reference,
        limitations=tuple(limitations),
    )