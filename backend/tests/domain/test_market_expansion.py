from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.domain.market_expansion import (
    AssumptionValueType,
    MarketAssumption,
    MarketAssumptionValue,
    MarketExpansionDetails,
    TargetMarket,
)


def market_details_data() -> dict:
    return {
        "id": uuid4(),
        "decision_request_id": uuid4(),
        "category_id": "market_expansion",
        "expansion_objective": "Evaluate expansion into three European markets.",
        "entry_strategy": "Distributor",
        "planning_horizon_start": date(2027, 1, 1),
        "planning_horizon_end": date(2027, 12, 31),
        "created_at_utc": "2026-11-30T10:00:00Z",
        "updated_at_utc": "2026-11-30T10:30:00Z",
    }


def target_market_data() -> dict:
    return {
        "id": uuid4(),
        "market_expansion_details_id": uuid4(),
        "market_name": "France",
        "country_code": "FR",
        "region": "Western Europe",
        "customer_segment": "Enterprise manufacturing",
        "market_size_amount": "125000.50",
        "market_size_currency": "EUR",
        "market_size_unit": "annual addressable revenue",
        "growth_rate": "12.5",
        "source_evidence_ids": (uuid4(),),
        "status": "Candidate",
    }


def market_assumption_data() -> dict:
    return {
        "id": uuid4(),
        "market_expansion_details_id": uuid4(),
        "target_market_id": uuid4(),
        "description": "Estimated annual market growth remains stable.",
        "base_value": MarketAssumptionValue(
            value_type="Decimal",
            decimal_value="12.5",
        ),
        "unit": "percent",
        "confidence": "Medium",
        "evidence_ids": (uuid4(),),
        "review_status": "Unreviewed",
        "created_at_utc": "2026-11-30T10:00:00Z",
    }


def test_market_expansion_details_accepts_valid_data() -> None:
    model = MarketExpansionDetails.model_validate(market_details_data())
    assert model.category_id == "market_expansion"


def test_market_expansion_details_rejects_missing_required_field() -> None:
    data = market_details_data()
    data.pop("expansion_objective")
    with pytest.raises(ValidationError):
        MarketExpansionDetails.model_validate(data)


def test_market_expansion_details_rejects_invalid_uuid() -> None:
    data = market_details_data()
    data["decision_request_id"] = "not-a-uuid"
    with pytest.raises(ValidationError):
        MarketExpansionDetails.model_validate(data)


def test_market_expansion_details_rejects_wrong_category() -> None:
    data = market_details_data()
    data["category_id"] = "supplier_selection"
    with pytest.raises(ValidationError):
        MarketExpansionDetails.model_validate(data)


def test_market_expansion_details_rejects_unknown_category() -> None:
    data = market_details_data()
    data["category_id"] = "unknown_category"
    with pytest.raises(ValidationError):
        MarketExpansionDetails.model_validate(data)


def test_market_expansion_details_rejects_reversed_planning_horizon() -> None:
    data = market_details_data()
    data["planning_horizon_start"] = date(2027, 12, 31)
    data["planning_horizon_end"] = date(2027, 1, 1)
    with pytest.raises(ValidationError):
        MarketExpansionDetails.model_validate(data)


def test_market_expansion_details_rejects_naive_created_timestamp() -> None:
    data = market_details_data()
    data["created_at_utc"] = "2026-11-30T10:00:00"
    with pytest.raises(ValidationError):
        MarketExpansionDetails.model_validate(data)


def test_market_expansion_details_rejects_non_utc_updated_timestamp() -> None:
    data = market_details_data()
    data["updated_at_utc"] = "2026-11-30T10:30:00+01:00"
    with pytest.raises(ValidationError):
        MarketExpansionDetails.model_validate(data)


def test_market_expansion_details_rejects_unexpected_field() -> None:
    data = market_details_data()
    data["database_primary_key"] = 123
    with pytest.raises(ValidationError):
        MarketExpansionDetails.model_validate(data)


def test_market_expansion_details_accepts_equal_created_and_updated_timestamps() -> None:
    data = market_details_data()
    data["updated_at_utc"] = data["created_at_utc"]
    assert MarketExpansionDetails.model_validate(data).updated_at_utc == MarketExpansionDetails.model_validate(data).created_at_utc


def test_market_expansion_details_accepts_later_updated_timestamp() -> None:
    data = market_details_data()
    data["updated_at_utc"] = "2026-11-30T11:00:00Z"
    model = MarketExpansionDetails.model_validate(data)
    assert model.updated_at_utc >= model.created_at_utc


def test_market_expansion_details_rejects_earlier_updated_timestamp() -> None:
    data = market_details_data()
    data["updated_at_utc"] = "2026-11-29T10:30:00Z"
    with pytest.raises(ValidationError):
        MarketExpansionDetails.model_validate(data)


def test_target_market_accepts_valid_data() -> None:
    model = TargetMarket.model_validate(target_market_data())
    assert model.market_size_amount == Decimal("125000.50")
    assert model.growth_rate == Decimal("12.5")


@pytest.mark.parametrize("field", ["id", "market_expansion_details_id", "market_name", "customer_segment", "status"])
def test_target_market_rejects_missing_required_fields(field: str) -> None:
    data = target_market_data()
    data.pop(field)
    with pytest.raises(ValidationError):
        TargetMarket.model_validate(data)


def test_target_market_rejects_market_name_over_200_characters() -> None:
    data = target_market_data()
    data["market_name"] = "A" * 201
    with pytest.raises(ValidationError):
        TargetMarket.model_validate(data)


def test_target_market_rejects_invalid_uuid() -> None:
    data = target_market_data()
    data["market_expansion_details_id"] = "not-a-uuid"
    with pytest.raises(ValidationError):
        TargetMarket.model_validate(data)


def test_target_market_requires_currency_with_market_size() -> None:
    data = target_market_data()
    data["market_size_currency"] = None
    with pytest.raises(ValidationError):
        TargetMarket.model_validate(data)


def test_target_market_rejects_currency_without_market_size() -> None:
    data = target_market_data()
    data["market_size_amount"] = None
    with pytest.raises(ValidationError):
        TargetMarket.model_validate(data)


@pytest.mark.parametrize("country_code", ["fr", "FRA", "F1", ""])
def test_target_market_rejects_invalid_country_code(country_code: str) -> None:
    data = target_market_data()
    data["country_code"] = country_code
    with pytest.raises(ValidationError):
        TargetMarket.model_validate(data)


@pytest.mark.parametrize("currency_code", ["eur", "EU", "EURO", "E1R", ""])
def test_target_market_rejects_invalid_currency_code(currency_code: str) -> None:
    data = target_market_data()
    data["market_size_currency"] = currency_code
    with pytest.raises(ValidationError):
        TargetMarket.model_validate(data)


def test_target_market_rejects_binary_float() -> None:
    data = target_market_data()
    data["market_size_amount"] = 125000.5
    with pytest.raises(ValidationError):
        TargetMarket.model_validate(data)


def test_target_market_growth_rate_preserves_decimal_precision() -> None:
    data = target_market_data()
    data["growth_rate"] = "12.1250"
    model = TargetMarket.model_validate(data)
    assert model.growth_rate == Decimal("12.1250")


@pytest.mark.parametrize("status", ["Candidate", "Evaluated", "Approved", "Rejected", "Superseded"])
def test_target_market_accepts_specified_statuses(status: str) -> None:
    data = target_market_data()
    data["status"] = status
    assert TargetMarket.model_validate(data).status.value == status


def test_target_market_rejects_invalid_status() -> None:
    data = target_market_data()
    data["status"] = "Archived"
    with pytest.raises(ValidationError):
        TargetMarket.model_validate(data)


def test_target_market_rejects_invalid_evidence_uuid() -> None:
    data = target_market_data()
    data["source_evidence_ids"] = ("not-a-uuid",)
    with pytest.raises(ValidationError):
        TargetMarket.model_validate(data)


def test_target_market_rejects_unexpected_field() -> None:
    data = target_market_data()
    data["competitor_count"] = 4
    with pytest.raises(ValidationError):
        TargetMarket.model_validate(data)


def test_market_assumption_accepts_request_level_without_target_market() -> None:
    data = market_assumption_data()
    data["target_market_id"] = None
    model = MarketAssumption.model_validate(data)
    assert model.target_market_id is None


def test_market_assumption_accepts_valid_target_market_reference() -> None:
    model = MarketAssumption.model_validate(market_assumption_data())
    assert model.target_market_id is not None


@pytest.mark.parametrize("field", ["id", "market_expansion_details_id", "description", "review_status", "created_at_utc"])
def test_market_assumption_rejects_missing_required_fields(field: str) -> None:
    data = market_assumption_data()
    data.pop(field)
    with pytest.raises(ValidationError):
        MarketAssumption.model_validate(data)


def test_market_assumption_rejects_invalid_ids() -> None:
    data = market_assumption_data()
    data["target_market_id"] = "not-a-uuid"
    with pytest.raises(ValidationError):
        MarketAssumption.model_validate(data)


def test_market_assumption_rejects_invalid_evidence_uuid() -> None:
    data = market_assumption_data()
    data["evidence_ids"] = ("not-a-uuid",)
    with pytest.raises(ValidationError):
        MarketAssumption.model_validate(data)


def test_market_assumption_rejects_naive_timestamp() -> None:
    data = market_assumption_data()
    data["created_at_utc"] = "2026-11-30T10:00:00"
    with pytest.raises(ValidationError):
        MarketAssumption.model_validate(data)


def test_market_assumption_rejects_non_utc_timestamp() -> None:
    data = market_assumption_data()
    data["created_at_utc"] = "2026-11-30T10:00:00+01:00"
    with pytest.raises(ValidationError):
        MarketAssumption.model_validate(data)


@pytest.mark.parametrize("status", ["Unreviewed", "Approved", "Rejected", "Superseded"])
def test_market_assumption_accepts_specified_review_statuses(status: str) -> None:
    data = market_assumption_data()
    data["review_status"] = status
    assert MarketAssumption.model_validate(data).review_status.value == status


def test_market_assumption_rejects_invalid_review_status() -> None:
    data = market_assumption_data()
    data["review_status"] = "Archived"
    with pytest.raises(ValidationError):
        MarketAssumption.model_validate(data)


def test_market_assumption_rejects_invalid_confidence() -> None:
    data = market_assumption_data()
    data["confidence"] = "Critical"
    with pytest.raises(ValidationError):
        MarketAssumption.model_validate(data)


def test_market_assumption_typed_decimal_value() -> None:
    value = MarketAssumptionValue(
        value_type=AssumptionValueType.DECIMAL,
        decimal_value="12.1250",
    )
    assert value.decimal_value == Decimal("12.1250")


def test_market_assumption_typed_value_requires_matching_field() -> None:
    with pytest.raises(ValidationError):
        MarketAssumptionValue(
            value_type="Decimal",
            text_value="12.5",
        )


def test_market_assumption_typed_value_requires_exactly_one_field() -> None:
    with pytest.raises(ValidationError):
        MarketAssumptionValue(
            value_type="Decimal",
            decimal_value="12.5",
            integer_value=12,
        )


def test_market_assumption_typed_value_is_frozen() -> None:
    value = MarketAssumptionValue(value_type="Text", text_value="stable")
    with pytest.raises(ValidationError):
        value.text_value = "changed"


def test_market_assumption_rejects_unexpected_field() -> None:
    data = market_assumption_data()
    data["database_primary_key"] = 123
    with pytest.raises(ValidationError):
        MarketAssumption.model_validate(data)


def test_market_assumption_typed_value_strict_types() -> None:
    with pytest.raises(ValidationError):
        MarketAssumptionValue(
            value_type=AssumptionValueType.DECIMAL,
            integer_value=12,
        )


def test_market_assumption_typed_value_decimal_precision() -> None:
    value = MarketAssumptionValue(
        value_type=AssumptionValueType.DECIMAL,
        decimal_value="12.1",
    )
    assert value.decimal_value == Decimal("12.1")

    value = MarketAssumptionValue(
        value_type=AssumptionValueType.DECIMAL,
        decimal_value="12.125",
    )
    assert value.decimal_value == Decimal("12.125")

    value = MarketAssumptionValue(
        value_type=AssumptionValueType.DECIMAL,
        decimal_value="12.1250",
    )
    assert value.decimal_value == Decimal("12.1250")


def test_market_assumption_typed_value_integer_precision() -> None:
    value = MarketAssumptionValue(
        value_type=AssumptionValueType.INTEGER,
        integer_value=12,
    )
    assert value.integer_value == 12

    value = MarketAssumptionValue(
        value_type=AssumptionValueType.INTEGER,
        integer_value=12_345,
    )
    assert value.integer_value == 12_345


@pytest.mark.parametrize("text_value", ["stable", "12.5", ""])
def test_market_assumption_text_value_accepts_strings(text_value: str) -> None:
    value = MarketAssumptionValue(value_type="Text", text_value=text_value)
    assert value.text_value == text_value


def test_market_assumption_text_value_rejects_integer() -> None:
    with pytest.raises(ValidationError):
        MarketAssumptionValue(value_type="Text", text_value=12)


def test_market_assumption_decimal_rejects_float() -> None:
    with pytest.raises(ValidationError):
        MarketAssumptionValue(value_type="Decimal", decimal_value=12.5)


def test_market_assumption_decimal_rejects_boolean() -> None:
    with pytest.raises(ValidationError):
        MarketAssumptionValue(value_type="Decimal", decimal_value=True)


def test_market_assumption_integer_accepts_integer_only() -> None:
    value = MarketAssumptionValue(value_type="Integer", integer_value=12)
    assert value.integer_value == 12


@pytest.mark.parametrize("invalid", [True, False, 12.5, "12"])
def test_market_assumption_integer_rejects_non_integers(invalid: object) -> None:
    with pytest.raises(ValidationError):
        MarketAssumptionValue(value_type="Integer", integer_value=invalid)


@pytest.mark.parametrize("invalid", [0, 1, "true", "false"])
def test_market_assumption_boolean_rejects_non_booleans(invalid: object) -> None:
    with pytest.raises(ValidationError):
        MarketAssumptionValue(value_type="Boolean", boolean_value=invalid)


def test_market_assumption_boolean_accepts_boolean() -> None:
    value = MarketAssumptionValue(value_type="Boolean", boolean_value=True)
    assert value.boolean_value is True


def test_market_assumption_date_accepts_date_only() -> None:
    value = MarketAssumptionValue(value_type="Date", date_value=date(2027, 1, 1))
    assert value.date_value == date(2027, 1, 1)


def test_market_assumption_date_rejects_datetime() -> None:
    with pytest.raises(ValidationError):
        MarketAssumptionValue(
            value_type="Date",
            date_value=datetime(2027, 1, 1, 12, 0),
        )
