from datetime import datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.domain.human_decision import (
    FinalHumanDecision,
    FinalHumanDecisionCondition,
    FinalHumanDecisionOutcome,
    FinalHumanDecisionStatus,
)


def human_decision_data() -> dict:
    return {
        "id": uuid4(),
        "decision_request_id": uuid4(),
        "decision_outcome": "Approved",
        "reviewer_id": "reviewer-001",
        "reviewer_role": "DecisionMaker",
        "approval_record_id": uuid4(),
        "rationale": "Accept the recommendation",
        "decided_at_utc": "2026-12-07T12:00:00Z",
        "status": "Final",
    }


def test_required_only_construction() -> None:
    model = FinalHumanDecision.model_validate(human_decision_data())
    assert model.status == FinalHumanDecisionStatus.FINAL
    assert model.recommendation_id is None
    assert model.selected_alternative_id is None
    assert model.conditions is None


def test_optional_recommendation_and_alternative_are_populated() -> None:
    data = human_decision_data()
    data["recommendation_id"] = uuid4()
    data["selected_alternative_id"] = uuid4()
    model = FinalHumanDecision.model_validate(data)
    assert model.recommendation_id is not None
    assert model.selected_alternative_id is not None


@pytest.mark.parametrize("outcome", [
    "Approved",
    "ApprovedWithConditions",
    "Deferred",
    "Rejected",
    "Escalated",
])
def test_supported_decision_outcomes(outcome: str) -> None:
    data = human_decision_data()
    data["decision_outcome"] = outcome
    model = FinalHumanDecision.model_validate(data)
    assert model.decision_outcome.value == outcome


@pytest.mark.parametrize("status", ["Final", "Superseded"])
def test_supported_statuses(status: str) -> None:
    data = human_decision_data()
    data["status"] = status
    model = FinalHumanDecision.model_validate(data)
    assert model.status.value == status


def test_conditions_omitted() -> None:
    model = FinalHumanDecision.model_validate(human_decision_data())
    assert model.conditions is None


def test_conditions_explicit_empty_collection() -> None:
    data = human_decision_data()
    data["conditions"] = ()
    model = FinalHumanDecision.model_validate(data)
    assert model.conditions == ()


def test_conditions_populated() -> None:
    data = human_decision_data()
    data["conditions"] = (
        {"id": uuid4(), "description": "Complete legal review"},
        {"description": "Confirm budget availability"},
    )
    model = FinalHumanDecision.model_validate(data)
    assert len(model.conditions) == 2
    assert isinstance(model.conditions, tuple)


@pytest.mark.parametrize("field", [
    "id",
    "decision_request_id",
    "recommendation_id",
    "selected_alternative_id",
    "approval_record_id",
])
def test_rejects_invalid_uuid_fields(field: str) -> None:
    data = human_decision_data()
    data[field] = "not-a-uuid"
    with pytest.raises(ValidationError):
        FinalHumanDecision.model_validate(data)


def test_rejects_invalid_condition_id_uuid() -> None:
    data = human_decision_data()
    data["conditions"] = ({"id": "not-a-uuid", "description": "Valid condition"},)
    with pytest.raises(ValidationError):
        FinalHumanDecision.model_validate(data)


def test_accepts_valid_utc_timestamp() -> None:
    model = FinalHumanDecision.model_validate(human_decision_data())
    assert model.decided_at_utc.isoformat() == "2026-12-07T12:00:00+00:00"


def test_rejects_naive_timestamp() -> None:
    data = human_decision_data()
    data["decided_at_utc"] = datetime(2026, 12, 7, 12, 0)
    with pytest.raises(ValidationError):
        FinalHumanDecision.model_validate(data)


def test_rejects_non_utc_timestamp() -> None:
    data = human_decision_data()
    data["decided_at_utc"] = "2026-12-07T12:00:00+01:00"
    with pytest.raises(ValidationError):
        FinalHumanDecision.model_validate(data)


def test_normalizes_z_timestamp_to_utc() -> None:
    data = human_decision_data()
    data["decided_at_utc"] = "2026-12-07T12:00:00Z"
    model = FinalHumanDecision.model_validate(data)
    assert model.decided_at_utc.utcoffset().total_seconds() == 0


@pytest.mark.parametrize("field", ["reviewer_id", "reviewer_role", "rationale"])
def test_rejects_empty_required_text(field: str) -> None:
    data = human_decision_data()
    data[field] = ""
    with pytest.raises(ValidationError):
        FinalHumanDecision.model_validate(data)


@pytest.mark.parametrize("field", ["reviewer_id", "reviewer_role", "rationale"])
def test_rejects_whitespace_only_required_text(field: str) -> None:
    data = human_decision_data()
    data[field] = " \t\n"
    with pytest.raises(ValidationError):
        FinalHumanDecision.model_validate(data)


@pytest.mark.parametrize("description", ["", " \t\n"])
def test_rejects_empty_or_whitespace_condition_description(description: str) -> None:
    data = human_decision_data()
    data["conditions"] = ({"description": description},)
    with pytest.raises(ValidationError):
        FinalHumanDecision.model_validate(data)


def test_rejects_invalid_decision_outcome() -> None:
    data = human_decision_data()
    data["decision_outcome"] = "ApprovedWithoutConditions"
    with pytest.raises(ValidationError):
        FinalHumanDecision.model_validate(data)


def test_rejects_invalid_status() -> None:
    data = human_decision_data()
    data["status"] = "Draft"
    with pytest.raises(ValidationError):
        FinalHumanDecision.model_validate(data)


def test_rejects_unexpected_fields() -> None:
    data = human_decision_data()
    data["execution_authorization"] = True
    with pytest.raises(ValidationError):
        FinalHumanDecision.model_validate(data)


def test_required_identifiers_reject_float_and_incompatible_types() -> None:
    data = human_decision_data()
    data["approval_record_id"] = 123.45
    with pytest.raises(ValidationError):
        FinalHumanDecision.model_validate(data)


def test_model_is_frozen() -> None:
    model = FinalHumanDecision.model_validate(human_decision_data())
    with pytest.raises(ValidationError) as exc_info:
        model.rationale = "Changed"
    assert exc_info.value.errors()[0]["type"] == "frozen_instance"


def test_conditions_are_tuples_and_nested_conditions_are_frozen() -> None:
    data = human_decision_data()
    data["conditions"] = ({"description": "Complete legal review"},)
    model = FinalHumanDecision.model_validate(data)

    assert isinstance(model.conditions, tuple)
    with pytest.raises(ValidationError) as exc_info:
        model.conditions[0].description = "Changed"
    assert exc_info.value.errors()[0]["type"] == "frozen_instance"


def test_json_serialization() -> None:
    data = human_decision_data()
    data.update({
        "recommendation_id": uuid4(),
        "selected_alternative_id": uuid4(),
        "decision_outcome": "ApprovedWithConditions",
        "conditions": ({"id": uuid4(), "description": "Complete legal review"},),
        "status": "Final",
    })
    model = FinalHumanDecision.model_validate(data)
    dumped = model.model_dump(mode="json")

    assert dumped["decision_outcome"] == "ApprovedWithConditions"
    assert dumped["status"] == "Final"
    assert dumped["recommendation_id"] == str(model.recommendation_id)
    assert dumped["selected_alternative_id"] == str(model.selected_alternative_id)
    assert dumped["decided_at_utc"] == "2026-12-07T12:00:00Z"
    assert dumped["conditions"][0]["id"] == str(model.conditions[0].id)


def test_optional_values_serialize_as_explicit_null() -> None:
    model = FinalHumanDecision.model_validate(human_decision_data())
    dumped = model.model_dump(mode="json")

    assert dumped["recommendation_id"] is None
    assert dumped["selected_alternative_id"] is None
    assert dumped["conditions"] is None


def test_no_execution_related_fields() -> None:
    data = human_decision_data()
    model = FinalHumanDecision.model_validate(data)
    assert not hasattr(model, "execution_permission")
    assert not hasattr(model, "execution_status")
    assert not hasattr(model, "execution_command")
