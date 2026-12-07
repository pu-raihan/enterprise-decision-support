from datetime import datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError
from pydantic_core import ValidationError as PydanticFrozenInstanceError

from backend.domain.recommendation import (
    DecisionRecommendation,
    DecisionRecommendationStatus,
)


def recommendation_data() -> dict:
    return {
        "id": uuid4(),
        "decision_request_id": uuid4(),
        "workflow_execution_id": uuid4(),
        "summary": "Prepare a controlled market-entry recommendation",
        "rationale": "Evidence-supported weighted-sum analysis",
        "status": "Draft",
        "prepared_by": "market-expansion-review-agent",
        "created_at_utc": "2026-12-07T12:00:00Z",
    }


def test_valid_recommendation_with_required_fields_only() -> None:
    model = DecisionRecommendation.model_validate(recommendation_data())
    assert model.status == DecisionRecommendationStatus.DRAFT
    assert model.recommended_alternative_id is None
    assert model.mcda_result_id is None
    assert model.risk_ids is None
    assert model.evidence_ids is None
    assert model.limitations is None
    assert model.recommendation_approval_id is None


def test_valid_recommendation_with_optional_fields_populated() -> None:
    data = recommendation_data()
    data.update({
        "recommended_alternative_id": uuid4(),
        "mcda_result_id": uuid4(),
        "risk_ids": (uuid4(), uuid4()),
        "evidence_ids": (uuid4(), uuid4()),
        "limitations": "Evidence coverage remains incomplete",
        "recommendation_approval_id": uuid4(),
    })
    model = DecisionRecommendation.model_validate(data)
    assert len(model.risk_ids) == 2
    assert len(model.evidence_ids) == 2


@pytest.mark.parametrize("status", [
    "Draft",
    "Prepared",
    "AwaitingReview",
    "ApprovedAsRecommendation",
    "Rejected",
    "Superseded",
])
def test_supported_statuses(status: str) -> None:
    data = recommendation_data()
    data["status"] = status
    model = DecisionRecommendation.model_validate(data)
    assert model.status.value == status


def test_explicit_empty_reference_collections_are_preserved() -> None:
    data = recommendation_data()
    data["risk_ids"] = ()
    data["evidence_ids"] = ()
    model = DecisionRecommendation.model_validate(data)
    assert model.risk_ids == ()
    assert model.evidence_ids == ()


@pytest.mark.parametrize("field", [
    "id",
    "decision_request_id",
    "workflow_execution_id",
    "recommended_alternative_id",
    "mcda_result_id",
    "recommendation_approval_id",
])
def test_rejects_invalid_uuid_fields(field: str) -> None:
    data = recommendation_data()
    data[field] = "not-a-uuid"
    with pytest.raises(ValidationError):
        DecisionRecommendation.model_validate(data)


def test_rejects_invalid_uuid_in_risk_ids() -> None:
    data = recommendation_data()
    data["risk_ids"] = (uuid4(), "not-a-uuid")
    with pytest.raises(ValidationError):
        DecisionRecommendation.model_validate(data)


def test_rejects_invalid_uuid_in_evidence_ids() -> None:
    data = recommendation_data()
    data["evidence_ids"] = (uuid4(), "not-a-uuid")
    with pytest.raises(ValidationError):
        DecisionRecommendation.model_validate(data)


def test_rejects_duplicate_risk_ids() -> None:
    data = recommendation_data()
    duplicate = uuid4()
    data["risk_ids"] = (duplicate, duplicate)
    with pytest.raises(ValidationError):
        DecisionRecommendation.model_validate(data)


def test_rejects_duplicate_evidence_ids() -> None:
    data = recommendation_data()
    duplicate = uuid4()
    data["evidence_ids"] = (duplicate, duplicate)
    with pytest.raises(ValidationError):
        DecisionRecommendation.model_validate(data)


@pytest.mark.parametrize("field", ["summary", "rationale", "prepared_by"])
def test_rejects_empty_required_text(field: str) -> None:
    data = recommendation_data()
    data[field] = ""
    with pytest.raises(ValidationError):
        DecisionRecommendation.model_validate(data)


@pytest.mark.parametrize("field", ["summary", "rationale", "prepared_by"])
def test_rejects_whitespace_only_required_text(field: str) -> None:
    data = recommendation_data()
    data[field] = " \t\n"
    with pytest.raises(ValidationError):
        DecisionRecommendation.model_validate(data)


def test_rejects_empty_optional_limitations() -> None:
    data = recommendation_data()
    data["limitations"] = ""
    with pytest.raises(ValidationError):
        DecisionRecommendation.model_validate(data)


def test_rejects_whitespace_only_optional_limitations() -> None:
    data = recommendation_data()
    data["limitations"] = " \t\n"
    with pytest.raises(ValidationError):
        DecisionRecommendation.model_validate(data)


def test_accepts_valid_utc_timestamp() -> None:
    model = DecisionRecommendation.model_validate(recommendation_data())
    assert model.created_at_utc.isoformat() == "2026-12-07T12:00:00+00:00"


def test_rejects_naive_timestamp() -> None:
    data = recommendation_data()
    data["created_at_utc"] = datetime(2026, 12, 7, 12, 0)
    with pytest.raises(ValidationError):
        DecisionRecommendation.model_validate(data)


def test_rejects_non_utc_timestamp() -> None:
    data = recommendation_data()
    data["created_at_utc"] = "2026-12-07T12:00:00+01:00"
    with pytest.raises(ValidationError):
        DecisionRecommendation.model_validate(data)


def test_normalizes_z_timestamp_to_utc() -> None:
    data = recommendation_data()
    data["created_at_utc"] = "2026-12-07T12:00:00Z"
    model = DecisionRecommendation.model_validate(data)
    assert model.created_at_utc.utcoffset().total_seconds() == 0


def test_rejects_unexpected_field() -> None:
    data = recommendation_data()
    data["execution_permission"] = True
    with pytest.raises(ValidationError):
        DecisionRecommendation.model_validate(data)


@pytest.mark.parametrize("field", ["id", "decision_request_id", "workflow_execution_id"])
def test_rejects_float_or_incompatible_required_identifier(field: str) -> None:
    data = recommendation_data()
    data[field] = 123.45
    with pytest.raises(ValidationError):
        DecisionRecommendation.model_validate(data)


def test_rejects_invalid_status() -> None:
    data = recommendation_data()
    data["status"] = "Approved"
    with pytest.raises(ValidationError):
        DecisionRecommendation.model_validate(data)


def test_model_is_frozen() -> None:
    model = DecisionRecommendation.model_validate(recommendation_data())
    with pytest.raises(PydanticFrozenInstanceError):
        model.summary = "Changed"


def test_nested_collections_are_tuples_and_immutable() -> None:
    data = recommendation_data()
    data["risk_ids"] = (uuid4(),)
    data["evidence_ids"] = (uuid4(),)
    model = DecisionRecommendation.model_validate(data)

    assert isinstance(model.risk_ids, tuple)
    assert isinstance(model.evidence_ids, tuple)

    with pytest.raises(AttributeError):
        model.risk_ids.append(uuid4())
    with pytest.raises(AttributeError):
        model.evidence_ids.append(uuid4())


def test_enum_uuid_and_optional_serialization() -> None:
    data = recommendation_data()
    data.update({
        "recommended_alternative_id": uuid4(),
        "mcda_result_id": uuid4(),
        "risk_ids": (uuid4(),),
        "evidence_ids": (uuid4(),),
        "limitations": "Limited evidence",
        "recommendation_approval_id": uuid4(),
        "status": "ApprovedAsRecommendation",
    })
    model = DecisionRecommendation.model_validate(data)
    dumped = model.model_dump(mode="json")

    assert dumped["status"] == "ApprovedAsRecommendation"
    assert dumped["recommended_alternative_id"] == str(model.recommended_alternative_id)
    assert dumped["created_at_utc"] == "2026-12-07T12:00:00Z"
    assert dumped["risk_ids"] == [str(model.risk_ids[0])]
    assert dumped["evidence_ids"] == [str(model.evidence_ids[0])]


def test_optional_values_serialize_as_explicit_null_when_omitted() -> None:
    model = DecisionRecommendation.model_validate(recommendation_data())
    dumped = model.model_dump(mode="json")

    assert dumped["recommended_alternative_id"] is None
    assert dumped["mcda_result_id"] is None
    assert dumped["risk_ids"] is None
    assert dumped["evidence_ids"] is None
    assert dumped["limitations"] is None
    assert dumped["recommendation_approval_id"] is None
