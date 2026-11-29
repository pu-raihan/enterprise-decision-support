from datetime import datetime, timezone
from decimal import Decimal

import pytest
from pydantic import BaseModel, ConfigDict, ValidationError

from backend.domain.common import (
    AssessmentState,
    DataQualityAssessment,
    DataQualityDimension,
    FrozenBaseModel,
    QualitativeLevel,
    ReportingPeriod,
    UTCDateTime,
    UUIDValue,
    validate_decimal,
)


class UUIDContainer(BaseModel):
    model_config = ConfigDict(strict=True)
    value: UUIDValue


class DateContainer(BaseModel):
    model_config = ConfigDict(strict=True)
    value: UTCDateTime


def test_uuid_accepts_uuid_and_uuid_string() -> None:
    expected = "6ba7b810-9dad-11d1-80b4-00c04fd430c8"
    assert str(UUIDContainer.model_validate({"value": expected}).value) == expected


def test_uuid_validator_rejects_invalid_value() -> None:
    with pytest.raises(ValueError):
        UUIDContainer.model_validate({"value": "not-a-uuid"})


@pytest.mark.parametrize(
    "input_value",
    [
        "2026-11-29T12:30:00Z",
        "2026-11-29T12:30:00+00:00",
    ],
)
def test_utc_datetime_accepts_uppercase_z_and_positive_zero_offset(input_value: str) -> None:
    model = DateContainer.model_validate({"value": input_value})
    assert model.value.tzinfo == timezone.utc
    assert model.value.isoformat() == "2026-11-29T12:30:00+00:00"


def test_utc_datetime_rejects_nonzero_offset() -> None:
    with pytest.raises(ValidationError):
        DateContainer.model_validate({"value": "2026-11-29T12:30:00+01:00"})


def test_utc_datetime_rejects_naive_datetime() -> None:
    with pytest.raises(ValidationError):
        DateContainer.model_validate({"value": datetime(2026, 11, 29, 12, 30)})


@pytest.mark.parametrize(
    "input_value",
    [
        "not-a-datetime",
        "2026-13-29T12:30:00Z",
        "2026-11-29",
        "2026-11-29T12:30:00z",
    ],
)
def test_utc_datetime_rejects_invalid_iso8601_input(input_value: str) -> None:
    with pytest.raises(ValidationError):
        DateContainer.model_validate({"value": input_value})


def test_decimal_rejects_float_and_accepts_string() -> None:
    assert validate_decimal("12.340") == Decimal("12.340")
    with pytest.raises(ValueError):
        validate_decimal(12.34)


def test_reporting_period_rejects_reversed_dates() -> None:
    with pytest.raises(ValueError):
        ReportingPeriod.model_validate({"start": "2026-12-31", "end": "2026-01-01"})


def test_shared_enums_are_exact() -> None:
    assert QualitativeLevel.HIGH == "High"
    assert AssessmentState.INSUFFICIENT_EVIDENCE == "InsufficientEvidence"


def test_data_quality_assessment_is_structured_without_ratings() -> None:
    quality = DataQualityAssessment(
        assessed_dimensions=frozenset(
            {
                DataQualityDimension.COMPLETENESS,
                DataQualityDimension.RELIABILITY,
            }
        ),
        assessment_basis="Source completeness and consistency were reviewed.",
        notes=None,
    )

    assert DataQualityDimension.COMPLETENESS in quality.assessed_dimensions


def test_data_quality_assessment_rejects_unknown_dimension() -> None:
    with pytest.raises(ValidationError):
        DataQualityAssessment.model_validate(
            {"assessed_dimensions": frozenset({"Excellent"})}
        )


def test_data_quality_assessment_rejects_removed_rating_fields() -> None:
    with pytest.raises(ValidationError):
        DataQualityAssessment.model_validate({"completeness": "High"})


def test_frozen_model_rejects_field_and_nested_collection_mutation() -> None:
    quality = DataQualityAssessment(
        assessed_dimensions=frozenset({DataQualityDimension.FRESHNESS})
    )

    with pytest.raises(ValidationError):
        quality.assessment_basis = "changed"

    with pytest.raises(AttributeError):
        quality.assessed_dimensions.add(DataQualityDimension.RELIABILITY)
