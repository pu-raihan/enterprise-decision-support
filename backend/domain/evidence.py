from __future__ import annotations

import re
from datetime import date, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import Field, JsonValue, field_validator, model_validator

from .common import (
    DataQualityAssessment,
    FrozenBaseModel,
    QualitativeLevel,
    StrictBaseModel,
    UTCDateTime,
    UUIDValue,
)
from .registries import (
    AUTHORISATION_ELIGIBLE_SOURCE_CATEGORIES,
    is_registered_source,
)


SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class EvidenceType(StrEnum):
    RETRIEVED_FACT = "RetrievedFact"
    SYNTHETIC_DATA = "SyntheticData"
    USER_ASSUMPTION = "UserAssumption"
    CALCULATED_VALUE = "CalculatedValue"
    GENERATED_INTERPRETATION = "GeneratedInterpretation"


class EvidenceStatus(StrEnum):
    CURRENT = "Current"
    SUPERSEDED = "Superseded"
    REJECTED = "Rejected"
    INVALIDATED = "Invalidated"


class EvidenceSensitivity(StrEnum):
    PUBLIC = "Public"
    INTERNAL = "Internal"
    RESTRICTED = "Restricted"


class SyntheticGenerationProvenance(FrozenBaseModel):
    generator: str = Field(min_length=1)
    dataset_reference: str = Field(min_length=1)
    dataset_version: str | None = None
    generated_at_utc: UTCDateTime | None = None


class UserAssumptionProvenance(FrozenBaseModel):
    attributed_to: str = Field(min_length=1)
    attribution_basis: str | None = None


class CalculatedValueProvenance(FrozenBaseModel):
    function_id: str | None = Field(default=None, min_length=1)
    tool_id: str | None = Field(default=None, min_length=1)
    input_evidence_ids: tuple[UUIDValue, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_function_or_tool(self) -> "CalculatedValueProvenance":
        if not self.function_id and not self.tool_id:
            raise ValueError("CalculatedValue provenance requires function_id or tool_id")
        return self


class GeneratedInterpretationProvenance(FrozenBaseModel):
    agent_role: str = Field(min_length=1)
    workflow_execution_id: UUIDValue
    agent_execution_id: UUIDValue


class EvidenceRecord(StrictBaseModel):
    id: UUIDValue
    decision_request_id: UUIDValue
    evidence_type: EvidenceType
    source_type: str = Field(min_length=1)
    source_reference: str = Field(min_length=1)
    source_name: str = Field(min_length=1)
    source_owner: str = Field(min_length=1)
    is_authorised: bool
    authorisation_reference: str | None = Field(default=None, min_length=1)
    content_hash: str
    observed_at_utc: UTCDateTime | None = None
    retrieved_at_utc: UTCDateTime | None = None
    reporting_period_start: date | None = None
    reporting_period_end: date | None = None
    payload: dict[str, JsonValue] = Field(min_length=1)
    data_quality: DataQualityAssessment
    confidence: QualitativeLevel | None = None
    sensitivity: EvidenceSensitivity | None = None
    created_by: str = Field(min_length=1)
    created_at_utc: UTCDateTime
    supersedes_id: UUIDValue | None = None
    status: EvidenceStatus

    synthetic_provenance: SyntheticGenerationProvenance | None = None
    user_assumption_provenance: UserAssumptionProvenance | None = None
    calculated_provenance: CalculatedValueProvenance | None = None
    interpretation_provenance: GeneratedInterpretationProvenance | None = None

    @field_validator("source_type")
    @classmethod
    def validate_registered_source_type(cls, value: str) -> str:
        if not is_registered_source(value):
            raise ValueError("source_type must identify a registered source category")
        return value

    @field_validator("content_hash")
    @classmethod
    def validate_sha256_hash(cls, value: str) -> str:
        if SHA256_PATTERN.fullmatch(value) is None:
            raise ValueError("content_hash must be a lowercase 64-character hexadecimal SHA-256 value")
        return value

    @model_validator(mode="after")
    def validate_evidence_record(self) -> "EvidenceRecord":
        if (
            self.reporting_period_start is not None
            and self.reporting_period_end is not None
            and self.reporting_period_end < self.reporting_period_start
        ):
            raise ValueError("reporting_period_end must not precede reporting_period_start")

        if self.supersedes_id is not None and self.supersedes_id == self.id:
            raise ValueError("an evidence record cannot supersede itself")

        if self.evidence_type == EvidenceType.RETRIEVED_FACT:
            if self.source_type not in AUTHORISATION_ELIGIBLE_SOURCE_CATEGORIES:
                raise ValueError("RetrievedFact must use an eligible registered source category")
            if not self.is_authorised:
                raise ValueError("RetrievedFact must be authorised")
            if self.authorisation_reference is None:
                raise ValueError("RetrievedFact requires an authorisation reference")
            if self.synthetic_provenance or self.user_assumption_provenance or self.calculated_provenance or self.interpretation_provenance:
                raise ValueError("RetrievedFact must not carry type-specific provenance for another evidence type")

        elif self.evidence_type == EvidenceType.SYNTHETIC_DATA:
            if self.source_type != "synthetic_dataset":
                raise ValueError("SyntheticData must use the synthetic_dataset source category")
            if self.is_authorised:
                raise ValueError("SyntheticData must not be represented as an authorised retrieved fact")
            if self.synthetic_provenance is None:
                raise ValueError("SyntheticData requires synthetic generation provenance")
            if self.synthetic_provenance.dataset_reference != self.source_reference:
                raise ValueError("SyntheticData provenance dataset_reference must match source_reference")
            if self.user_assumption_provenance or self.calculated_provenance or self.interpretation_provenance:
                raise ValueError("SyntheticData must not carry unrelated type-specific provenance")

        elif self.evidence_type == EvidenceType.USER_ASSUMPTION:
            if self.source_type != "user_submission":
                raise ValueError("UserAssumption must use the user_submission source category")
            if self.is_authorised:
                raise ValueError("UserAssumption must not be represented as authorised retrieved fact")
            if self.user_assumption_provenance is None:
                raise ValueError("UserAssumption requires user-attribution provenance")
            if self.user_assumption_provenance.attributed_to != self.created_by:
                raise ValueError("UserAssumption provenance attribution must match created_by")
            if self.synthetic_provenance or self.calculated_provenance or self.interpretation_provenance:
                raise ValueError("UserAssumption must not carry unrelated type-specific provenance")

        elif self.evidence_type == EvidenceType.CALCULATED_VALUE:
            if self.source_type != "deterministic_function":
                raise ValueError("CalculatedValue must use the deterministic_function source category")
            if self.calculated_provenance is None:
                raise ValueError("CalculatedValue requires deterministic calculation provenance")
            if self.synthetic_provenance or self.user_assumption_provenance or self.interpretation_provenance:
                raise ValueError("CalculatedValue must not carry unrelated type-specific provenance")

        elif self.evidence_type == EvidenceType.GENERATED_INTERPRETATION:
            if self.source_type != "agent_generated":
                raise ValueError("GeneratedInterpretation must use the agent_generated source category")
            if self.interpretation_provenance is None:
                raise ValueError("GeneratedInterpretation requires agent and execution provenance")
            if self.synthetic_provenance or self.user_assumption_provenance or self.calculated_provenance:
                raise ValueError("GeneratedInterpretation must not carry unrelated type-specific provenance")

        return self
