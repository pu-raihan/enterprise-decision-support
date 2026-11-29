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
