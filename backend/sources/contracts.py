"""Small typed contract shared by evidence source adapters and ingestion."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Protocol, runtime_checkable

from pydantic import Field, JsonValue, field_validator, model_validator

from backend.domain.common import DataQualityAssessment, FrozenBaseModel, QualitativeLevel, UTCDateTime
from backend.domain.decision import DecisionRequest
from backend.domain.evidence import (
    CalculatedValueProvenance,
    EvidenceSensitivity,
    EvidenceType,
    GeneratedInterpretationProvenance,
    SyntheticGenerationProvenance,
    UserAssumptionProvenance,
)
from backend.domain.registries import is_registered_source


class SourceItemErrorCode(StrEnum):
    UNKNOWN_SOURCE = "UnknownSource"
    INVALID_QUERY = "InvalidQuery"
    MISSING_ITEM = "MissingItem"
    UNSUPPORTED_FORMAT = "UnsupportedFormat"
    INVALID_ENCODING = "InvalidEncoding"
    MALFORMED_CONTENT = "MalformedContent"
    EMPTY_CONTENT = "EmptyContent"
    SIZE_LIMIT = "SizeLimitExceeded"
    PATH_NOT_PERMITTED = "PathNotPermitted"
    SOURCE_IO = "SourceIOFailure"


class EvidenceSourceError(ValueError):
    """A source-level retrieval error without source content in its message."""

    def __init__(self, source_id: str, code: SourceItemErrorCode, item_reference: str | None = None) -> None:
        self.source_id = source_id
        self.code = code
        self.item_reference = item_reference
        suffix = f" ({item_reference})" if item_reference else ""
        super().__init__(f"Evidence source {source_id!r} failed with {code.value}{suffix}.")


class UnknownEvidenceSourceError(EvidenceSourceError):
    def __init__(self, source_id: str) -> None:
        super().__init__(source_id, SourceItemErrorCode.UNKNOWN_SOURCE)


class EvidenceSourceQuery(FrozenBaseModel):
    """Explicit item references; adapters must not broaden them into scans."""

    item_references: tuple[str, ...] = ()

    @field_validator("item_references")
    @classmethod
    def validate_references(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if any(not value or not value.strip() for value in values):
            raise ValueError("source item references must not be blank")
        if len(values) != len(set(values)):
            raise ValueError("source item references must be unique")
        return values


class EvidenceSourceMetadata(FrozenBaseModel):
    """Explicit source-provided metadata mapped to existing EvidenceRecord fields.

    `is_authorised` defaults to false. Merely configuring an adapter or
    registering a source category does not confer authorisation.
    """

    source_type: str = Field(min_length=1)
    source_name: str = Field(min_length=1)
    source_owner: str = Field(min_length=1)
    evidence_type: EvidenceType
    created_by: str = Field(min_length=1)
    is_authorised: bool = False
    authorisation_reference: str | None = None
    observed_at_utc: UTCDateTime | None = None
    reporting_period_start: date | None = None
    reporting_period_end: date | None = None
    data_quality: DataQualityAssessment
    confidence: QualitativeLevel | None = None
    sensitivity: EvidenceSensitivity | None = None
    synthetic_provenance: SyntheticGenerationProvenance | None = None
    user_assumption_provenance: UserAssumptionProvenance | None = None
    calculated_provenance: CalculatedValueProvenance | None = None
    interpretation_provenance: GeneratedInterpretationProvenance | None = None

    @field_validator("source_type")
    @classmethod
    def registered_source(cls, value: str) -> str:
        if not is_registered_source(value):
            raise ValueError("source_type must identify a registered source category")
        return value

    @field_validator("source_name", "source_owner", "created_by")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("source metadata text must not be blank")
        return value


class EvidenceSourceItem(FrozenBaseModel):
    """One structured source item, before request ID/hash/time are assigned."""

    item_id: str = Field(min_length=1)
    source_reference: str = Field(min_length=1)
    payload: dict[str, JsonValue] = Field(min_length=1)
    metadata: EvidenceSourceMetadata

    @field_validator("item_id", "source_reference")
    @classmethod
    def nonblank_reference(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("source item identifiers and references must not be blank")
        return value


class SourceAdapterContract(FrozenBaseModel):
    source_id: str = Field(min_length=1)
    supported_source_types: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_declarations(self) -> "SourceAdapterContract":
        if not self.source_id.strip():
            raise ValueError("source_id must not be blank")
        for values, label in ((self.supported_source_types, "source types"), (self.capabilities, "capabilities")):
            if any(not value or not value.strip() for value in values) or len(values) != len(set(values)):
                raise ValueError(f"source {label} must be nonblank and unique")
        if any(not is_registered_source(value) for value in self.supported_source_types):
            raise ValueError("supported source types must use registered source categories")
        return self


@runtime_checkable
class EvidenceSourceAdapter(Protocol):
    @property
    def contract(self) -> SourceAdapterContract: ...

    def retrieve(
        self,
        request: DecisionRequest,
        query: EvidenceSourceQuery,
    ) -> tuple[EvidenceSourceItem, ...]: ...
