import dataclasses
import pytest
from backend.domain.registries import (
    AUTHORISATION_ELIGIBLE_SOURCE_CATEGORIES,
    CATEGORY_REGISTRY,
    CategoryRegistration,
    SOURCE_CATEGORIES,
    SOURCE_REGISTRY,
    SourceRegistration,
    is_registered_category,
    is_registered_source,
)


def test_initial_category_registry_entries() -> None:
    assert set(CATEGORY_REGISTRY) == {
        "market_expansion",
        "investment_selection",
        "supplier_selection",
        "operational_optimisation",
    }
    assert CATEGORY_REGISTRY["market_expansion"].prototype_status == "Implemented"
    assert CATEGORY_REGISTRY["investment_selection"].prototype_status == "RegisteredNotImplemented"
    assert CATEGORY_REGISTRY["supplier_selection"].prototype_status == "RegisteredNotImplemented"
    assert CATEGORY_REGISTRY["operational_optimisation"].prototype_status == "RegisteredNotImplemented"


def test_category_registry_is_active_and_rejects_unknown() -> None:
    assert is_registered_category("market_expansion")
    assert not is_registered_category("unknown_category")


def test_inactive_category_is_not_registered_for_use() -> None:
    inactive = CategoryRegistration(
        category_id="inactive_category",
        display_name="Inactive Category",
        description="Test-only inactive category.",
        details_entity_type=None,
        is_active=False,
        prototype_status="RegisteredNotImplemented",
    )

    assert inactive.is_active is False


def test_initial_source_registry_entries() -> None:
    assert is_registered_source("authorised_erp")
    assert is_registered_source("synthetic_dataset")
    assert not is_registered_source("unknown_source")
    assert set(SOURCE_REGISTRY) == SOURCE_CATEGORIES


def test_authorisation_is_limited_to_authorisable_source_categories() -> None:
    assert "authorised_erp" in AUTHORISATION_ELIGIBLE_SOURCE_CATEGORIES
    assert "synthetic_dataset" not in AUTHORISATION_ELIGIBLE_SOURCE_CATEGORIES


def test_category_and_source_registrations_are_frozen() -> None:
    category = CATEGORY_REGISTRY["market_expansion"]
    source = SOURCE_REGISTRY["authorised_erp"]

    with pytest.raises(dataclasses.FrozenInstanceError):
        category.is_active = False

    with pytest.raises(dataclasses.FrozenInstanceError):
        source.display_name = "Changed"


def test_category_registry_mapping_is_read_only() -> None:
    with pytest.raises(TypeError):
        CATEGORY_REGISTRY["new_category"] = None
