from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class CategoryRegistration:
    category_id: str
    display_name: str
    description: str
    details_entity_type: str | None
    is_active: bool
    prototype_status: str


CATEGORY_REGISTRY = MappingProxyType(
    {
        "market_expansion": CategoryRegistration(
            category_id="market_expansion",
            display_name="Market Expansion",
            description="Market expansion decision category.",
            details_entity_type="MarketExpansionDetails",
            is_active=True,
            prototype_status="Implemented",
        ),
        "investment_selection": CategoryRegistration(
            category_id="investment_selection",
            display_name="Investment Selection",
            description="Investment selection decision category.",
            details_entity_type=None,
            is_active=True,
            prototype_status="RegisteredNotImplemented",
        ),
        "supplier_selection": CategoryRegistration(
            category_id="supplier_selection",
            display_name="Supplier Selection",
            description="Supplier selection decision category.",
            details_entity_type=None,
            is_active=True,
            prototype_status="RegisteredNotImplemented",
        ),
        "operational_optimisation": CategoryRegistration(
            category_id="operational_optimisation",
            display_name="Operational Optimisation",
            description="Operational optimisation decision category.",
            details_entity_type=None,
            is_active=True,
            prototype_status="RegisteredNotImplemented",
        ),
    }
)


@dataclass(frozen=True, slots=True)
class SourceRegistration:
    source_category: str
    display_name: str
    can_be_authorised: bool
    prototype_default_authorised: bool


SOURCE_REGISTRY = MappingProxyType(
    {
        "internal_record": SourceRegistration(
            source_category="internal_record",
            display_name="Internal Record",
            can_be_authorised=True,
            prototype_default_authorised=False,
        ),
        "authorised_erp": SourceRegistration(
            source_category="authorised_erp",
            display_name="Authorised ERP",
            can_be_authorised=True,
            prototype_default_authorised=False,
        ),
        "external_document": SourceRegistration(
            source_category="external_document",
            display_name="External Document",
            can_be_authorised=True,
            prototype_default_authorised=False,
        ),
        "synthetic_dataset": SourceRegistration(
            source_category="synthetic_dataset",
            display_name="Synthetic Dataset",
            can_be_authorised=False,
            prototype_default_authorised=False,
        ),
        "user_submission": SourceRegistration(
            source_category="user_submission",
            display_name="User Submission",
            can_be_authorised=False,
            prototype_default_authorised=False,
        ),
        "deterministic_function": SourceRegistration(
            source_category="deterministic_function",
            display_name="Deterministic Function",
            can_be_authorised=False,
            prototype_default_authorised=False,
        ),
        "agent_generated": SourceRegistration(
            source_category="agent_generated",
            display_name="Agent Generated",
            can_be_authorised=False,
            prototype_default_authorised=False,
        ),
    }
)


SOURCE_CATEGORIES = frozenset(SOURCE_REGISTRY.keys())


AUTHORISATION_ELIGIBLE_SOURCE_CATEGORIES = frozenset(
    source_category
    for source_category, registration in SOURCE_REGISTRY.items()
    if registration.can_be_authorised
)


def is_registered_category(category_id: str) -> bool:
    registration = CATEGORY_REGISTRY.get(category_id)
    return registration is not None and registration.is_active


def is_registered_source(source_category: str) -> bool:
    return source_category in SOURCE_REGISTRY


_PARTNER_TYPES = frozenset({"Distributor", "Reseller", "Agent", "JointVenture"})
PARTNER_TYPE_REGISTRY = frozenset(_PARTNER_TYPES)

_COST_CATEGORIES = frozenset({"MarketResearch", "Legal", "Setup", "Operations"})
COST_CATEGORY_REGISTRY = frozenset(_COST_CATEGORIES)

_DETERMINISTIC_CALCULATION_REGISTRY = frozenset({"calculate-entry-cost"})
DETERMINISTIC_CALCULATION_REGISTRY = frozenset(_DETERMINISTIC_CALCULATION_REGISTRY)

_DETERMINISTIC_TOOL_REGISTRY = frozenset()
DETERMINISTIC_TOOL_REGISTRY = frozenset()

EXPLICIT_ESTIMATE_METHODS = frozenset({"explicit-estimate"})


def register_partner_type(value: str) -> bool:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("partner type must be a non-empty string")
    global _PARTNER_TYPES, PARTNER_TYPE_REGISTRY
    if value in _PARTNER_TYPES:
        return False
    _PARTNER_TYPES = _PARTNER_TYPES | {value}
    PARTNER_TYPE_REGISTRY = frozenset(_PARTNER_TYPES)
    return True


def register_cost_category(value: str) -> bool:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("cost category must be a non-empty string")
    global _COST_CATEGORIES, COST_CATEGORY_REGISTRY
    if value in _COST_CATEGORIES:
        return False
    _COST_CATEGORIES = _COST_CATEGORIES | {value}
    COST_CATEGORY_REGISTRY = frozenset(_COST_CATEGORIES)
    return True


def register_deterministic_calculation(value: str) -> bool:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("calculation method must be a non-empty string")
    if value in EXPLICIT_ESTIMATE_METHODS:
        raise ValueError("explicit-estimate is an estimate method, not a deterministic calculation function")
    global _DETERMINISTIC_CALCULATION_REGISTRY, DETERMINISTIC_CALCULATION_REGISTRY
    if value in _DETERMINISTIC_CALCULATION_REGISTRY:
        return False
    _DETERMINISTIC_CALCULATION_REGISTRY = _DETERMINISTIC_CALCULATION_REGISTRY | {value}
    DETERMINISTIC_CALCULATION_REGISTRY = frozenset(_DETERMINISTIC_CALCULATION_REGISTRY)
    return True


def register_deterministic_tool(value: str) -> bool:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("tool identifier must be a non-empty string")
    global _DETERMINISTIC_TOOL_REGISTRY, DETERMINISTIC_TOOL_REGISTRY
    if value in _DETERMINISTIC_TOOL_REGISTRY:
        return False
    _DETERMINISTIC_TOOL_REGISTRY = _DETERMINISTIC_TOOL_REGISTRY | {value}
    DETERMINISTIC_TOOL_REGISTRY = frozenset(_DETERMINISTIC_TOOL_REGISTRY)
    return True


# Public registry constants are immutable frozensets. Consumers needing current
# values after registration should use get_registered_* read functions.


def is_registered_partner_type(value: str) -> bool:
    return value in _PARTNER_TYPES


def is_registered_cost_category(value: str) -> bool:
    return value in _COST_CATEGORIES


def is_registered_calculation_method(value: str) -> bool:
    return value in _DETERMINISTIC_CALCULATION_REGISTRY or value in EXPLICIT_ESTIMATE_METHODS


def is_registered_deterministic_function(value: str) -> bool:
    return value in _DETERMINISTIC_CALCULATION_REGISTRY


def is_registered_deterministic_tool(value: str) -> bool:
    return value in _DETERMINISTIC_TOOL_REGISTRY


def get_registered_partner_types() -> frozenset[str]:
    """Return current registered partner types. Consumers needing live values should use this read function."""
    return frozenset(_PARTNER_TYPES)


def get_registered_cost_categories() -> frozenset[str]:
    """Return current registered cost categories. Consumers needing live values should use this read function."""
    return frozenset(_COST_CATEGORIES)


def get_registered_deterministic_calculations() -> frozenset[str]:
    """Return current deterministic calculation functions. Use this read function for live registry values."""
    return frozenset(_DETERMINISTIC_CALCULATION_REGISTRY)


def get_registered_deterministic_tools() -> frozenset[str]:
    """Return current deterministic tool identifiers. Use this read function for live registry values."""
    return frozenset(_DETERMINISTIC_TOOL_REGISTRY)
