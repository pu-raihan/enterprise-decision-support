from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Annotated, get_args
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, model_validator


def _enum_types(annotation: object) -> list[type[StrEnum]]:
    if isinstance(annotation, type) and issubclass(annotation, StrEnum):
        return [annotation]
    result: list[type[StrEnum]] = []
    for argument in get_args(annotation):
        if isinstance(argument, type) and issubclass(argument, StrEnum):
            result.append(argument)
    return result


class StrictBaseModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, validate_default=True)

    @model_validator(mode="before")
    @classmethod
    def normalize_controlled_enum_strings(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        for field_name, field_info in cls.model_fields.items():
            value = normalized.get(field_name)
            if isinstance(value, str):
                for enum_type in _enum_types(field_info.annotation):
                    try:
                        normalized[field_name] = enum_type(value)
                        break
                    except ValueError:
                        pass
        return normalized


class FrozenBaseModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, validate_default=True)

    @model_validator(mode="before")
    @classmethod
    def normalize_controlled_enum_strings(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        for field_name, field_info in cls.model_fields.items():
            value = normalized.get(field_name)
            if isinstance(value, str):
                for enum_type in _enum_types(field_info.annotation):
                    try:
                        normalized[field_name] = enum_type(value)
                        break
                    except ValueError:
                        pass
        return normalized


def validate_uuid(value: object) -> object:
    if isinstance(value, UUID):
        return value
    if isinstance(value, str):
        try:
            return UUID(value)
        except (ValueError, AttributeError) as exc:
            raise ValueError("value must be a valid UUID") from exc
    raise ValueError("value must be a UUID or UUID string")


UUIDValue = Annotated[UUID, BeforeValidator(validate_uuid)]


def validate_utc_datetime(value: object) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        text = value
        if text.endswith("Z"):
            text = f"{text[:-1]}+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError("invalid ISO 8601 datetime") from exc
    else:
        raise ValueError("datetime must be timezone-aware UTC")

    if parsed.tzinfo is None:
        raise ValueError("datetime must be timezone-aware UTC")
    if parsed.utcoffset() != timedelta(0):
        raise ValueError("datetime must use a UTC offset of +00:00")
    return parsed.astimezone(timezone.utc)


UTCDateTime = Annotated[
    datetime,
    BeforeValidator(validate_utc_datetime),
]


def validate_decimal(value: object) -> Decimal:
    if isinstance(value, bool):
        raise ValueError("boolean values are not valid decimals")
    if isinstance(value, float):
        raise ValueError("floating-point values are not accepted; use Decimal or a string")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, str):
        try:
            result = Decimal(value.strip())
        except InvalidOperation as exc:
            raise ValueError("invalid decimal value") from exc
    else:
        raise ValueError("decimal must be a Decimal, integer or string")

    if not result.is_finite():
        raise ValueError("decimal must be finite")
    return result


DecimalValue = Annotated[
    Decimal,
    BeforeValidator(validate_decimal),
]


def validate_date_range_pair(start: date | None, end: date | None) -> None:
    if start is not None and end is not None and end < start:
        raise ValueError("end date must not precede start date")


class QualitativeLevel(StrEnum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"


class AssessmentState(StrEnum):
    ASSESSED = "Assessed"
    UNKNOWN = "Unknown"
    INSUFFICIENT_EVIDENCE = "InsufficientEvidence"


class DecisionStatus(StrEnum):
    DRAFT = "Draft"
    ACTIVE = "Active"
    WAITING_APPROVAL = "WaitingApproval"
    COMPLETED = "Completed"
    CANCELLED = "Cancelled"
    SUPERSEDED = "Superseded"


class DecisionContextStatus(StrEnum):
    DRAFT = "Draft"
    ACTIVE = "Active"
    SUPERSEDED = "Superseded"


class StrategicAlternativeStatus(StrEnum):
    PROPOSED = "Proposed"
    UNDER_REVIEW = "UnderReview"
    APPROVED = "Approved"
    REJECTED = "Rejected"
    SUPERSEDED = "Superseded"


class StrategicAlternativeSourceType(StrEnum):
    AGENT_GENERATED = "AgentGenerated"
    HUMAN_PROPOSED = "HumanProposed"
    SYSTEM_IMPORTED = "SystemImported"


class RiskStatus(StrEnum):
    IDENTIFIED = "Identified"
    UNDER_REVIEW = "UnderReview"
    ASSESSED = "Assessed"
    ACCEPTED = "Accepted"
    MITIGATED = "Mitigated"
    CLOSED = "Closed"
    SUPERSEDED = "Superseded"


class ReportingPeriod(FrozenBaseModel):
    start: date
    end: date

    @model_validator(mode="after")
    def validate_bounds(self) -> "ReportingPeriod":
        validate_date_range_pair(self.start, self.end)
        return self


class DataQualityDimension(StrEnum):
    COMPLETENESS = "Completeness"
    RELIABILITY = "Reliability"
    FRESHNESS = "Freshness"


class DataQualityAssessment(FrozenBaseModel):
    """Records which dimensions were assessed without inventing ratings or thresholds."""

    assessed_dimensions: frozenset[DataQualityDimension] = frozenset()
    assessment_basis: str | None = None
    notes: str | None = None
