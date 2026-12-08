from __future__ import annotations

from collections import Counter

from backend.domain.decision import DecisionRequest
from backend.domain.workflow import ApprovalRecord, WorkflowExecution
from backend.integration.validation import (
    IntegrationValidationIssue,
    IntegrationValidationReport,
)


REQUEST_APPROVAL = "DecisionRequest-to-ApprovalRecord"
APPROVAL_WORKFLOW = "ApprovalRecord-to-WorkflowExecution"


def validate_approval_graph(
    request: DecisionRequest,
    workflows: tuple[WorkflowExecution, ...],
    approvals: tuple[ApprovalRecord, ...],
) -> IntegrationValidationReport:
    issues: list[IntegrationValidationIssue] = []

    # 1. Request-to-approval ownership mismatches.
    for approval in approvals:
        if approval.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=REQUEST_APPROVAL,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="ApprovalRecord",
                target_entity_id=approval.id,
                explanation="The approval record references a different decision request.",
            ))

    # 2. Approval-to-workflow references in approval input order.
    workflow_by_id: dict[object, WorkflowExecution] = {}
    for workflow in workflows:
        workflow_by_id.setdefault(workflow.id, workflow)

    for approval in approvals:
        if approval.workflow_execution_id is None:
            continue

        referenced_workflow = workflow_by_id.get(approval.workflow_execution_id)
        if referenced_workflow is None:
            issues.append(IntegrationValidationIssue(
                relationship=APPROVAL_WORKFLOW,
                source_entity_type="ApprovalRecord",
                source_entity_id=approval.id,
                target_entity_type="WorkflowExecution",
                target_entity_id=approval.workflow_execution_id,
                explanation="The approval record references a workflow execution absent from the supplied workflow collection.",
            ))
        elif referenced_workflow.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=APPROVAL_WORKFLOW,
                source_entity_type="ApprovalRecord",
                source_entity_id=approval.id,
                target_entity_type="WorkflowExecution",
                target_entity_id=approval.workflow_execution_id,
                explanation="The approval record references a workflow execution outside the supplied request's workflow scope.",
            ))

    # 3. Duplicate approval IDs in first-occurrence order.
    approval_id_counts = Counter(approval.id for approval in approvals)
    reported_approval_ids: set[object] = set()
    for approval in approvals:
        duplicated_id = approval.id
        if (
            approval_id_counts[duplicated_id] > 1
            and duplicated_id not in reported_approval_ids
        ):
            reported_approval_ids.add(duplicated_id)
            issues.append(IntegrationValidationIssue(
                relationship=REQUEST_APPROVAL,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="ApprovalRecord",
                target_entity_id=duplicated_id,
                explanation="Multiple supplied approval records use the same approval ID.",
            ))

    return IntegrationValidationReport(issues=tuple(issues))
