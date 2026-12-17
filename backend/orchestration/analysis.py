from __future__ import annotations

from enum import StrEnum
from datetime import date

from pydantic import Field

from backend.domain.common import (
    AssessmentState,
    FrozenBaseModel,
    QualitativeLevel,
    UTCDateTime,
    UUIDValue,
    DataQualityDimension,
)
from backend.domain.decision import DecisionContext, DecisionRequest, RiskRecord
from backend.domain.evidence import EvidenceRecord, EvidenceType


class EvidenceRelevance(StrEnum):
    RELEVANT = "Relevant"
    PARTIALLY_RELEVANT = "PartiallyRelevant"
    NOT_RELEVANT = "NotRelevant"


class EvidenceCompleteness(StrEnum):
    COMPLETE = "Complete"
    INCOMPLETE = "Incomplete"
    INSUFFICIENT = "Insufficient"


class EvidenceIntegrity(StrEnum):
    FORMAT_VALID = "FormatValid"
    NOT_CHECKABLE = "NotCheckable"
    NOT_VERIFIED = "NotVerified"


class EvidenceReliability(StrEnum):
    RELIABLE = "Reliable"
    LIMITED = "Limited"
    UNRELIABLE = "Unreliable"
    UNKNOWN = "Unknown"


class ContextInterpretationInput(FrozenBaseModel):
    request: DecisionRequest
    contexts: tuple[DecisionContext, ...]


class ContextInterpretation(FrozenBaseModel):
    objective_summary: str = Field(min_length=1)
    context_reference_ids: tuple[UUIDValue, ...] = ()
    explicitly_supplied_statements: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    key_constraints: tuple[str, ...] = ()
    important_factors: tuple[str, ...] = ()
    missing_information: tuple[str, ...] = ()
    ambiguities: tuple[str, ...] = ()
    clarification_items: tuple[str, ...] = ()


class EvidenceProcessingInput(FrozenBaseModel):
    request: DecisionRequest
    evidence_records: tuple[EvidenceRecord, ...]
    context_interpretation: ContextInterpretation


class EvidenceAssessment(FrozenBaseModel):
    evidence_id: UUIDValue
    source_reference: str = Field(min_length=1)
    source_name: str = Field(min_length=1)
    content_hash: str = Field(min_length=1)
    authorisation_reference: str | None = None
    provenance_classification: EvidenceType
    relevance: EvidenceRelevance
    completeness: EvidenceCompleteness
    integrity: EvidenceIntegrity
    reliability: EvidenceReliability
    explicitly_authorised: bool
    confidence: QualitativeLevel | None = None
    reporting_period_start: date | None = None
    reporting_period_end: date | None = None
    observed_at_utc: UTCDateTime | None = None
    retrieved_at_utc: UTCDateTime | None = None
    data_quality_dimensions: frozenset[DataQualityDimension] = frozenset()
    data_quality_assessment_basis: str | None = None
    data_quality_notes: str | None = None
    adverse_signals: tuple[EvidenceRiskSignal, ...] = ()
    material_limitations: tuple[str, ...] = ()
    conflict_evidence_ids: tuple[UUIDValue, ...] = ()
    limitations: tuple[str, ...] = ()
    authorisation_concerns: tuple[str, ...] = ()


class EvidenceAssessmentResult(FrozenBaseModel):
    assessments: tuple[EvidenceAssessment, ...] = ()


class RiskAnalysisInput(FrozenBaseModel):
    request: DecisionRequest
    context_interpretation: ContextInterpretation
    evidence_assessment: EvidenceAssessmentResult
    assessment_timestamp_utc: UTCDateTime


class RiskBasis(StrEnum):
    EVIDENCE_SUPPORTED = "EvidenceSupported"
    EVIDENCE_QUALITY = "EvidenceQuality"
    HYPOTHETICAL = "Hypothetical"


class RiskAssessmentItem(FrozenBaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    category: str = Field(min_length=1)
    probability_state: AssessmentState
    impact_state: AssessmentState
    probability_assessment: QualitativeLevel | None = None
    impact_assessment: QualitativeLevel | None = None
    confidence: QualitativeLevel | None = None
    assessment_basis: str = Field(min_length=1)
    evidence_ids: tuple[UUIDValue, ...] = ()
    uncertainty: tuple[str, ...] = ()
    hypothetical: bool = False
    basis: RiskBasis


class RiskAnalysisResult(FrozenBaseModel):
    assessments: tuple[RiskAssessmentItem, ...] = ()
    risk_records: tuple[RiskRecord, ...] = ()
    requires_human_review: bool = False
    human_review_reasons: tuple[str, ...] = ()
    clarification_items: tuple[str, ...] = ()


class M32AnalysisInput(FrozenBaseModel):
    request: DecisionRequest
    workflow_execution_id: UUIDValue
    agent_execution_ids: tuple[UUIDValue, ...] = ()
    contexts: tuple[DecisionContext, ...]
    evidence_records: tuple[EvidenceRecord, ...]
    assessment_timestamp_utc: UTCDateTime


class EvidenceRiskSignal(FrozenBaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    category: str = Field(min_length=1)
    evidence_ids: tuple[UUIDValue, ...] = ()
    basis: RiskBasis
    assessment_basis: str = Field(min_length=1)
    uncertainty: tuple[str, ...] = ()
    human_review_reasons: tuple[str, ...] = ()
