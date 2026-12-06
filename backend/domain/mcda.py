from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
import re

from pydantic import Field, field_validator, model_validator

from .common import (
    DecimalValue,
    FrozenBaseModel,
    StrictBaseModel,
    UTCDateTime,
    UUIDValue,
)


SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class MCDAProposalStatus(StrEnum):
    PROPOSED = "Proposed"
    WITHDRAWN = "Withdrawn"
    SUPERSEDED = "Superseded"
    REJECTED = "Rejected"


class MCDACalculationMethod(StrEnum):
    WEIGHTED_SUM = "WeightedSum"


class MCDACriterionDirection(StrEnum):
    MINIMIZE = "Minimize"
    MAXIMIZE = "Maximize"


class MCDACriterionStatus(StrEnum):
    PROPOSED = "Proposed"
    SUPERSEDED = "Superseded"
    REJECTED = "Rejected"


class AlternativeScoreStatus(StrEnum):
    PROVIDED = "Provided"
    MISSING = "Missing"


class MCDACriterion(StrictBaseModel):
    id: UUIDValue
    proposal_id: UUIDValue
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    direction: MCDACriterionDirection
    weight: DecimalValue
    scale: str = Field(min_length=1)
    fixed_minimum: DecimalValue
    fixed_maximum: DecimalValue
    status: MCDACriterionStatus

    @model_validator(mode="after")
    def validate_fixed_scale(self) -> "MCDACriterion":
        if self.fixed_maximum <= self.fixed_minimum:
            raise ValueError("fixed_maximum must be greater than fixed_minimum")
        return self

    @field_validator("name", "description", "scale")
    @classmethod
    def validate_non_whitespace(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must contain non-whitespace characters")
        return value


class AlternativeScore(StrictBaseModel):
    id: UUIDValue
    proposal_id: UUIDValue
    alternative_id: UUIDValue
    criterion_id: UUIDValue
    proposed_score: DecimalValue | None = None
    score_status: AlternativeScoreStatus
    rationale: str | None = None
    evidence_ids: tuple[UUIDValue, ...] | None = None
    created_at_utc: UTCDateTime

    @model_validator(mode="after")
    def validate_score_status(self) -> "AlternativeScore":
        if self.score_status == AlternativeScoreStatus.PROVIDED:
            if self.proposed_score is None:
                raise ValueError("Provided score status requires proposed_score")
        elif self.proposed_score is not None:
            raise ValueError("Missing score status requires proposed_score to be absent")
        return self


class MCDAProposal(StrictBaseModel):
    id: UUIDValue
    decision_request_id: UUIDValue
    agent_execution_id: UUIDValue
    workflow_execution_id: UUIDValue
    status: MCDAProposalStatus
    calculation_method: MCDACalculationMethod
    normalization_method: str = Field(min_length=1)
    proposed_weight_sum: DecimalValue | None = None
    created_at_utc: UTCDateTime
    criteria: tuple[MCDACriterion, ...] = Field(min_length=1)
    alternative_scores: tuple[AlternativeScore, ...] = ()

    @field_validator("normalization_method")
    @classmethod
    def validate_normalization_method(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("normalization_method must contain non-whitespace characters")
        return value

    @model_validator(mode="after")
    def validate_complete_proposal(self) -> "MCDAProposal":
        criterion_ids: set[UUIDValue] = set()
        weight_total = sum((criterion.weight for criterion in self.criteria), start=Decimal("0"))

        if weight_total != Decimal("1.0"):
            raise ValueError("complete proposal criterion weights must sum to exactly 1.0")
        if self.proposed_weight_sum is not None and self.proposed_weight_sum != weight_total:
            raise ValueError("proposed_weight_sum must match the sum of nested criterion weights")

        for criterion in self.criteria:
            if criterion.proposal_id != self.id:
                raise ValueError("nested criterion proposal_id must match MCDAProposal.id")
            if criterion.id in criterion_ids:
                raise ValueError("nested proposal criteria must have unique ids")
            criterion_ids.add(criterion.id)

        score_keys: set[tuple[UUIDValue, UUIDValue, UUIDValue]] = set()
        for score in self.alternative_scores:
            if score.proposal_id != self.id:
                raise ValueError("nested alternative score proposal_id must match MCDAProposal.id")
            if score.criterion_id not in criterion_ids:
                raise ValueError("alternative score criterion_id must reference a nested proposal criterion")

            key = (score.proposal_id, score.alternative_id, score.criterion_id)
            if key in score_keys:
                raise ValueError("duplicate (proposal_id, alternative_id, criterion_id) AlternativeScore key")
            score_keys.add(key)

        return self


class HumanMCDARevisionStatus(StrEnum):
    ACTIVE = "Active"
    SUPERSEDED = "Superseded"


class HumanRevisionCriterion(FrozenBaseModel):
    id: UUIDValue
    revision_id: UUIDValue
    criterion_key: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    direction: MCDACriterionDirection
    weight: DecimalValue
    fixed_minimum: DecimalValue
    fixed_maximum: DecimalValue
    scale_validity_status: str = Field(min_length=1)

    @field_validator("criterion_key", "name", "description", "scale_validity_status")
    @classmethod
    def validate_non_whitespace(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must contain non-whitespace characters")
        return value

    @model_validator(mode="after")
    def validate_fixed_scale(self) -> "HumanRevisionCriterion":
        if self.fixed_maximum <= self.fixed_minimum:
            raise ValueError("fixed_maximum must be greater than fixed_minimum")
        return self


class HumanRevisionAlternativeScore(FrozenBaseModel):
    id: UUIDValue
    revision_id: UUIDValue
    alternative_id: UUIDValue
    criterion_key: str = Field(min_length=1)
    revised_score: DecimalValue | None = None
    missing_score: bool
    evidence_ids: tuple[UUIDValue, ...] = ()
    rationale: str | None = None

    @field_validator("criterion_key")
    @classmethod
    def validate_criterion_key(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("criterion_key must contain non-whitespace characters")
        return value

    @model_validator(mode="after")
    def validate_missing_score(self) -> "HumanRevisionAlternativeScore":
        if self.missing_score:
            if self.revised_score is not None:
                raise ValueError("Missing revision score requires revised_score to be absent")
        elif self.revised_score is None:
            raise ValueError("Provided revision score requires revised_score")
        return self


class HumanMCDARevision(StrictBaseModel):
    id: UUIDValue
    source_proposal_id: UUIDValue
    approval_record_id: UUIDValue
    calculation_method: MCDACalculationMethod
    normalization_method: str = Field(min_length=1)
    reviewer_id: str = Field(min_length=1)
    reviewer_role: str = Field(min_length=1)
    created_at_utc: UTCDateTime
    status: HumanMCDARevisionStatus
    criteria: tuple[HumanRevisionCriterion, ...] = Field(min_length=1)
    alternative_scores: tuple[HumanRevisionAlternativeScore, ...] = ()

    @field_validator("normalization_method", "reviewer_id", "reviewer_role")
    @classmethod
    def validate_non_whitespace(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must contain non-whitespace characters")
        return value

    @model_validator(mode="after")
    def validate_revision(self) -> "HumanMCDARevision":
        weight_total = sum((criterion.weight for criterion in self.criteria), start=Decimal("0"))
        if weight_total != Decimal("1.0"):
            raise ValueError("complete revision criterion weights must sum to exactly 1.0")

        criterion_ids: set[UUIDValue] = set()
        criterion_keys: set[str] = set()
        for criterion in self.criteria:
            if criterion.revision_id != self.id:
                raise ValueError("nested revision criterion revision_id must match HumanMCDARevision.id")
            if criterion.id in criterion_ids:
                raise ValueError("nested revision criteria must have unique ids")
            if criterion.criterion_key in criterion_keys:
                raise ValueError("nested revision criteria must have unique criterion keys")
            criterion_ids.add(criterion.id)
            criterion_keys.add(criterion.criterion_key)

        score_keys: set[tuple[UUIDValue, str]] = set()
        for score in self.alternative_scores:
            if score.revision_id != self.id:
                raise ValueError("nested revision score revision_id must match HumanMCDARevision.id")
            if score.criterion_key not in criterion_keys:
                raise ValueError("revision score criterion_key must reference a nested revision criterion")

            key = (score.alternative_id, score.criterion_key)
            if key in score_keys:
                raise ValueError("duplicate (alternative_id, criterion_key) revision score key")
            score_keys.add(key)

        return self


class ApprovedNormalizationMethod(StrEnum):
    FIXED_SCALE_0_TO_1 = "ApprovedFixedScale0To1"


class ApprovedMCDAStatus(StrEnum):
    APPROVED = "Approved"
    SUPERSEDED = "Superseded"
    INVALIDATED = "Invalidated"


class ApprovedMCDACriterion(FrozenBaseModel):
    criterion_key: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    direction: MCDACriterionDirection
    weight: DecimalValue
    fixed_minimum: DecimalValue
    fixed_maximum: DecimalValue
    scale_validity_status: str = Field(min_length=1)

    @field_validator("criterion_key", "name", "description", "scale_validity_status")
    @classmethod
    def validate_non_whitespace(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must contain non-whitespace characters")
        return value

    @model_validator(mode="after")
    def validate_fixed_scale(self) -> "ApprovedMCDACriterion":
        if self.fixed_maximum <= self.fixed_minimum:
            raise ValueError("fixed_maximum must be greater than fixed_minimum")
        return self


class ApprovedAlternativeScore(FrozenBaseModel):
    alternative_id: UUIDValue
    criterion_key: str = Field(min_length=1)
    approved_score: DecimalValue | None = None
    score_status: AlternativeScoreStatus
    evidence_ids: tuple[UUIDValue, ...] = ()
    rationale: str | None = None

    @field_validator("criterion_key")
    @classmethod
    def validate_criterion_key(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("criterion_key must contain non-whitespace characters")
        return value

    @model_validator(mode="after")
    def validate_score_status(self) -> "ApprovedAlternativeScore":
        if self.score_status == AlternativeScoreStatus.PROVIDED:
            if self.approved_score is None:
                raise ValueError("Provided approved score requires approved_score")
        elif self.approved_score is not None:
            raise ValueError("Missing approved score requires approved_score to be absent")
        return self


class ApprovedMCDA(FrozenBaseModel):
    id: UUIDValue
    decision_request_id: UUIDValue
    source_proposal_id: UUIDValue
    revision_id: UUIDValue | None = None
    approval_record_id: UUIDValue
    calculation_method: MCDACalculationMethod
    normalization_method: ApprovedNormalizationMethod
    approved_at_utc: UTCDateTime
    reviewer_id: str = Field(min_length=1)
    reviewer_role: str = Field(min_length=1)
    input_hash: str
    status: ApprovedMCDAStatus
    criteria: tuple[ApprovedMCDACriterion, ...] = Field(min_length=1)
    alternative_scores: tuple[ApprovedAlternativeScore, ...] = ()

    @field_validator("normalization_method", "reviewer_id", "reviewer_role")
    @classmethod
    def validate_non_whitespace(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must contain non-whitespace characters")
        return value

    @field_validator("input_hash")
    @classmethod
    def validate_input_hash(cls, value: str) -> str:
        if SHA256_PATTERN.fullmatch(value) is None:
            raise ValueError("input_hash must be a lowercase 64-character hexadecimal SHA-256 value")
        return value

    @model_validator(mode="after")
    def validate_snapshot(self) -> "ApprovedMCDA":
        weight_total = sum((criterion.weight for criterion in self.criteria), start=Decimal("0"))
        if weight_total != Decimal("1.0"):
            raise ValueError("approved criterion weights must sum to exactly 1.0")

        criterion_keys: set[str] = set()
        for criterion in self.criteria:
            if criterion.criterion_key in criterion_keys:
                raise ValueError("approved criterion keys must be unique")
            criterion_keys.add(criterion.criterion_key)

        score_keys: set[tuple[UUIDValue, str]] = set()
        for score in self.alternative_scores:
            if score.criterion_key not in criterion_keys:
                raise ValueError("approved score criterion_key must reference a nested approved criterion")
            key = (score.alternative_id, score.criterion_key)
            if key in score_keys:
                raise ValueError("duplicate (alternative_id, criterion_key) approved score key")
            score_keys.add(key)

        return self
