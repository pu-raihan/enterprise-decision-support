from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.integration.validation import (
    IntegrationValidationIssue,
    IntegrationValidationReport,
)


def issue_data() -> dict:
    return {
        "relationship": "DecisionRequest-to-DecisionContext",
        "source_entity_type": "DecisionRequest",
        "source_entity_id": uuid4(),
        "target_entity_type": "DecisionContext",
        "target_entity_id": uuid4(),
        "explanation": "The decision context references a different request.",
    }


def test_empty_report_is_valid() -> None:
    report = IntegrationValidationReport()
    assert report.issues == ()
    assert report.is_valid is True


def test_default_empty_issues() -> None:
    report = IntegrationValidationReport.model_validate({})
    assert report.issues == ()


def test_one_issue_makes_report_invalid() -> None:
    report = IntegrationValidationReport(
        issues=(IntegrationValidationIssue.model_validate(issue_data()),)
    )
    assert report.is_valid is False


def test_multiple_issues_are_retained() -> None:
    first = IntegrationValidationIssue.model_validate(issue_data())
    second = IntegrationValidationIssue.model_validate({
        **issue_data(),
        "relationship": "DecisionRequest-to-StrategicAlternative",
        "explanation": "The alternative references a different request.",
    })
    report = IntegrationValidationReport(issues=(first, second))

    assert len(report.issues) == 2
    assert report.issues[0].relationship == "DecisionRequest-to-DecisionContext"
    assert report.issues[1].relationship == "DecisionRequest-to-StrategicAlternative"


def test_explicit_tuple_preservation() -> None:
    issue = IntegrationValidationIssue.model_validate(issue_data())
    report = IntegrationValidationReport.model_validate({"issues": (issue,)})
    assert isinstance(report.issues, tuple)
    assert report.issues == (issue,)


def test_issue_and_report_are_frozen() -> None:
    issue = IntegrationValidationIssue.model_validate(issue_data())
    report = IntegrationValidationReport(issues=(issue,))

    with pytest.raises(ValidationError) as issue_exc:
        issue.relationship = "Changed"
    assert issue_exc.value.errors()[0]["type"] == "frozen_instance"

    with pytest.raises(ValidationError) as report_exc:
        report.issues = ()
    assert report_exc.value.errors()[0]["type"] == "frozen_instance"


def test_computed_property_cannot_be_assigned() -> None:
    report = IntegrationValidationReport()
    with pytest.raises(ValidationError) as exc_info:
        report.is_valid = False
    assert exc_info.value.errors()[0]["type"] == "frozen_instance"


@pytest.mark.parametrize("field", ["source_entity_id", "target_entity_id"])
def test_issue_rejects_invalid_uuid(field: str) -> None:
    data = issue_data()
    data[field] = "not-a-uuid"
    with pytest.raises(ValidationError):
        IntegrationValidationIssue.model_validate(data)


@pytest.mark.parametrize("field", ["relationship", "explanation"])
def test_issue_rejects_empty_required_text(field: str) -> None:
    data = issue_data()
    data[field] = ""
    with pytest.raises(ValidationError):
        IntegrationValidationIssue.model_validate(data)


@pytest.mark.parametrize("field", ["relationship", "explanation"])
def test_issue_rejects_whitespace_only_required_text(field: str) -> None:
    data = issue_data()
    data[field] = " \t\n"
    with pytest.raises(ValidationError):
        IntegrationValidationIssue.model_validate(data)


@pytest.mark.parametrize("field", ["source_entity_type", "target_entity_type"])
def test_issue_rejects_empty_optional_entity_type(field: str) -> None:
    data = issue_data()
    data[field] = ""
    with pytest.raises(ValidationError):
        IntegrationValidationIssue.model_validate(data)


@pytest.mark.parametrize("field", ["source_entity_type", "target_entity_type"])
def test_issue_rejects_whitespace_only_optional_entity_type(field: str) -> None:
    data = issue_data()
    data[field] = " \t\n"
    with pytest.raises(ValidationError):
        IntegrationValidationIssue.model_validate(data)


def test_unexpected_issue_fields_are_rejected() -> None:
    data = issue_data()
    data["severity"] = "Error"
    with pytest.raises(ValidationError):
        IntegrationValidationIssue.model_validate(data)


def test_unexpected_report_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        IntegrationValidationReport.model_validate({"issues": (), "is_valid": True})


def test_issue_json_serialization_with_optional_fields() -> None:
    data = issue_data()
    issue = IntegrationValidationIssue.model_validate(data)
    dumped = issue.model_dump(mode="json")

    assert dumped["relationship"] == "DecisionRequest-to-DecisionContext"
    assert dumped["source_entity_id"] == str(issue.source_entity_id)
    assert dumped["target_entity_id"] == str(issue.target_entity_id)
    assert dumped["source_entity_type"] == "DecisionRequest"
    assert dumped["target_entity_type"] == "DecisionContext"


def test_issue_json_serialization_with_optional_fields_omitted() -> None:
    issue = IntegrationValidationIssue.model_validate({
        "relationship": "DecisionRequest-cardinality",
        "explanation": "At least one strategic alternative is required.",
    })
    dumped = issue.model_dump(mode="json")

    assert dumped["source_entity_type"] is None
    assert dumped["source_entity_id"] is None
    assert dumped["target_entity_type"] is None
    assert dumped["target_entity_id"] is None


def test_report_json_serialization() -> None:
    issue = IntegrationValidationIssue.model_validate(issue_data())
    report = IntegrationValidationReport(issues=(issue,))
    dumped = report.model_dump(mode="json")

    assert len(dumped["issues"]) == 1
    assert dumped["issues"][0]["source_entity_id"] == str(issue.source_entity_id)
