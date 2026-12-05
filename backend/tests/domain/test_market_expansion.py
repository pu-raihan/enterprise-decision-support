from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.domain.market_expansion import (
    AssumptionValueType,
    CompetitorObservation,
    EntryCostReference,
    EstimatedEntryCost,
    MarketAssumption,
    MarketAssumptionValue,
    MarketExpansionDetails,
    PartnershipInformation,
    TargetMarket,
)
from backend.domain.registries import (
    register_cost_category,
    register_deterministic_calculation,
    register_deterministic_tool,
    register_partner_type,
)
import backend.domain.registries as registries


BUILTIN_PARTNER_TYPES = frozenset({"Distributor", "Reseller", "Agent", "JointVenture"})
BUILTIN_COST_CATEGORIES = frozenset({"MarketResearch", "Legal", "Setup", "Operations"})
BUILTIN_DETERMINISTIC_CALCULATIONS = frozenset({"calculate-entry-cost"})
BUILTIN_DETERMINISTIC_TOOLS = frozenset()


@pytest.fixture(autouse=True)
def isolate_dynamic_registries():
    def reset() -> None:
        registries._PARTNER_TYPES = frozenset(BUILTIN_PARTNER_TYPES)
        registries.PARTNER_TYPE_REGISTRY = frozenset(BUILTIN_PARTNER_TYPES)
        registries._COST_CATEGORIES = frozenset(BUILTIN_COST_CATEGORIES)
        registries.COST_CATEGORY_REGISTRY = frozenset(BUILTIN_COST_CATEGORIES)
        registries._DETERMINISTIC_CALCULATIONS = frozenset(BUILTIN_DETERMINISTIC_CALCULATIONS)
        registries.DETERMINISTIC_CALCULATION_REGISTRY = frozenset(BUILTIN_DETERMINISTIC_CALCULATIONS)
        registries._DETERMINISTIC_TOOL_REGISTRY = frozenset(BUILTIN_DETERMINISTIC_TOOLS)
        registries.DETERMINISTIC_TOOL_REGISTRY = frozenset(BUILTIN_DETERMINISTIC_TOOLS)

    reset()
    yield
    reset()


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


def competitor_observation_data() -> dict:
    return {
        "id": uuid4(),
        "target_market_id": uuid4(),
        "competitor_name": "Example Competitor",
        "observation": "Observed a strong local distribution presence.",
        "positioning": "Premium enterprise provider",
        "market_share_percentage": "18.25",
        "pricing_observation_amount": "1250.50",
        "pricing_currency": "EUR",
        "evidence_ids": (uuid4(),),
        "observed_at_utc": "2026-11-30T10:00:00Z",
        "status": "Current",
    }


def partnership_information_data() -> dict:
    return {
        "id": uuid4(),
        "target_market_id": uuid4(),
        "partner_name": "Example Partner",
        "partner_type": "Distributor",
        "relationship_status": "InDiscussion",
        "capability_summary": "Established regional logistics network.",
        "commercial_terms": "Distribution proposal under review.",
        "evidence_ids": (uuid4(),),
    }


def estimated_entry_cost_data() -> dict:
    return {
        "id": uuid4(),
        "target_market_id": uuid4(),
        "cost_category": "Setup",
        "estimated_amount": "250000.125",
        "currency_code": "EUR",
        "calculation_method": "explicit-estimate",
        "calculation_version": "1.0",
        "reporting_period_start": date(2027, 1, 1),
        "reporting_period_end": date(2027, 12, 31),
        "evidence_ids": (uuid4(),),
        "calculated_from": (
            EntryCostReference(evidence_id=uuid4()),
        ),
        "confidence": "Medium",
        "status": "Calculated",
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


def test_competitor_observation_accepts_valid_data() -> None:
    model = CompetitorObservation.model_validate(competitor_observation_data())
    assert model.market_share_percentage == Decimal("18.25")
    assert model.pricing_observation_amount == Decimal("1250.50")


@pytest.mark.parametrize("field", ["id", "target_market_id", "competitor_name", "observation", "status"])
def test_competitor_observation_rejects_missing_required_fields(field: str) -> None:
    data = competitor_observation_data()
    data.pop(field)
    with pytest.raises(ValidationError):
        CompetitorObservation.model_validate(data)


def test_competitor_observation_rejects_invalid_name_length() -> None:
    data = competitor_observation_data()
    data["competitor_name"] = "A" * 201
    with pytest.raises(ValidationError):
        CompetitorObservation.model_validate(data)


def test_competitor_observation_requires_pricing_currency() -> None:
    data = competitor_observation_data()
    data["pricing_currency"] = None
    with pytest.raises(ValidationError):
        CompetitorObservation.model_validate(data)


def test_competitor_observation_rejects_currency_without_pricing() -> None:
    data = competitor_observation_data()
    data["pricing_observation_amount"] = None
    with pytest.raises(ValidationError):
        CompetitorObservation.model_validate(data)


@pytest.mark.parametrize("currency", ["eur", "EU", "EURO", "E1R", ""])
def test_competitor_observation_rejects_invalid_currency(currency: str) -> None:
    data = competitor_observation_data()
    data["pricing_currency"] = currency
    with pytest.raises(ValidationError):
        CompetitorObservation.model_validate(data)


def test_competitor_observation_rejects_float_decimal_values() -> None:
    data = competitor_observation_data()
    data["market_share_percentage"] = 18.25
    with pytest.raises(ValidationError):
        CompetitorObservation.model_validate(data)


def test_competitor_observation_rejects_invalid_evidence_uuid() -> None:
    data = competitor_observation_data()
    data["evidence_ids"] = ("not-a-uuid",)
    with pytest.raises(ValidationError):
        CompetitorObservation.model_validate(data)


def test_competitor_observation_rejects_naive_timestamp() -> None:
    data = competitor_observation_data()
    data["observed_at_utc"] = datetime(2026, 11, 30, 10, 0)
    with pytest.raises(ValidationError):
        CompetitorObservation.model_validate(data)


def test_competitor_observation_rejects_non_utc_timestamp() -> None:
    data = competitor_observation_data()
    data["observed_at_utc"] = "2026-11-30T10:00:00+01:00"
    with pytest.raises(ValidationError):
        CompetitorObservation.model_validate(data)


@pytest.mark.parametrize("status", ["Current", "Superseded", "Invalidated"])
def test_competitor_observation_accepts_specified_statuses(status: str) -> None:
    data = competitor_observation_data()
    data["status"] = status
    assert CompetitorObservation.model_validate(data).status.value == status


def test_competitor_observation_rejects_invalid_status() -> None:
    data = competitor_observation_data()
    data["status"] = "Archived"
    with pytest.raises(ValidationError):
        CompetitorObservation.model_validate(data)


def test_competitor_observation_rejects_unexpected_field() -> None:
    data = competitor_observation_data()
    data["database_primary_key"] = 123
    with pytest.raises(ValidationError):
        CompetitorObservation.model_validate(data)


def test_competitor_observation_evidence_collection_is_tuple() -> None:
    model = CompetitorObservation.model_validate(competitor_observation_data())
    assert isinstance(model.evidence_ids, tuple)


def test_partnership_information_accepts_valid_data() -> None:
    model = PartnershipInformation.model_validate(partnership_information_data())
    assert model.partner_type == "Distributor"


@pytest.mark.parametrize("field", ["id", "target_market_id", "partner_name", "partner_type", "relationship_status"])
def test_partnership_information_rejects_missing_required_fields(field: str) -> None:
    data = partnership_information_data()
    data.pop(field)
    with pytest.raises(ValidationError):
        PartnershipInformation.model_validate(data)


@pytest.mark.parametrize("partner_type", ["Distributor", "Reseller", "Agent", "JointVenture"])
def test_partnership_information_accepts_specified_partner_types(partner_type: str) -> None:
    data = partnership_information_data()
    data["partner_type"] = partner_type
    assert PartnershipInformation.model_validate(data).partner_type == partner_type


def test_partnership_information_rejects_invalid_partner_type() -> None:
    data = partnership_information_data()
    data["partner_type"] = "Supplier"
    with pytest.raises(ValidationError):
        PartnershipInformation.model_validate(data)


@pytest.mark.parametrize(
    "status",
    ["Candidate", "Contacted", "InDiscussion", "Proposed", "Approved", "Rejected", "Superseded"],
)
def test_partnership_information_accepts_specified_statuses(status: str) -> None:
    data = partnership_information_data()
    data["relationship_status"] = status
    assert PartnershipInformation.model_validate(data).relationship_status.value == status


def test_partnership_information_rejects_invalid_status() -> None:
    data = partnership_information_data()
    data["relationship_status"] = "Archived"
    with pytest.raises(ValidationError):
        PartnershipInformation.model_validate(data)


def test_partnership_information_rejects_invalid_uuid_and_evidence_uuid() -> None:
    data = partnership_information_data()
    data["target_market_id"] = "not-a-uuid"
    with pytest.raises(ValidationError):
        PartnershipInformation.model_validate(data)

    data = partnership_information_data()
    data["evidence_ids"] = ("not-a-uuid",)
    with pytest.raises(ValidationError):
        PartnershipInformation.model_validate(data)


def test_partnership_information_rejects_partner_name_over_200_characters() -> None:
    data = partnership_information_data()
    data["partner_name"] = "A" * 201
    with pytest.raises(ValidationError):
        PartnershipInformation.model_validate(data)


def test_partnership_information_rejects_unexpected_field() -> None:
    data = partnership_information_data()
    data["database_primary_key"] = 123
    with pytest.raises(ValidationError):
        PartnershipInformation.model_validate(data)


def test_estimated_entry_cost_accepts_valid_data() -> None:
    model = EstimatedEntryCost.model_validate(estimated_entry_cost_data())
    assert model.estimated_amount == Decimal("250000.125")


@pytest.mark.parametrize(
    "field",
    ["id", "target_market_id", "cost_category", "estimated_amount", "currency_code", "calculation_method", "status"],
)
def test_estimated_entry_cost_rejects_missing_required_fields(field: str) -> None:
    data = estimated_entry_cost_data()
    data.pop(field)
    with pytest.raises(ValidationError):
        EstimatedEntryCost.model_validate(data)


@pytest.mark.parametrize("category", ["MarketResearch", "Legal", "Setup", "Operations"])
def test_estimated_entry_cost_accepts_specified_categories(category: str) -> None:
    data = estimated_entry_cost_data()
    data["cost_category"] = category
    assert EstimatedEntryCost.model_validate(data).cost_category == category


def test_estimated_entry_cost_rejects_invalid_category() -> None:
    data = estimated_entry_cost_data()
    data["cost_category"] = "Marketing"
    with pytest.raises(ValidationError):
        EstimatedEntryCost.model_validate(data)


@pytest.mark.parametrize("currency", ["eur", "EU", "EURO", "E1R", ""])
def test_estimated_entry_cost_rejects_invalid_currency(currency: str) -> None:
    data = estimated_entry_cost_data()
    data["currency_code"] = currency
    with pytest.raises(ValidationError):
        EstimatedEntryCost.model_validate(data)


def test_estimated_entry_cost_rejects_float_amount() -> None:
    data = estimated_entry_cost_data()
    data["estimated_amount"] = 250000.125
    with pytest.raises(ValidationError):
        EstimatedEntryCost.model_validate(data)


def test_estimated_entry_cost_preserves_decimal_precision() -> None:
    data = estimated_entry_cost_data()
    data["estimated_amount"] = "250000.1250"
    model = EstimatedEntryCost.model_validate(data)
    assert model.estimated_amount == Decimal("250000.1250")


def test_estimated_entry_cost_rejects_reversed_reporting_period() -> None:
    data = estimated_entry_cost_data()
    data["reporting_period_start"] = date(2027, 12, 31)
    data["reporting_period_end"] = date(2027, 1, 1)
    with pytest.raises(ValidationError):
        EstimatedEntryCost.model_validate(data)


def test_estimated_entry_cost_rejects_invalid_evidence_uuid() -> None:
    data = estimated_entry_cost_data()
    data["evidence_ids"] = ("not-a-uuid",)
    with pytest.raises(ValidationError):
        EstimatedEntryCost.model_validate(data)


def test_estimated_entry_cost_rejects_invalid_calculated_from_reference() -> None:
    data = estimated_entry_cost_data()
    data["calculated_from"] = ({},)
    with pytest.raises(ValidationError):
        EstimatedEntryCost.model_validate(data)


@pytest.mark.parametrize("status", ["Draft", "Calculated", "Approved", "Superseded", "Invalidated"])
def test_estimated_entry_cost_accepts_specified_statuses(status: str) -> None:
    data = estimated_entry_cost_data()
    data["status"] = status
    assert EstimatedEntryCost.model_validate(data).status.value == status


def test_estimated_entry_cost_rejects_invalid_status() -> None:
    data = estimated_entry_cost_data()
    data["status"] = "Archived"
    with pytest.raises(ValidationError):
        EstimatedEntryCost.model_validate(data)


def test_estimated_entry_cost_rejects_invalid_confidence() -> None:
    data = estimated_entry_cost_data()
    data["confidence"] = "Critical"
    with pytest.raises(ValidationError):
        EstimatedEntryCost.model_validate(data)


def test_estimated_entry_cost_rejects_unexpected_field() -> None:
    data = estimated_entry_cost_data()
    data["database_primary_key"] = 123
    with pytest.raises(ValidationError):
        EstimatedEntryCost.model_validate(data)


def test_estimated_entry_cost_collections_are_immutable() -> None:
    model = EstimatedEntryCost.model_validate(estimated_entry_cost_data())
    assert isinstance(model.evidence_ids, tuple)
    assert isinstance(model.calculated_from, tuple)


def test_registered_additional_partner_type_is_accepted() -> None:
    register_partner_type("FranchisePartner")
    data = partnership_information_data()
    data["partner_type"] = "FranchisePartner"
    model = PartnershipInformation.model_validate(data)
    assert model.partner_type == "FranchisePartner"


def test_unregistered_partner_type_is_rejected() -> None:
    data = partnership_information_data()
    data["partner_type"] = "UnregisteredPartner"
    with pytest.raises(ValidationError):
        PartnershipInformation.model_validate(data)


def test_registered_additional_cost_category_is_accepted() -> None:
    register_cost_category("Training")
    data = estimated_entry_cost_data()
    data["cost_category"] = "Training"
    model = EstimatedEntryCost.model_validate(data)
    assert model.cost_category == "Training"


def test_unregistered_cost_category_is_rejected() -> None:
    data = estimated_entry_cost_data()
    data["cost_category"] = "UnregisteredCategory"
    with pytest.raises(ValidationError):
        EstimatedEntryCost.model_validate(data)


def test_registered_deterministic_calculation_method_is_accepted() -> None:
    register_deterministic_calculation("calculate-market-entry-total")
    data = estimated_entry_cost_data()
    data["calculation_method"] = "calculate-market-entry-total"
    model = EstimatedEntryCost.model_validate(data)
    assert model.calculation_method == "calculate-market-entry-total"


def test_explicit_estimate_method_is_accepted() -> None:
    data = estimated_entry_cost_data()
    data["calculation_method"] = "explicit-estimate"
    model = EstimatedEntryCost.model_validate(data)
    assert model.calculation_method == "explicit-estimate"


def test_unknown_calculation_method_is_rejected() -> None:
    data = estimated_entry_cost_data()
    data["calculation_method"] = "unknown-calculation"
    with pytest.raises(ValidationError):
        EstimatedEntryCost.model_validate(data)


def test_registered_deterministic_tool_reference_is_accepted() -> None:
    register_deterministic_tool("entry-cost-tool")
    reference = EntryCostReference(tool_id="entry-cost-tool")
    assert reference.tool_id == "entry-cost-tool"


def test_unregistered_deterministic_tool_reference_is_rejected() -> None:
    with pytest.raises(ValidationError):
        EntryCostReference(tool_id="unknown-tool")


def test_registered_deterministic_function_reference_is_accepted() -> None:
    register_deterministic_calculation("calculate-registered-cost")
    reference = EntryCostReference(function_id="calculate-registered-cost")
    assert reference.function_id == "calculate-registered-cost"


def test_unregistered_deterministic_function_reference_is_rejected() -> None:
    with pytest.raises(ValidationError):
        EntryCostReference(function_id="unknown-function")


def test_entry_cost_reference_rejects_no_reference() -> None:
    with pytest.raises(ValidationError):
        EntryCostReference()


def test_entry_cost_reference_accepts_evidence_only() -> None:
    reference = EntryCostReference(evidence_id=uuid4())
    assert reference.evidence_id is not None


def test_entry_cost_reference_accepts_function_only() -> None:
    register_deterministic_calculation("isolated-function")
    reference = EntryCostReference(function_id="isolated-function")
    assert reference.function_id == "isolated-function"


def test_entry_cost_reference_accepts_tool_only() -> None:
    register_deterministic_tool("isolated-tool")
    reference = EntryCostReference(tool_id="isolated-tool")
    assert reference.tool_id == "isolated-tool"


def test_entry_cost_reference_rejects_two_references() -> None:
    register_deterministic_calculation("isolated-function")
    with pytest.raises(ValidationError):
        EntryCostReference(evidence_id=uuid4(), function_id="isolated-function")


def test_entry_cost_reference_rejects_all_three_references() -> None:
    register_deterministic_calculation("isolated-function")
    register_deterministic_tool("isolated-tool")
    with pytest.raises(ValidationError):
        EntryCostReference(
            evidence_id=uuid4(),
            function_id="isolated-function",
            tool_id="isolated-tool",
        )


def test_duplicate_partner_registration_returns_false() -> None:
    assert register_partner_type("Distributor") is False


def test_duplicate_cost_category_registration_returns_false() -> None:
    assert register_cost_category("Setup") is False


def test_duplicate_calculation_registration_returns_false() -> None:
    assert register_deterministic_calculation("calculate-entry-cost") is False


def test_duplicate_tool_registration_returns_false() -> None:
    register_deterministic_tool("isolated-tool")
    assert register_deterministic_tool("isolated-tool") is False


def test_registration_rejects_empty_identifiers() -> None:
    for registration in (
        register_partner_type,
        register_cost_category,
        register_deterministic_calculation,
        register_deterministic_tool,
    ):
        with pytest.raises(ValueError):
            registration("   ")


def test_scalar_registry_fields_serialize_as_strings() -> None:
    partnership = PartnershipInformation.model_validate(partnership_information_data())
    cost = EstimatedEntryCost.model_validate(estimated_entry_cost_data())

    assert partnership.model_dump(mode="json")["partner_type"] == "Distributor"
    assert cost.model_dump(mode="json")["cost_category"] == "Setup"
    assert cost.model_dump(mode="json")["calculation_method"] == "explicit-estimate"


def test_dynamic_partner_registry_read_reflects_registration() -> None:
    register_partner_type("RegistryPartner")
    assert "RegistryPartner" in registries.get_registered_partner_types()


def test_dynamic_cost_registry_read_reflects_registration() -> None:
    register_cost_category("RegistryCost")
    assert "RegistryCost" in registries.get_registered_cost_categories()


def test_dynamic_calculation_registry_read_reflects_registration() -> None:
    register_deterministic_calculation("registry-calculation")
    assert "registry-calculation" in registries.get_registered_deterministic_calculations()


def test_dynamic_tool_registry_read_reflects_registration() -> None:
    register_deterministic_tool("registry-tool")
    assert "registry-tool" in registries.get_registered_deterministic_tools()


def test_new_partner_is_accepted_by_model() -> None:
    register_partner_type("RegistryPartner")
    data = partnership_information_data()
    data["partner_type"] = "RegistryPartner"
    assert PartnershipInformation.model_validate(data).partner_type == "RegistryPartner"


def test_new_cost_category_is_accepted_by_model() -> None:
    register_cost_category("RegistryCost")
    data = estimated_entry_cost_data()
    data["cost_category"] = "RegistryCost"
    assert EstimatedEntryCost.model_validate(data).cost_category == "RegistryCost"


def test_explicit_estimate_cannot_be_registered_as_deterministic_calculation() -> None:
    with pytest.raises(ValueError):
        register_deterministic_calculation("explicit-estimate")


def test_registry_state_restored_after_successful_registration_test() -> None:
    register_partner_type("TemporaryPartner")
    assert "TemporaryPartner" in registries.get_registered_partner_types()


def test_registry_state_is_isolated_from_previous_successful_test() -> None:
    assert "TemporaryPartner" not in registries.get_registered_partner_types()


def test_registry_state_restored_after_failure() -> None:
    with pytest.raises(ValueError):
        register_deterministic_calculation("explicit-estimate")
