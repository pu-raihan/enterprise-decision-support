from __future__ import annotations

from enum import StrEnum

from pydantic import Field, field_validator

from .common import FrozenBaseModel, UTCDateTime, UUIDValue


class FinalHumanDecisionOutcome(StrEnum):
    APPROVED = "Approved"
    APPROVED_WITH_CONDITIONS = "ApprovedWithConditions"
    DEFERRED = "Deferred"
    REJECTED = "Rejected"
    ESCALATED = "Escalated"


class FinalHumanDecisionStatus(StrEnum):
    FINAL = "Final"
    SUPERSEDED = "Superseded"


class FinalHumanDecisionCondition(FrozenBaseModel):
    id: UUIDValue | None = None
    description: str = Field(min_length=1)

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("condition description must contain non-whitespace characters")
        return value


class FinalHumanDecision(FrozenBaseModel):
    id: UUIDValue
    decision_request_id: UUIDValue
    recommendation_id: UUIDValue | None = None
    selected_alternative_id: UUIDValue | None = None
    decision_outcome: FinalHumanDecisionOutcome
    reviewer_id: str = Field(min_length=1)
    reviewer_role: str = Field(min_length=1)
    approval_record_id: UUIDValue
    rationale: str = Field(min_length=1)
    conditions: tuple[FinalHumanDecisionCondition, ...] | None = None
    decided_at_utc: UTCDateTime
    status: FinalHumanDecisionStatus

    @field_validator("reviewer_id", "reviewer_role", "rationale")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("required text must contain non-whitespace characters")
        return value
