from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import Field, field_validator, model_validator

from .common import (
    DecimalValue,
    FrozenBaseModel,
    QualitativeLevel,
    StrictBaseModel,
    UTCDateTime,
    UUIDValue,
)
from .registries import (
    is_registered_calculation_method,
    is_registered_category,
    is_registered_cost_category,
    is_registered_deterministic_function,
    is_registered_deterministic_tool,
    is_registered_partner_type,
)


class EntryStrategy(StrEnum):
    DIRECT = "Direct"
    DISTRIBUTOR = "Distributor"
    PARTNERSHIP = "Partnership"
    JOINT_VENTURE = "JointVenture"


class TargetMarketStatus(StrEnum):
    CANDIDATE = "Candidate"
    EVALUATED = "Evaluated"
    APPROVED = "Approved"
    REJECTED = "Rejected"
    SUPERSEDED = "Superseded"


class MarketAssumptionReviewStatus(StrEnum):
    UNREVIEWED = "Unreviewed"
    APPROVED = "Approved"
    REJECTED = "Rejected"
    SUPERSEDED = "Superseded"


class AssumptionValueType(StrEnum):
    TEXT = "Text"
    DECIMAL = "Decimal"
    INTEGER = "Integer"
    BOOLEAN = "Boolean"
    DATE = "Date"


class MarketAssumptionValue(FrozenBaseModel):
    """Explicit typed value supporting the specification's typed base_value field."""

    value_type: AssumptionValueType
    text_value: str | None = None
    decimal_value: DecimalValue | None = None
    integer_value: int | None = None
    boolean_value: bool | None = None
    date_value: date | None = None

    @model_validator(mode="after")
    def validate_value_consistency(self) -> "MarketAssumptionValue":
        populated = {
            AssumptionValueType.TEXT: self.text_value,
            AssumptionValueType.DECIMAL: self.decimal_value,
            AssumptionValueType.INTEGER: self.integer_value,
            AssumptionValueType.BOOLEAN: self.boolean_value,
            AssumptionValueType.DATE: self.date_value,
        }
        if populated[self.value_type] is None:
            raise ValueError("base_value must contain a value matching value_type")
        if sum(value is not None for value in populated.values()) != 1:
            raise ValueError("base_value must contain exactly one typed value")
        return self

    @field_validator("text_value")
    @classmethod
    def validate_text_value(cls, value: str | None) -> str | None:
        if value is not None and not isinstance(value, str):
            raise ValueError("text_value must be a string")
        return value

    @field_validator("integer_value")
    @classmethod
    def validate_integer_value(cls, value: int | None) -> int | None:
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError("integer_value must be an integer and not a Boolean")
        return value

    @field_validator("boolean_value")
    @classmethod
    def validate_boolean_value(cls, value: bool | None) -> bool | None:
        if value is not None and not isinstance(value, bool):
            raise ValueError("boolean_value must be a Boolean")
        return value

    @field_validator("date_value")
    @classmethod
    def validate_date_value(cls, value: date | None) -> date | None:
        if value is not None:
            if isinstance(value, datetime) or not isinstance(value, date):
                raise ValueError("date_value must be a date and not a datetime")
        return value


class MarketExpansionDetails(StrictBaseModel):
    id: UUIDValue
    decision_request_id: UUIDValue
    category_id: str = Field(min_length=1)
    expansion_objective: str = Field(min_length=1)
    entry_strategy: EntryStrategy | None = None
    planning_horizon_start: date | None = None
    planning_horizon_end: date | None = None
    created_at_utc: UTCDateTime
    updated_at_utc: UTCDateTime

    @field_validator("category_id")
    @classmethod
    def validate_market_expansion_category(cls, value: str) -> str:
        if value != "market_expansion":
            raise ValueError("category_id must be market_expansion")
        if not is_registered_category(value):
            raise ValueError("market_expansion category must be an active registered category")
        return value

    @model_validator(mode="after")
    def validate_planning_horizon(self) -> "MarketExpansionDetails":
        if (
            self.planning_horizon_start is not None
            and self.planning_horizon_end is not None
            and self.planning_horizon_end < self.planning_horizon_start
        ):
            raise ValueError("planning_horizon_end must not precede planning_horizon_start")
        if self.updated_at_utc < self.created_at_utc:
            raise ValueError("updated_at_utc must not precede created_at_utc")
        return self


class TargetMarket(StrictBaseModel):
    id: UUIDValue
    market_expansion_details_id: UUIDValue
    market_name: str = Field(min_length=1, max_length=200)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    region: str | None = Field(default=None, min_length=1)
    customer_segment: str = Field(min_length=1)
    market_size_amount: DecimalValue | None = None
    market_size_currency: str | None = Field(default=None, min_length=3, max_length=3)
    market_size_unit: str | None = Field(default=None, min_length=1)
    growth_rate: DecimalValue | None = None
    source_evidence_ids: tuple[UUIDValue, ...] | None = None
    status: TargetMarketStatus

    @field_validator("country_code")
    @classmethod
    def validate_country_code(cls, value: str | None) -> str | None:
        if value is not None:
            if len(value) != 2 or not value.isascii() or not value.isalpha() or not value.isupper():
                raise ValueError("country_code must be an uppercase two-letter ISO alpha-2 code")
        return value

    @field_validator("market_size_currency")
    @classmethod
    def validate_currency_code(cls, value: str | None) -> str | None:
        if value is not None:
            if len(value) != 3 or not value.isascii() or not value.isalpha() or not value.isupper():
                raise ValueError("market_size_currency must be an uppercase three-letter ISO alpha-3 code")
        return value

    @model_validator(mode="after")
    def validate_market_size_currency(self) -> "TargetMarket":
        if self.market_size_amount is not None and self.market_size_currency is None:
            raise ValueError("market_size_currency is required when market_size_amount is provided")
        if self.market_size_amount is None and self.market_size_currency is not None:
            raise ValueError("market_size_currency must be absent when market_size_amount is absent")
        return self


class MarketAssumption(StrictBaseModel):
    id: UUIDValue
    market_expansion_details_id: UUIDValue
    target_market_id: UUIDValue | None = None
    description: str = Field(min_length=1)
    base_value: MarketAssumptionValue | None = None
    unit: str | None = Field(default=None, min_length=1)
    confidence: QualitativeLevel | None = None
    evidence_ids: tuple[UUIDValue, ...] | None = None
    review_status: MarketAssumptionReviewStatus
    created_at_utc: UTCDateTime


class CompetitorObservationStatus(StrEnum):
    CURRENT = "Current"
    SUPERSEDED = "Superseded"
    INVALIDATED = "Invalidated"


class PartnerType(StrEnum):
    DISTRIBUTOR = "Distributor"
    RESELLER = "Reseller"
    AGENT = "Agent"
    JOINT_VENTURE = "JointVenture"


class PartnershipRelationshipStatus(StrEnum):
    CANDIDATE = "Candidate"
    CONTACTED = "Contacted"
    IN_DISCUSSION = "InDiscussion"
    PROPOSED = "Proposed"
    APPROVED = "Approved"
    REJECTED = "Rejected"
    SUPERSEDED = "Superseded"


class CostCategory(StrEnum):
    MARKET_RESEARCH = "MarketResearch"
    LEGAL = "Legal"
    SETUP = "Setup"
    OPERATIONS = "Operations"


class EstimatedEntryCostStatus(StrEnum):
    DRAFT = "Draft"
    CALCULATED = "Calculated"
    APPROVED = "Approved"
    SUPERSEDED = "Superseded"
    INVALIDATED = "Invalidated"


class CompetitorObservation(StrictBaseModel):
    id: UUIDValue
    target_market_id: UUIDValue
    competitor_name: str = Field(min_length=1, max_length=200)
    observation: str = Field(min_length=1)
    positioning: str | None = None
    market_share_percentage: DecimalValue | None = None
    pricing_observation_amount: DecimalValue | None = None
    pricing_currency: str | None = Field(default=None, min_length=3, max_length=3)
    evidence_ids: tuple[UUIDValue, ...] | None = None
    observed_at_utc: UTCDateTime | None = None
    status: CompetitorObservationStatus

    @field_validator("pricing_currency")
    @classmethod
    def validate_pricing_currency(cls, value: str | None) -> str | None:
        if value is not None:
            if len(value) != 3 or not value.isascii() or not value.isalpha() or not value.isupper():
                raise ValueError("pricing_currency must be an uppercase three-letter ISO alpha-3 code")
        return value

    @model_validator(mode="after")
    def validate_pricing_currency_requirement(self) -> "CompetitorObservation":
        if self.pricing_observation_amount is not None and self.pricing_currency is None:
            raise ValueError("pricing_currency is required when pricing_observation_amount is provided")
        if self.pricing_observation_amount is None and self.pricing_currency is not None:
            raise ValueError("pricing_currency must be absent when pricing_observation_amount is absent")
        return self


class PartnershipInformation(StrictBaseModel):
    id: UUIDValue
    target_market_id: UUIDValue
    partner_name: str = Field(min_length=1, max_length=200)
    partner_type: str = Field(min_length=1)
    relationship_status: PartnershipRelationshipStatus
    capability_summary: str | None = None
    commercial_terms: str | None = None
    evidence_ids: tuple[UUIDValue, ...] | None = None

    @field_validator("partner_type")
    @classmethod
    def validate_partner_type(cls, value: str) -> str:
        if not is_registered_partner_type(value):
            raise ValueError("partner_type must be registered")
        return value


class EntryCostReference(FrozenBaseModel):
    """Structured immutable reference to one or more evidence or calculation inputs."""

    evidence_id: UUIDValue | None = None
    function_id: str | None = Field(default=None, min_length=1)
    tool_id: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def validate_reference(self) -> "EntryCostReference":
        kinds = sum(
            (
                self.evidence_id is not None,
                self.function_id is not None,
                self.tool_id is not None,
            )
        )
        if kinds != 1:
            raise ValueError("entry-cost reference must identify exactly one evidence, function or tool reference")
        if self.function_id is not None and not is_registered_deterministic_function(self.function_id):
            raise ValueError("function_id must identify a registered deterministic function")
        if self.tool_id is not None and not is_registered_deterministic_tool(self.tool_id):
            raise ValueError("tool_id must identify a registered deterministic tool")
        return self


class EstimatedEntryCost(StrictBaseModel):
    id: UUIDValue
    target_market_id: UUIDValue
    cost_category: str = Field(min_length=1)
    estimated_amount: DecimalValue
    currency_code: str = Field(min_length=3, max_length=3)
    calculation_method: str = Field(min_length=1)
    calculation_version: str | None = Field(default=None, min_length=1)
    reporting_period_start: date | None = None
    reporting_period_end: date | None = None
    evidence_ids: tuple[UUIDValue, ...] | None = None
    calculated_from: tuple[EntryCostReference, ...] | None = None
    confidence: QualitativeLevel | None = None
    status: EstimatedEntryCostStatus

    @field_validator("cost_category")
    @classmethod
    def validate_cost_category(cls, value: str) -> str:
        if not is_registered_cost_category(value):
            raise ValueError("cost_category must be registered")
        return value

    @field_validator("calculation_method")
    @classmethod
    def validate_calculation_method(cls, value: str) -> str:
        if not is_registered_calculation_method(value):
            raise ValueError("calculation_method must be registered or an explicit estimate method")
        return value

    @field_validator("currency_code")
    @classmethod
    def validate_currency_code(cls, value: str) -> str:
        if len(value) != 3 or not value.isascii() or not value.isalpha() or not value.isupper():
            raise ValueError("currency_code must be an uppercase three-letter ISO alpha-3 code")
        return value

    @model_validator(mode="after")
    def validate_reporting_period(self) -> "EstimatedEntryCost":
        if (
            self.reporting_period_start is not None
            and self.reporting_period_end is not None
            and self.reporting_period_end < self.reporting_period_start
        ):
            raise ValueError("reporting_period_end must not precede reporting_period_start")
        return self
