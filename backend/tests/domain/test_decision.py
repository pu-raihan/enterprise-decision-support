from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.domain.common import (
    AssessmentState,
    QualitativeLevel,
)
from backend.domain.decision import (
    DecisionContext,
    DecisionRequest,
    RiskRecord,
    StrategicAlternative,
)


def decision_request_data(category_id: str = "market_expansion") -> dict:
    decision_id = uuid4()
    return {
        "id": decision_id,
        "title": "Expand into a target market",
        "category_id": category_id,
        "status": "Draft",
        "created_by": "reviewer-001",
        "created_at_utc": "2026-11-29T12:00:00Z",
        "updated_at_utc": "2026-11-29T12:30:00Z",
        "requested_decision_type": "Market expansion recommendation",
    }


def test_decision_request_is_generic_and_accepts_registered_category() -> None:
    model = DecisionRequest.model_validate(decision_request_data())

    assert model.category_id == "market_expansion"
    assert not hasattr(model, "target_markets")


def test_decision_request_rejects_unknown_category() -> None:
    with pytest.raises(ValidationError):
        DecisionRequest.model_validate(decision_request_data("unknown_category"))


def test_decision_request_rejects_category_specific_fields() -> None:
    data = decision_request_data()
    data["target_markets"] = ["France"]

    with pytest.raises(ValidationError):
        DecisionRequest.model_validate(data)


def test_decision_request_rejects_reversed_timestamps() -> None:
    data = decision_request_data()
    data["updated_at_utc"] = "2026-11-28T12:30:00Z"

    with pytest.raises(ValidationError):
        DecisionRequest.model_validate(data)


def test_decision_request_rejects_timezone_offset_other_than_utc() -> None:
    data = decision_request_data()
    data["created_at_utc"] = "2026-11-29T12:00:00+01:00"

    with pytest.raises(ValidationError):
        DecisionRequest.model_validate(data)


def test_decision_context_accepts_valid_horizon() -> None:
    model = DecisionContext.model_validate(
        {
            "id": uuid4(),
            "decision_request_id": uuid4(),
            "objective": "Choose expansion markets",
            "scope": "Initial European market evaluation",
            "constraints": ["No financing assumptions"],
            "decision_horizon_start": date(2027, 1, 1),
            "decision_horizon_end": date(2027, 12, 31),
            "version": 1,
            "status": "Draft",
        }
    )

    assert model.decision_horizon_end > model.decision_horizon_start


def test_decision_context_rejects_reversed_horizon() -> None:
    with pytest.raises(ValidationError):
        DecisionContext.model_validate(
            {
                "id": uuid4(),
                "decision_request_id": uuid4(),
                "objective": "Choose expansion markets",
                "scope": "Initial European market evaluation",
                "constraints": [],
                "decision_horizon_start": "2027-12-31",
                "decision_horizon_end": "2027-01-01",
                "version": 1,
                "status": "Draft",
            }
        )


def test_strategic_alternative_accepts_human_source() -> None:
    model = StrategicAlternative.model_validate(
        {
            "id": uuid4(),
            "decision_request_id": uuid4(),
            "name": "Partner-led entry",
            "description": "Enter through an authorised local partner.",
            "status": "Proposed",
            "source_type": "HumanProposed",
            "created_at_utc": "2026-11-29T12:00:00Z",
        }
    )

    assert model.source_execution_id is None


def test_strategic_alternative_requires_agent_execution_for_agent_source() -> None:
    with pytest.raises(ValidationError):
        StrategicAlternative.model_validate(
            {
                "id": uuid4(),
                "decision_request_id": uuid4(),
                "name": "Direct entry",
                "description": "Enter through a wholly owned operation.",
                "status": "Proposed",
                "source_type": "AgentGenerated",
                "created_at_utc": "2026-11-29T12:00:00Z",
            }
        )


def risk_record_data() -> dict:
    return {
        "id": uuid4(),
        "decision_request_id": uuid4(),
        "title": "Regulatory delay",
        "description": "Market approval may be delayed.",
        "category": "Regulatory",
        "probability_state": "Assessed",
        "impact_state": "Assessed",
        "probability_assessment": "Medium",
        "impact_assessment": "High",
        "confidence": "Medium",
        "assessment_basis": "Regulatory documentation and preliminary review.",
        "status": "Assessed",
        "created_by": "risk-agent-01",
        "created_at_utc": "2026-11-29T12:00:00Z",
    }


def test_risk_accepts_assessed_qualitative_values() -> None:
    model = RiskRecord.model_validate(risk_record_data())

    assert model.probability_assessment == QualitativeLevel.MEDIUM
    assert model.impact_assessment == QualitativeLevel.HIGH


def test_risk_supports_unknown_assessment_states() -> None:
    data = risk_record_data()
    data.pop("probability_assessment")
    data.pop("impact_assessment")
    data["probability_state"] = "Unknown"
    data["impact_state"] = "InsufficientEvidence"

    model = RiskRecord.model_validate(data)

    assert model.probability_state == AssessmentState.UNKNOWN
    assert model.impact_state == AssessmentState.INSUFFICIENT_EVIDENCE


def test_risk_rejects_scale_value_for_unknown_state() -> None:
    data = risk_record_data()
    data["probability_state"] = "Unknown"

    with pytest.raises(ValidationError):
        RiskRecord.model_validate(data)


def test_risk_requires_assessment_with_assessed_state() -> None:
    data = risk_record_data()
    data.pop("impact_assessment")

    with pytest.raises(ValidationError):
        RiskRecord.model_validate(data)


def test_risk_score_requires_assessed_probability_and_impact() -> None:
    data = risk_record_data()
    data["probability_state"] = "Unknown"
    data.pop("probability_assessment")
    data["risk_score"] = Decimal("3.0")

    with pytest.raises(ValidationError):
        RiskRecord.model_validate(data)


def test_risk_accepts_optional_confidence() -> None:
    data = risk_record_data()
    data.pop("confidence")

    model = RiskRecord.model_validate(data)

    assert model.confidence is None


def test_risk_score_accepts_decimal_without_invented_range() -> None:
    data = risk_record_data()
    data["risk_score"] = "999999.125"

    model = RiskRecord.model_validate(data)

    assert model.risk_score == Decimal("999999.125")
