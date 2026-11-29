from datetime import date
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.domain.common import DataQualityAssessment, QualitativeLevel
from backend.domain.evidence import (
    EvidenceRecord,
    EvidenceStatus,
    EvidenceType,
)


VALID_HASH = "a" * 64


def evidence_data(evidence_type: str = "RetrievedFact") -> dict:
    source_category = {
        "RetrievedFact": "authorised_erp",
        "SyntheticData": "synthetic_dataset",
        "UserAssumption": "user_submission",
        "CalculatedValue": "deterministic_function",
        "GeneratedInterpretation": "agent_generated",
    }[evidence_type]

    data: dict = {
        "id": uuid4(),
        "decision_request_id": uuid4(),
        "evidence_type": evidence_type,
        "source_type": source_category,
        "source_reference": "ERP/SALES/2026-Q3" if evidence_type != "SyntheticData" else "synthetic://market/scenarios/2026-v1",
        "source_name": "Enterprise Sales ERP" if evidence_type == "RetrievedFact" else "Controlled Prototype Source",
        "source_owner": "Enterprise Data Team",
        "is_authorised": evidence_type == "RetrievedFact",
        "authorisation_reference": "governance://approval/evidence-001" if evidence_type == "RetrievedFact" else None,
        "content_hash": VALID_HASH,
        "observed_at_utc": "2026-11-29T12:00:00Z",
        "retrieved_at_utc": "2026-11-29T12:05:00+00:00",
        "reporting_period_start": date(2026, 7, 1),
        "reporting_period_end": date(2026, 9, 30),
        "payload": {"market_size": 125000, "currency": "EUR"},
        "data_quality": DataQualityAssessment(
            assessed_dimensions=frozenset(),
            assessment_basis="No formal scoring scale is defined.",
        ),
        "confidence": "Medium",
        "sensitivity": "Internal",
        "created_by": "reviewer-001" if evidence_type == "UserAssumption" else "system",
        "created_at_utc": "2026-11-29T12:10:00Z",
        "status": "Current",
    }

    if evidence_type == "SyntheticData":
        data["synthetic_provenance"] = {
            "generator": "scenario-loader",
            "dataset_reference": data["source_reference"],
            "dataset_version": "1.0",
            "generated_at_utc": "2026-11-29T11:00:00Z",
        }
    elif evidence_type == "UserAssumption":
        data["user_assumption_provenance"] = {
            "attributed_to": data["created_by"],
            "attribution_basis": "Explicitly supplied by the named reviewer.",
        }
    elif evidence_type == "CalculatedValue":
        data["calculated_provenance"] = {
            "function_id": "calculate-entry-cost",
            "input_evidence_ids": (str(uuid4()),),
        }
    elif evidence_type == "GeneratedInterpretation":
        data["interpretation_provenance"] = {
            "agent_role": "market-research-agent",
            "workflow_execution_id": str(uuid4()),
            "agent_execution_id": str(uuid4()),
        }

    return data


@pytest.mark.parametrize(
    "evidence_type",
    [
        "RetrievedFact",
        "SyntheticData",
        "UserAssumption",
        "CalculatedValue",
        "GeneratedInterpretation",
    ],
)
def test_all_evidence_types_validate(evidence_type: str) -> None:
    model = EvidenceRecord.model_validate(evidence_data(evidence_type))
    assert model.evidence_type == EvidenceType(evidence_type)


def test_retrieved_fact_requires_authorised_source() -> None:
    data = evidence_data("RetrievedFact")
    data["is_authorised"] = False
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_retrieved_fact_rejects_uneligible_source_category() -> None:
    data = evidence_data("RetrievedFact")
    data["source_type"] = "synthetic_dataset"
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_retrieved_fact_requires_source_reference() -> None:
    data = evidence_data("RetrievedFact")
    data["source_reference"] = ""
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_unregistered_source_type_is_rejected() -> None:
    data = evidence_data("RetrievedFact")
    data["source_type"] = "unknown_source"
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_payload_contains_business_evidence_only() -> None:
    model = EvidenceRecord.model_validate(evidence_data("SyntheticData"))

    assert "market_size" in model.payload
    assert "generation_provenance" not in model.payload
    assert model.synthetic_provenance is not None


def test_synthetic_data_requires_generation_provenance() -> None:
    data = evidence_data("SyntheticData")
    data.pop("synthetic_provenance")
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_synthetic_dataset_reference_must_match_provenance() -> None:
    data = evidence_data("SyntheticData")
    data["synthetic_provenance"]["dataset_reference"] = "synthetic://different-dataset"
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_synthetic_data_must_not_be_authorised_as_retrieved_fact() -> None:
    data = evidence_data("SyntheticData")
    data["is_authorised"] = True
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_synthetic_data_requires_synthetic_source_reference() -> None:
    data = evidence_data("SyntheticData")
    data["source_reference"] = ""
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_user_assumption_requires_stable_user_attribution() -> None:
    data = evidence_data("UserAssumption")
    data["created_by"] = ""
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_user_assumption_provenance_must_match_creator() -> None:
    data = evidence_data("UserAssumption")
    data["user_assumption_provenance"]["attributed_to"] = "different-user"
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_calculated_value_requires_function_or_tool_identity() -> None:
    data = evidence_data("CalculatedValue")
    data["calculated_provenance"] = {
        "input_evidence_ids": [str(uuid4())],
    }
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_calculated_value_requires_input_evidence_references() -> None:
    data = evidence_data("CalculatedValue")
    data["calculated_provenance"] = {
        "function_id": "calculate-entry-cost",
    }
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_calculated_value_rejects_invalid_input_uuid() -> None:
    data = evidence_data("CalculatedValue")
    data["calculated_provenance"]["input_evidence_ids"] = ("not-a-uuid",)
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_generated_interpretation_requires_agent_role() -> None:
    data = evidence_data("GeneratedInterpretation")
    data["interpretation_provenance"].pop("agent_role")
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_generated_interpretation_requires_workflow_and_agent_execution_ids() -> None:
    data = evidence_data("GeneratedInterpretation")
    data["interpretation_provenance"].pop("workflow_execution_id")
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_generated_interpretation_rejects_invalid_execution_uuid() -> None:
    data = evidence_data("GeneratedInterpretation")
    data["interpretation_provenance"]["agent_execution_id"] = "not-a-uuid"
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_valid_sha256_format_is_accepted() -> None:
    model = EvidenceRecord.model_validate(evidence_data("RetrievedFact"))
    assert model.content_hash == VALID_HASH


@pytest.mark.parametrize(
    "invalid_hash",
    [
        "A" * 64,
        "f" * 63,
        "g" * 64,
        "sha256:" + "a" * 64,
    ],
)
def test_invalid_sha256_formats_are_rejected(invalid_hash: str) -> None:
    data = evidence_data("RetrievedFact")
    data["content_hash"] = invalid_hash
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_reporting_period_end_must_not_precede_start() -> None:
    data = evidence_data("RetrievedFact")
    data["reporting_period_start"] = date(2026, 12, 31)
    data["reporting_period_end"] = date(2026, 1, 1)
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_retrieved_at_and_observed_at_must_be_utc() -> None:
    data = evidence_data("RetrievedFact")
    data["observed_at_utc"] = "2026-11-29T12:00:00+01:00"
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_invalid_confidence_is_rejected() -> None:
    data = evidence_data("RetrievedFact")
    data["confidence"] = "Critical"
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_invalid_evidence_status_is_rejected() -> None:
    data = evidence_data("RetrievedFact")
    data["status"] = "Archived"
    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_supersession_reference_is_supported() -> None:
    data = evidence_data("RetrievedFact")
    data["supersedes_id"] = uuid4()
    data["status"] = "Superseded"

    model = EvidenceRecord.model_validate(data)

    assert model.status == EvidenceStatus.SUPERSEDED


def test_record_cannot_supersede_itself() -> None:
    data = evidence_data("RetrievedFact")
    record_id = data["id"]
    data["supersedes_id"] = record_id
    data["status"] = "Superseded"

    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_unexpected_fields_are_rejected() -> None:
    data = evidence_data("RetrievedFact")
    data["database_primary_key"] = 123

    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_registered_source_does_not_automatically_authorise_retrieved_fact() -> None:
    data = evidence_data("RetrievedFact")
    data["is_authorised"] = False
    data["authorisation_reference"] = None

    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)


def test_retrieved_fact_requires_authorisation_reference() -> None:
    data = evidence_data("RetrievedFact")
    data["authorisation_reference"] = None

    with pytest.raises(ValidationError):
        EvidenceRecord.model_validate(data)
