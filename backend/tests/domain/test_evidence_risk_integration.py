from datetime import date
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.domain.common import DataQualityAssessment
from backend.domain.decision import DecisionRequest, RiskRecord
from backend.domain.evidence import EvidenceRecord
from backend.integration.evidence_risk import (
    EVIDENCE_RELATIONSHIP,
    RISK_EVIDENCE_RELATIONSHIP,
    RISK_RELATIONSHIP,
    SUPERSESSION_RELATIONSHIP,
    validate_evidence_and_risks,
)


VALID_HASH = "a" * 64


def decision_request() -> DecisionRequest:
    return DecisionRequest.model_validate({
        "id": uuid4(),
        "title": "Expand into a target market",
        "category_id": "market_expansion",
        "status": "Draft",
        "created_by": "reviewer-001",
        "created_at_utc": "2026-12-07T12:00:00Z",
        "updated_at_utc": "2026-12-07T12:30:00Z",
        "requested_decision_type": "Market expansion recommendation",
    })


def evidence(request_id, *, evidence_id=None, supersedes_id=None) -> EvidenceRecord:
    return EvidenceRecord.model_validate({
        "id": evidence_id or uuid4(),
        "decision_request_id": request_id,
        "evidence_type": "RetrievedFact",
        "source_type": "authorised_erp",
        "source_reference": "ERP/SALES/2026-Q3",
        "source_name": "Enterprise Sales ERP",
        "source_owner": "Enterprise Data Team",
        "is_authorised": True,
        "authorisation_reference": "governance://approval/evidence-001",
        "content_hash": VALID_HASH,
        "observed_at_utc": "2026-12-07T10:00:00Z",
        "retrieved_at_utc": "2026-12-07T10:05:00Z",
        "reporting_period_start": date(2026, 7, 1),
        "reporting_period_end": date(2026, 9, 30),
        "payload": {"market_size": 125000, "currency": "EUR"},
        "data_quality": DataQualityAssessment(
            assessed_dimensions=frozenset(),
            assessment_basis="No formal scoring scale is defined.",
        ),
        "confidence": "Medium",
        "sensitivity": "Internal",
        "created_by": "reviewer-001",
        "created_at_utc": "2026-12-07T10:10:00Z",
        "supersedes_id": supersedes_id,
        "status": "Current",
    })


def risk(request_id, *, risk_id=None, evidence_ids=None) -> RiskRecord:
    data = {
        "id": risk_id or uuid4(),
        "decision_request_id": request_id,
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
        "created_at_utc": "2026-12-07T12:00:00Z",
    }
    if evidence_ids is not None:
        data["evidence_ids"] = evidence_ids
    return RiskRecord.model_validate(data)


def test_matching_request_evidence_and_risk_is_valid() -> None:
    request = decision_request()
    evidence_record = evidence(request.id)
    report = validate_evidence_and_risks(
        request,
        (evidence_record,),
        (risk(request.id, evidence_ids=[evidence_record.id]),),
    )
    assert report.is_valid is True


def test_empty_evidence_collection_is_valid() -> None:
    request = decision_request()
    report = validate_evidence_and_risks(request, (), ())
    assert report.is_valid is True


def test_empty_risk_collection_is_valid() -> None:
    request = decision_request()
    evidence_record = evidence(request.id)
    report = validate_evidence_and_risks(request, (evidence_record,), ())
    assert report.is_valid is True


def test_both_collections_empty_is_valid() -> None:
    report = validate_evidence_and_risks(decision_request(), (), ())
    assert report.is_valid is True


def test_risk_with_evidence_ids_none_is_valid() -> None:
    request = decision_request()
    report = validate_evidence_and_risks(request, (), (risk(request.id, evidence_ids=None),))
    assert report.is_valid is True


def test_risk_with_empty_evidence_ids_is_valid() -> None:
    request = decision_request()
    report = validate_evidence_and_risks(request, (), (risk(request.id, evidence_ids=[]),))
    assert report.is_valid is True


def test_risk_references_multiple_supplied_evidence_records() -> None:
    request = decision_request()
    evidence_one = evidence(request.id)
    evidence_two = evidence(request.id)
    report = validate_evidence_and_risks(
        request,
        (evidence_one, evidence_two),
        (risk(request.id, evidence_ids=[evidence_one.id, evidence_two.id]),),
    )
    assert report.is_valid is True


def test_evidence_supersedes_none_is_valid() -> None:
    request = decision_request()
    evidence_record = evidence(request.id, supersedes_id=None)
    report = validate_evidence_and_risks(request, (evidence_record,), ())
    assert report.is_valid is True


def test_evidence_supersedes_supplied_record_is_valid() -> None:
    request = decision_request()
    target = evidence(request.id)
    replacement = evidence(request.id, supersedes_id=target.id)
    report = validate_evidence_and_risks(request, (target, replacement), ())
    assert report.is_valid is True


def test_cross_request_evidence_reference_is_not_rejected() -> None:
    request = decision_request()
    other_request_id = uuid4()
    evidence_record = evidence(other_request_id)

    report = validate_evidence_and_risks(
        request,
        (evidence_record,),
        (risk(request.id, evidence_ids=[evidence_record.id]),),
    )

    cross_request_issues = [issue for issue in report.issues if issue.relationship == EVIDENCE_RELATIONSHIP]
    assert len(cross_request_issues) == 1
    assert not any(issue.relationship == RISK_EVIDENCE_RELATIONSHIP for issue in report.issues)


def test_evidence_references_another_request() -> None:
    request = decision_request()
    mismatched = evidence(uuid4())
    report = validate_evidence_and_risks(request, (mismatched,), ())

    assert not report.is_valid
    issue = report.issues[0]
    assert issue.relationship == EVIDENCE_RELATIONSHIP
    assert issue.source_entity_type == "DecisionRequest"
    assert issue.source_entity_id == request.id
    assert issue.target_entity_type == "EvidenceRecord"
    assert issue.target_entity_id == mismatched.id


def test_multiple_evidence_records_reference_different_requests() -> None:
    request = decision_request()
    mismatched_one = evidence(uuid4())
    mismatched_two = evidence(uuid4())
    report = validate_evidence_and_risks(request, (mismatched_one, mismatched_two), ())

    ownership_issues = [issue for issue in report.issues if issue.relationship == EVIDENCE_RELATIONSHIP]
    assert len(ownership_issues) == 2


def test_duplicate_evidence_id_once() -> None:
    request = decision_request()
    duplicated_id = uuid4()
    records = (evidence(request.id, evidence_id=duplicated_id), evidence(request.id, evidence_id=duplicated_id))
    report = validate_evidence_and_risks(request, records, ())

    duplicate_issues = [issue for issue in report.issues if "same evidence ID" in issue.explanation]
    assert len(duplicate_issues) == 1


def test_evidence_id_three_times_still_once() -> None:
    request = decision_request()
    duplicated_id = uuid4()
    records = tuple(evidence(request.id, evidence_id=duplicated_id) for _ in range(3))
    report = validate_evidence_and_risks(request, records, ())

    duplicate_issues = [issue for issue in report.issues if "same evidence ID" in issue.explanation]
    assert len(duplicate_issues) == 1


def test_supersession_target_absent() -> None:
    request = decision_request()
    missing_target = uuid4()
    replacement = evidence(request.id, supersedes_id=missing_target)
    report = validate_evidence_and_risks(request, (replacement,), ())

    supersession_issues = [issue for issue in report.issues if issue.relationship == SUPERSESSION_RELATIONSHIP]
    assert len(supersession_issues) == 1
    issue = supersession_issues[0]
    assert issue.source_entity_type == "EvidenceRecord"
    assert issue.source_entity_id == replacement.id
    assert issue.target_entity_type == "EvidenceRecord"
    assert issue.target_entity_id == missing_target


def test_multiple_missing_supersession_targets() -> None:
    request = decision_request()
    missing_one = uuid4()
    missing_two = uuid4()
    report = validate_evidence_and_risks(
        request,
        (
            evidence(request.id, supersedes_id=missing_one),
            evidence(request.id, supersedes_id=missing_two),
        ),
        (),
    )

    supersession_issues = [issue for issue in report.issues if issue.relationship == SUPERSESSION_RELATIONSHIP]
    assert len(supersession_issues) == 2


def test_self_reference_remains_entity_local_validation() -> None:
    request = decision_request()
    record_id = uuid4()
    with pytest.raises(ValidationError):
        evidence(request.id, evidence_id=record_id, supersedes_id=record_id)


def test_risk_references_another_request() -> None:
    request = decision_request()
    mismatched = risk(uuid4())
    report = validate_evidence_and_risks(request, (), (mismatched,))

    ownership_issues = [issue for issue in report.issues if issue.relationship == RISK_RELATIONSHIP]
    assert len(ownership_issues) == 1


def test_multiple_risks_reference_different_requests() -> None:
    request = decision_request()
    mismatched_one = risk(uuid4())
    mismatched_two = risk(uuid4())
    report = validate_evidence_and_risks(request, (), (mismatched_one, mismatched_two))

    ownership_issues = [issue for issue in report.issues if issue.relationship == RISK_RELATIONSHIP]
    assert len(ownership_issues) == 2


def test_duplicate_risk_id_once() -> None:
    request = decision_request()
    duplicated_id = uuid4()
    risks = (risk(request.id, risk_id=duplicated_id), risk(request.id, risk_id=duplicated_id))
    report = validate_evidence_and_risks(request, (), risks)

    duplicate_issues = [issue for issue in report.issues if "same risk ID" in issue.explanation]
    assert len(duplicate_issues) == 1


def test_risk_id_three_times_still_once() -> None:
    request = decision_request()
    duplicated_id = uuid4()
    risks = tuple(risk(request.id, risk_id=duplicated_id) for _ in range(3))
    report = validate_evidence_and_risks(request, (), risks)

    duplicate_issues = [issue for issue in report.issues if "same risk ID" in issue.explanation]
    assert len(duplicate_issues) == 1


def test_one_missing_evidence_reference() -> None:
    request = decision_request()
    missing = uuid4()
    report = validate_evidence_and_risks(request, (), (risk(request.id, evidence_ids=[missing]),))

    missing_issues = [issue for issue in report.issues if issue.relationship == RISK_EVIDENCE_RELATIONSHIP]
    assert len(missing_issues) == 1
    assert missing_issues[0].target_entity_id == missing


def test_multiple_missing_evidence_references() -> None:
    request = decision_request()
    missing_one = uuid4()
    missing_two = uuid4()
    report = validate_evidence_and_risks(
        request,
        (),
        (risk(request.id, evidence_ids=[missing_one, missing_two]),),
    )

    missing_issues = [issue for issue in report.issues if issue.relationship == RISK_EVIDENCE_RELATIONSHIP]
    assert len(missing_issues) == 2


def test_risk_references_present_and_missing_evidence() -> None:
    request = decision_request()
    present = evidence(request.id)
    missing = uuid4()
    report = validate_evidence_and_risks(
        request,
        (present,),
        (risk(request.id, evidence_ids=[present.id, missing]),),
    )

    missing_issues = [issue for issue in report.issues if issue.relationship == RISK_EVIDENCE_RELATIONSHIP]
    assert len(missing_issues) == 1
    assert missing_issues[0].target_entity_id == missing


def test_multiple_risks_reference_missing_evidence() -> None:
    request = decision_request()
    missing = uuid4()
    report = validate_evidence_and_risks(
        request,
        (),
        (
            risk(request.id, evidence_ids=[missing]),
            risk(request.id, evidence_ids=[missing]),
        ),
    )

    missing_issues = [issue for issue in report.issues if issue.relationship == RISK_EVIDENCE_RELATIONSHIP]
    assert len(missing_issues) == 2


def test_duplicate_uuid_inside_risk_evidence_ids_is_not_rejected() -> None:
    request = decision_request()
    evidence_record = evidence(request.id)
    duplicate = evidence_record.id
    report = validate_evidence_and_risks(
        request,
        (evidence_record,),
        (risk(request.id, evidence_ids=[duplicate, duplicate]),),
    )

    assert report.is_valid is True


def test_evidence_ownership_mismatch_plus_missing_supersession_target() -> None:
    request = decision_request()
    mismatched = evidence(uuid4(), supersedes_id=uuid4())
    report = validate_evidence_and_risks(request, (mismatched,), ())

    assert len(report.issues) == 2


def test_risk_ownership_mismatch_plus_missing_evidence_reference() -> None:
    request = decision_request()
    missing = uuid4()
    mismatched_risk = risk(uuid4(), evidence_ids=[missing])
    report = validate_evidence_and_risks(request, (), (mismatched_risk,))

    assert len(report.issues) == 2


def test_duplicate_evidence_and_risk_ids_together() -> None:
    request = decision_request()
    evidence_id = uuid4()
    risk_id = uuid4()
    report = validate_evidence_and_risks(
        request,
        (evidence(request.id, evidence_id=evidence_id), evidence(request.id, evidence_id=evidence_id)),
        (risk(request.id, risk_id=risk_id), risk(request.id, risk_id=risk_id)),
    )

    assert len(report.issues) == 2


def test_several_independent_errors_accumulate() -> None:
    request = decision_request()
    evidence_id = uuid4()
    risk_id = uuid4()
    missing_reference = uuid4()
    missing_target = uuid4()
    report = validate_evidence_and_risks(
        request,
        (
            evidence(uuid4(), evidence_id=evidence_id, supersedes_id=missing_target),
            evidence(request.id, evidence_id=evidence_id),
        ),
        (
            risk(request.id, risk_id=risk_id, evidence_ids=[missing_reference]),
            risk(uuid4(), risk_id=risk_id),
        ),

    )

    assert report.is_valid is False
    assert len(report.issues) >= 6


def test_supplied_tuples_and_entities_are_not_mutated() -> None:
    request = decision_request()
    evidence_record = evidence(request.id)
    risk_record = risk(request.id, evidence_ids=[evidence_record.id])
    evidence_records = (evidence_record,)
    risks = (risk_record,)

    original_evidence_ids = tuple(item.id for item in evidence_records)
    original_risk_ids = tuple(item.id for item in risks)
    validate_evidence_and_risks(request, evidence_records, risks)

    assert tuple(item.id for item in evidence_records) == original_evidence_ids
    assert tuple(item.id for item in risks) == original_risk_ids
    assert evidence_records[0] is evidence_record
    assert risks[0] is risk_record


def test_repeated_calls_produce_equivalent_deterministic_reports() -> None:
    request = decision_request()
    evidence_record = evidence(request.id)
    risk_record = risk(request.id, evidence_ids=[uuid4(), evidence_record.id])
    evidence_records = (evidence_record,)
    risks = (risk_record,)

    first = validate_evidence_and_risks(request, evidence_records, risks)
    second = validate_evidence_and_risks(request, evidence_records, risks)

    assert first == second
