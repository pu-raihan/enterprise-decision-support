from __future__ import annotations

from datetime import date

from pydantic import Field, field_validator, model_validator

from .common import (
    AssessmentState,
    DecimalValue,
    DecisionContextStatus,
    DecisionStatus,
    QualitativeLevel,
    RiskStatus,
    StrictBaseModel,
    StrategicAlternativeSourceType,
    StrategicAlternativeStatus,
    UTCDateTime,
    UUIDValue,
)
from .registries import is_registered_category


class DecisionRequest(StrictBaseModel):
    id: UUIDValue
    title: str = Field(min_length=1, max_length=200)
    category_id: str = Field(min_length=1)
    status: DecisionStatus
    created_by: str = Field(min_length=1)
    created_at_utc: UTCDateTime
    updated_at_utc: UTCDateTime
    requested_decision_type: str = Field(min_length=1)

    @field_validator("category_id")
    @classmethod
    def validate_registered_category(cls, value: str) -> str:
        if not is_registered_category(value):
            raise ValueError("category_id must identify an active registered category")
        return value

    @model_validator(mode="after")
    def validate_timestamps(self) -> "DecisionRequest":
        if self.updated_at_utc < self.created_at_utc:
            raise ValueError("updated_at_utc must not precede created_at_utc")
        return self


class DecisionContext(StrictBaseModel):
    id: UUIDValue
    decision_request_id: UUIDValue
    objective: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    constraints: list[str]
    stakeholders: list[str] | None = None
    decision_horizon_start: date | None = None
    decision_horizon_end: date | None = None
    data_cutoff_at_utc: UTCDateTime | None = None
    assumption_summary: str | None = None
    version: int = Field(ge=1)
    status: DecisionContextStatus

    @model_validator(mode="after")
    def validate_horizons(self) -> "DecisionContext":
        if self.decision_horizon_start and self.decision_horizon_end:
            if self.decision_horizon_end < self.decision_horizon_start:
                raise ValueError("decision_horizon_end must not be before decision_horizon_start")
        return self


class StrategicAlternative(StrictBaseModel):
    id: UUIDValue
    decision_request_id: UUIDValue
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    status: StrategicAlternativeStatus
    source_type: StrategicAlternativeSourceType
    source_execution_id: UUIDValue | None = None
    created_at_utc: UTCDateTime

    @model_validator(mode="after")
    def validate_agent_source(self) -> "StrategicAlternative":
        if (
            self.source_type == StrategicAlternativeSourceType.AGENT_GENERATED
            and self.source_execution_id is None
        ):
            raise ValueError("agent-generated alternatives require source_execution_id")
        return self


class RiskRecord(StrictBaseModel):
    id: UUIDValue
    decision_request_id: UUIDValue
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    # Risk-category terminology is not yet registered; this remains a controlled
    # identifier whose authoritative registry will be introduced outside Group 1.
    category: str = Field(min_length=1)
    probability_assessment: QualitativeLevel | None = None
    impact_assessment: QualitativeLevel | None = None
    probability_state: AssessmentState
    impact_state: AssessmentState
    qualitative_assessment: str | None = None
    confidence: QualitativeLevel | None = None
    assessment_basis: str = Field(min_length=1)
    # Optional deterministically supplied or approved value. The domain model
    # defines no formula or numeric range for risk_score.
    risk_score: DecimalValue | None = None
    status: RiskStatus
    evidence_ids: list[UUIDValue] | None = None
    owner: str | None = None
    created_by: str = Field(min_length=1)
    created_at_utc: UTCDateTime

    @model_validator(mode="after")
    def validate_assessment_states(self) -> "RiskRecord":
        if self.probability_state == AssessmentState.ASSESSED:
            if self.probability_assessment is None:
                raise ValueError("probability_assessment is required when probability_state is Assessed")
        elif self.probability_assessment is not None:
            raise ValueError("probability_assessment must be omitted for Unknown or InsufficientEvidence")

        if self.impact_state == AssessmentState.ASSESSED:
            if self.impact_assessment is None:
                raise ValueError("impact_assessment is required when impact_state is Assessed")
        elif self.impact_assessment is not None:
            raise ValueError("impact_assessment must be omitted for Unknown or InsufficientEvidence")

        if self.risk_score is not None:
            if not (
                self.probability_state == AssessmentState.ASSESSED
                and self.impact_state == AssessmentState.ASSESSED
            ):
                raise ValueError("risk_score requires assessed probability and impact")
        return self
