from __future__ import annotations

from enum import StrEnum

from pydantic import Field, field_validator, model_validator

from .common import FrozenBaseModel, UTCDateTime, UUIDValue


class DecisionRecommendationStatus(StrEnum):
    DRAFT = "Draft"
    PREPARED = "Prepared"
    AWAITING_REVIEW = "AwaitingReview"
    APPROVED_AS_RECOMMENDATION = "ApprovedAsRecommendation"
    REJECTED = "Rejected"
    SUPERSEDED = "Superseded"


class DecisionRecommendation(FrozenBaseModel):
    id: UUIDValue
    decision_request_id: UUIDValue
    workflow_execution_id: UUIDValue
    recommended_alternative_id: UUIDValue | None = None
    summary: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    mcda_result_id: UUIDValue | None = None
    risk_ids: tuple[UUIDValue, ...] | None = None
    evidence_ids: tuple[UUIDValue, ...] | None = None
    limitations: str | None = None
    status: DecisionRecommendationStatus
    prepared_by: str = Field(min_length=1)
    created_at_utc: UTCDateTime
    recommendation_approval_id: UUIDValue | None = None

    @field_validator("summary", "rationale", "prepared_by")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("required text must contain non-whitespace characters")
        return value

    @field_validator("limitations")
    @classmethod
    def validate_optional_text(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("optional text must contain non-whitespace characters")
        return value

    @model_validator(mode="after")
    def validate_reference_collections(self) -> "DecisionRecommendation":
        if self.risk_ids is not None:
            if len(self.risk_ids) != len(set(self.risk_ids)):
                raise ValueError("risk_ids must not contain duplicate UUIDs")
        if self.evidence_ids is not None:
            if len(self.evidence_ids) != len(set(self.evidence_ids)):
                raise ValueError("evidence_ids must not contain duplicate UUIDs")
        return self
