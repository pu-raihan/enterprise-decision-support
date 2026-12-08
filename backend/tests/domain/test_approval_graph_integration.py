from datetime import datetime
from uuid import uuid4

import pytest

from backend.domain.decision import DecisionRequest
from backend.domain.workflow import (
    ApprovalRecord,
    ApprovedSnapshot,
    WorkflowExecution,
)
from backend.integration.approval_graph import (
    APPROVAL_WORKFLOW,
    REQUEST_APPROVAL,
    validate_approval_graph,
)


VALID_HASH = "c" * 64


def decision_request() -> DecisionRequest:
    return DecisionRequest.model_validate({
        "id": uuid4(),
        "title": "Expand into a target market",
        "category_id": "market_expansion",
        "status": "Draft",
        "created_by": "reviewer-001",
        "created_at_utc": "2026-12-08T12:00:00Z",
        "updated_at_utc": "2026-12-08T12:30:00Z",
        "requested_decision_type": "Market expansion recommendation",
    })


def workflow(request_id, *, workflow_id=None) -> WorkflowExecution:
    return WorkflowExecution.model_validate({
        "id": workflow_id or uuid4(),
        "decision_request_id": request_id,
        "workflow_version": "1.0.0",
        "status": "Running",
        "started_at_utc": "2026-12-08T12:00:00Z",
        "completed_at_utc": None,
        "current_stage": "EvidenceAnalysis",
        "stopping_reason": None,
        "error_summary": None,
        "created_at_utc": "2026-12-08T11:59:00Z",
    })


def approval(request_id, *, approval_id=None, workflow_id=None) -> ApprovalRecord:
    data = {
        "id": approval_id or uuid4(),
        "decision_request_id": request_id,
        "workflow_execution_id": workflow_id,
        "action": "Approve",
        "checkpoint": "MCDAApproval",
        "reviewer_id": "reviewer-001",
        "reviewer_role": "DecisionReviewer",
        "timestamp_utc": "2026-12-08T12:30:00Z",
        "approved_values": ApprovedSnapshot(entries=(
            {"key": "calculation_method", "value": "WeightedSum"},
        )),
        "modified_values": None,
        "comment": None,
        "target_entity_type": "ApprovedMCDA",
        "target_entity_id": uuid4(),
        "status": "Active",
        "snapshot_hash": VALID_HASH,
    }
    return ApprovalRecord.model_validate(data)


def test_empty_workflow_and_approval_tuples_are_valid() -> None:
    report = validate_approval_graph(decision_request(), (), ())
    assert report.is_valid is True


def test_approval_without_workflow_reference_is_valid() -> None:
    request = decision_request()
    report = validate_approval_graph(request, (), (approval(request.id, workflow_id=None),))
    assert report.is_valid is True


def test_approval_references_supplied_request_workflow() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    approval_record = approval(request.id, workflow_id=workflow_record.id)
    report = validate_approval_graph(request, (workflow_record,), (approval_record,))
    assert report.is_valid is True


def test_multiple_approvals_reference_same_valid_workflow() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    report = validate_approval_graph(
        request,
        (workflow_record,),
        (
            approval(request.id, workflow_id=workflow_record.id),
            approval(request.id, workflow_id=workflow_record.id),
        ),
    )
    assert report.is_valid is True


def test_multiple_valid_workflows_and_approvals() -> None:
    request = decision_request()
    first = workflow(request.id)
    second = workflow(request.id)
    report = validate_approval_graph(
        request,
        (first, second),
        (
            approval(request.id, workflow_id=first.id),
            approval(request.id, workflow_id=second.id),
        ),
    )
    assert report.is_valid is True


def test_one_approval_references_another_request() -> None:
    request = decision_request()
    mismatched = approval(uuid4())
    report = validate_approval_graph(request, (), (mismatched,))

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == REQUEST_APPROVAL
    assert issue.source_entity_type == "DecisionRequest"
    assert issue.source_entity_id == request.id
    assert issue.target_entity_type == "ApprovalRecord"
    assert issue.target_entity_id == mismatched.id
    assert issue.explanation == "The approval record references a different decision request."


def test_multiple_mismatched_approvals() -> None:
    request = decision_request()
    mismatched_one = approval(uuid4())
    mismatched_two = approval(uuid4())
    report = validate_approval_graph(request, (), (mismatched_one, mismatched_two))

    ownership_issues = [issue for issue in report.issues if issue.relationship == REQUEST_APPROVAL]
    assert len(ownership_issues) == 2


def test_ownership_mismatch_alongside_valid_workflow_reference() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    mismatched = approval(uuid4(), workflow_id=workflow_record.id)
    report = validate_approval_graph(request, (workflow_record,), (mismatched,))

    assert len(report.issues) == 1
    assert report.issues[0].relationship == REQUEST_APPROVAL


def test_missing_workflow_reference() -> None:
    request = decision_request()
    missing_workflow_id = uuid4()
    approval_record = approval(request.id, workflow_id=missing_workflow_id)
    report = validate_approval_graph(request, (), (approval_record,))

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == APPROVAL_WORKFLOW
    assert issue.source_entity_type == "ApprovalRecord"
    assert issue.source_entity_id == approval_record.id
    assert issue.target_entity_type == "WorkflowExecution"
    assert issue.target_entity_id == missing_workflow_id
    assert issue.explanation == "The approval record references a workflow execution absent from the supplied workflow collection."


def test_multiple_missing_workflow_references() -> None:
    request = decision_request()
    approval_one = approval(request.id, workflow_id=uuid4())
    approval_two = approval(request.id, workflow_id=uuid4())
    report = validate_approval_graph(request, (), (approval_one, approval_two))

    workflow_issues = [issue for issue in report.issues if issue.relationship == APPROVAL_WORKFLOW]
    assert len(workflow_issues) == 2
    assert workflow_issues[0].source_entity_id == approval_one.id
    assert workflow_issues[1].source_entity_id == approval_two.id


def test_reference_to_workflow_belonging_to_another_request() -> None:
    request = decision_request()
    outside_workflow = workflow(uuid4())
    approval_record = approval(request.id, workflow_id=outside_workflow.id)
    report = validate_approval_graph(request, (outside_workflow,), (approval_record,))

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == APPROVAL_WORKFLOW
    assert issue.source_entity_id == approval_record.id
    assert issue.target_entity_id == outside_workflow.id
    assert issue.explanation == "The approval record references a workflow execution outside the supplied request's workflow scope."


def test_multiple_approvals_reference_same_out_of_scope_workflow() -> None:
    request = decision_request()
    outside_workflow = workflow(uuid4())
    approvals = (
        approval(request.id, workflow_id=outside_workflow.id),
        approval(request.id, workflow_id=outside_workflow.id),
    )
    report = validate_approval_graph(request, (outside_workflow,), approvals)

    workflow_issues = [issue for issue in report.issues if issue.relationship == APPROVAL_WORKFLOW]
    assert len(workflow_issues) == 2


def test_missing_and_out_of_scope_references_in_one_invocation() -> None:
    request = decision_request()
    outside_workflow = workflow(uuid4())
    missing_id = uuid4()
    approvals = (
        approval(request.id, workflow_id=missing_id),
        approval(request.id, workflow_id=outside_workflow.id),
    )
    report = validate_approval_graph(request, (outside_workflow,), approvals)

    workflow_issues = [issue for issue in report.issues if issue.relationship == APPROVAL_WORKFLOW]
    assert len(workflow_issues) == 2
    assert workflow_issues[0].target_entity_id == missing_id
    assert workflow_issues[1].target_entity_id == outside_workflow.id


def test_approval_without_workflow_alongside_approval_with_workflow() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    approvals = (
        approval(request.id, workflow_id=None),
        approval(request.id, workflow_id=workflow_record.id),
    )
    report = validate_approval_graph(request, (workflow_record,), approvals)
    assert report.is_valid is True


def test_duplicate_approval_id_twice() -> None:
    request = decision_request()
    duplicated_id = uuid4()
    approvals = (
        approval(request.id, approval_id=duplicated_id),
        approval(request.id, approval_id=duplicated_id),
    )
    report = validate_approval_graph(request, (), approvals)

    duplicate_issues = [issue for issue in report.issues if "same approval ID" in issue.explanation]
    assert len(duplicate_issues) == 1
    issue = duplicate_issues[0]
    assert issue.relationship == REQUEST_APPROVAL
    assert issue.source_entity_type == "DecisionRequest"
    assert issue.source_entity_id == request.id
    assert issue.target_entity_type == "ApprovalRecord"
    assert issue.target_entity_id == duplicated_id


def test_duplicate_approval_id_three_times() -> None:
    request = decision_request()
    duplicated_id = uuid4()
    approvals = tuple(approval(request.id, approval_id=duplicated_id) for _ in range(3))
    report = validate_approval_graph(request, (), approvals)

    duplicate_issues = [issue for issue in report.issues if "same approval ID" in issue.explanation]
    assert len(duplicate_issues) == 1


def test_duplicate_ids_alongside_ownership_and_workflow_issues() -> None:
    request = decision_request()
    duplicated_id = uuid4()
    missing_workflow_id = uuid4()
    mismatched = approval(uuid4(), workflow_id=missing_workflow_id)
    duplicated = (
        approval(request.id, approval_id=duplicated_id, workflow_id=None),
        approval(request.id, approval_id=duplicated_id, workflow_id=None),
    )
    report = validate_approval_graph(request, (), (mismatched, *duplicated))

    ownership_issues = [issue for issue in report.issues if issue.relationship == REQUEST_APPROVAL and "different decision request" in issue.explanation]
    workflow_issues = [issue for issue in report.issues if issue.relationship == APPROVAL_WORKFLOW]
    duplicate_issues = [issue for issue in report.issues if "same approval ID" in issue.explanation]
    assert len(ownership_issues) == 1
    assert len(workflow_issues) == 1
    assert len(duplicate_issues) == 1


def test_more_than_one_duplicate_id_preserves_first_occurrence_order() -> None:
    request = decision_request()
    second_duplicate = uuid4()
    first_duplicate = uuid4()
    approvals = (
        approval(request.id, approval_id=second_duplicate),
        approval(request.id, approval_id=first_duplicate),
        approval(request.id, approval_id=second_duplicate),
        approval(request.id, approval_id=first_duplicate),
    )
    report = validate_approval_graph(request, (), approvals)

    duplicate_issues = [issue for issue in report.issues if "same approval ID" in issue.explanation]
    assert [issue.target_entity_id for issue in duplicate_issues] == [second_duplicate, first_duplicate]


def test_issue_order_follows_category_and_input_order() -> None:
    request = decision_request()
    missing_workflow_id = uuid4()
    mismatched_one = approval(uuid4(), workflow_id=missing_workflow_id)
    second_missing_workflow_id = uuid4()
    mismatched_two = approval(uuid4(), workflow_id=second_missing_workflow_id)
    duplicated_id = uuid4()
    approvals = (
        mismatched_one,
        approval(request.id, approval_id=duplicated_id, workflow_id=None),
        mismatched_two,
        approval(request.id, approval_id=duplicated_id, workflow_id=None),
    )
    report = validate_approval_graph(request, (), approvals)

    ownership_issues = [issue for issue in report.issues if issue.relationship == REQUEST_APPROVAL and "different decision request" in issue.explanation]
    workflow_issues = [issue for issue in report.issues if issue.relationship == APPROVAL_WORKFLOW]
    duplicate_issues = [issue for issue in report.issues if "same approval ID" in issue.explanation]

    assert len(ownership_issues) == 2
    assert [issue.source_entity_id for issue in ownership_issues] == [request.id, request.id]
    assert [issue.target_entity_id for issue in ownership_issues] == [mismatched_one.id, mismatched_two.id]
    assert [issue.target_entity_id for issue in workflow_issues] == [missing_workflow_id, second_missing_workflow_id]
    assert len(duplicate_issues) == 1


def test_supplied_tuples_and_entities_are_not_mutated() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    approval_record = approval(request.id, workflow_id=workflow_record.id)
    workflows = (workflow_record,)
    approvals = (approval_record,)

    original_workflow_ids = tuple(item.id for item in workflows)
    original_approval_ids = tuple(item.id for item in approvals)
    validate_approval_graph(request, workflows, approvals)

    assert tuple(item.id for item in workflows) == original_workflow_ids
    assert tuple(item.id for item in approvals) == original_approval_ids
    assert workflows[0] is workflow_record
    assert approvals[0] is approval_record


def test_repeated_calls_produce_equal_deterministic_reports() -> None:
    request = decision_request()
    outside_workflow = workflow(uuid4())
    missing_id = uuid4()
    approvals = (
        approval(uuid4(), workflow_id=outside_workflow.id),
        approval(request.id, workflow_id=missing_id),
    )

    first = validate_approval_graph(request, (outside_workflow,), approvals)
    second = validate_approval_graph(request, (outside_workflow,), approvals)

    assert first == second
