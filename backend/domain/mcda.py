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
    alternative_ids: tuple[UUIDValue, ...] = Field(min_length=1)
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
        alternative_ids: set[UUIDValue] = set()
        for alternative_id in self.alternative_ids:
            if alternative_id in alternative_ids:
                raise ValueError("approved alternative_ids must be unique")
            alternative_ids.add(alternative_id)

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
            if score.alternative_id not in alternative_ids:
                raise ValueError("approved score alternative_id must reference an alternative in alternative_ids")
            if score.criterion_key not in criterion_keys:
                raise ValueError("approved score criterion_key must reference a nested approved criterion")
            key = (score.alternative_id, score.criterion_key)
            if key in score_keys:
                raise ValueError("duplicate (alternative_id, criterion_key) approved score key")
            score_keys.add(key)

        return self


class MCDAResultStatus(StrEnum):
    CALCULATED = "Calculated"
    INVALIDATED = "Invalidated"
    SUPERSEDED = "Superseded"


class MCDARankingStatus(StrEnum):
    COMPLETE = "Complete"
    PARTIAL = "Partial"
    NO_FORMAL_RANKING = "NoFormalRanking"


class MCDAItemStatus(StrEnum):
    VALID = "Valid"
    BLOCKED_OR_INVALID = "BlockedOrInvalid"


class MCDATieHandling(StrEnum):
    COMPETITION = "Competition"


class MCDABlockingReasonCode(StrEnum):
    MISSING_SCORE_RECORD = "MissingScoreRecord"
    MISSING_SCORE = "MissingScore"
    SCORE_OUT_OF_FIXED_SCALE = "ScoreOutOfFixedScale"
    INVALID_FIXED_SCALE = "InvalidFixedScale"
    INVALID_SCALE_VALIDITY_STATUS = "InvalidScaleValidityStatus"
    UNSUPPORTED_DIRECTION = "UnsupportedDirection"
    UNSUPPORTED_CALCULATION_METHOD = "UnsupportedCalculationMethod"
    UNSUPPORTED_NORMALIZATION_METHOD = "UnsupportedNormalizationMethod"


class MCDABlockingReason(FrozenBaseModel):
    alternative_id: UUIDValue
    criterion_key: str | None = None
    reason_code: MCDABlockingReasonCode
    explanation: str = Field(min_length=1)

    @field_validator("criterion_key", "explanation")
    @classmethod
    def validate_non_whitespace(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("value must contain non-whitespace characters")
        return value


class MCDAAlternativeRankingItem(FrozenBaseModel):
    alternative_id: UUIDValue
    weighted_score: DecimalValue | None = None
    rank: int | None = Field(default=None, ge=1)
    status: MCDAItemStatus
    blocking_reasons: tuple[MCDABlockingReason, ...] = ()
    tie_handling: MCDATieHandling = MCDATieHandling.COMPETITION

    @model_validator(mode="after")
    def validate_item(self) -> "MCDAAlternativeRankingItem":
        if self.status == MCDAItemStatus.VALID:
            if self.weighted_score is None or self.rank is None:
                raise ValueError("valid MCDA ranking item requires weighted_score and rank")
            if self.blocking_reasons:
                raise ValueError("valid MCDA ranking item cannot have blocking reasons")
        elif self.weighted_score is not None or self.rank is not None:
            raise ValueError("blocked MCDA ranking item cannot have weighted_score or rank")
        elif not self.blocking_reasons:
            raise ValueError("blocked MCDA ranking item requires blocking reasons")
        return self


class MCDAResult(FrozenBaseModel):
    id: UUIDValue
    approved_mcda_id: UUIDValue
    engine_version: str = Field(min_length=1)
    calculation_method: MCDACalculationMethod
    calculation_version: str = Field(min_length=1)
    calculation_timestamp_utc: UTCDateTime
    input_hash: str
    status: MCDAResultStatus
    ranking_status: MCDARankingStatus
    alternative_ranking: tuple[MCDAAlternativeRankingItem, ...] = ()

    @field_validator("engine_version", "calculation_version")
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
    def validate_result(self) -> "MCDAResult":
        ids = [item.alternative_id for item in self.alternative_ranking]
        if len(ids) != len(set(ids)):
            raise ValueError("alternative_ranking must contain each alternative exactly once")

        blocked_count = sum(item.status == MCDAItemStatus.BLOCKED_OR_INVALID for item in self.alternative_ranking)
        valid_count = len(self.alternative_ranking) - blocked_count

        if blocked_count == 0:
            expected = MCDARankingStatus.COMPLETE
            if not self.alternative_ranking:
                raise ValueError("complete MCDA result requires at least one ranked alternative")
        elif valid_count == 0:
            expected = MCDARankingStatus.NO_FORMAL_RANKING
        else:
            expected = MCDARankingStatus.PARTIAL

        if self.ranking_status != expected:
            raise ValueError("ranking_status does not match alternative item statuses")
        return self
