from datetime import datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.domain.workflow import (
    AgentExecution,
    ApprovalAction,
    ApprovalCheckpoint,
    ApprovalRecord,
    ApprovalRecordStatus,
    ApprovedSnapshot,
    ModifiedSnapshot,
    ToolCallEvent,
    ToolPermissionSnapshot,
    WorkflowExecution,
)


VALID_HASH = "b" * 64


def workflow_data() -> dict:
    return {
        "id": uuid4(),
        "decision_request_id": uuid4(),
        "workflow_version": "1.0.0",
        "status": "Running",
        "started_at_utc": "2026-11-30T10:00:00Z",
        "completed_at_utc": None,
        "current_stage": "EvidenceAnalysis",
        "stopping_reason": None,
        "error_summary": None,
        "created_at_utc": "2026-11-30T09:59:00Z",
    }


def agent_data() -> dict:
    return {
        "id": uuid4(),
        "workflow_execution_id": uuid4(),
        "agent_role": "evidence-analysis",
        "task_scope": "Analyse authorised evidence",
        "status": "Running",
        "tool_permissions": ToolPermissionSnapshot(allowed_tools=("erp_read", "document_search")),
        "input_reference_ids": (uuid4(),),
        "output_summary": None,
        "error_record": None,
        "started_at_utc": "2026-11-30T10:00:00Z",
        "completed_at_utc": None,
        "stopping_reason": None,
    }


def tool_call_data() -> dict:
    return {
        "id": uuid4(),
        "agent_execution_id": uuid4(),
        "workflow_execution_id": uuid4(),
        "tool_name": "erp_read",
        "tool_version": "1.0.0",
        "started_at_utc": "2026-11-30T10:00:00Z",
        "completed_at_utc": None,
        "status": "Running",
        "input_hash": VALID_HASH,
        "output_reference": None,
        "output_hash": None,
        "error_record": None,
    }


def approval_data(action: str = "Approve") -> dict:
    data = {
        "id": uuid4(),
        "decision_request_id": uuid4(),
        "workflow_execution_id": uuid4(),
        "action": action,
        "checkpoint": "MCDAApproval",
        "reviewer_id": "reviewer-001",
        "reviewer_role": "DecisionReviewer",
        "timestamp_utc": "2026-11-30T10:30:00Z",
        "approved_values": None,
        "modified_values": None,
        "comment": None,
        "target_entity_type": "ApprovedMCDA",
        "target_entity_id": uuid4(),
        "status": "Active",
        "snapshot_hash": VALID_HASH,
    }
    if action == "Approve":
        data["approved_values"] = ApprovedSnapshot(
            entries=(
                {"key": "calculation_method", "value": "WeightedSum"},
            )
        )
    elif action == "Modify":
        data["modified_values"] = ModifiedSnapshot(
            entries=(
                {"key": "weight_market_growth", "value": "0.4"},
            )
        )
    return data


def test_workflow_execution_accepts_valid_required_fields() -> None:
    model = WorkflowExecution.model_validate(workflow_data())
    assert model.status.value == "Running"


@pytest.mark.parametrize(
    "status",
    ["Running", "WaitingApproval", "Completed", "Failed", "Stopped", "Superseded"],
)
def test_workflow_execution_accepts_all_specified_statuses(status: str) -> None:
    data = workflow_data()
    data["status"] = status
    if status in {"Completed", "Failed", "Stopped", "Superseded"}:
        data["completed_at_utc"] = "2026-11-30T10:30:00Z"
    assert WorkflowExecution.model_validate(data).status.value == status


def test_workflow_execution_rejects_invalid_status() -> None:
    data = workflow_data()
    data["status"] = "Archived"
    with pytest.raises(ValidationError):
        WorkflowExecution.model_validate(data)


def test_workflow_execution_rejects_invalid_uuid() -> None:
    data = workflow_data()
    data["decision_request_id"] = "not-a-uuid"
    with pytest.raises(ValidationError):
        WorkflowExecution.model_validate(data)


def test_workflow_execution_rejects_naive_timestamp() -> None:
    data = workflow_data()
    data["started_at_utc"] = datetime(2026, 11, 30, 10, 0)
    with pytest.raises(ValidationError):
        WorkflowExecution.model_validate(data)


def test_workflow_execution_rejects_non_utc_timestamp() -> None:
    data = workflow_data()
    data["started_at_utc"] = "2026-11-30T10:00:00+01:00"
    with pytest.raises(ValidationError):
        WorkflowExecution.model_validate(data)


def test_workflow_execution_rejects_reversed_completion() -> None:
    data = workflow_data()
    data["status"] = "Completed"
    data["completed_at_utc"] = "2026-11-30T09:59:00Z"
    with pytest.raises(ValidationError):
        WorkflowExecution.model_validate(data)


def test_workflow_running_with_completion_is_rejected() -> None:
    data = workflow_data()
    data["completed_at_utc"] = "2026-11-30T10:30:00Z"
    with pytest.raises(ValidationError):
        WorkflowExecution.model_validate(data)


def test_workflow_waiting_approval_with_completion_is_rejected() -> None:
    data = workflow_data()
    data["status"] = "WaitingApproval"
    data["completed_at_utc"] = "2026-11-30T10:30:00Z"
    with pytest.raises(ValidationError):
        WorkflowExecution.model_validate(data)


@pytest.mark.parametrize("status", ["Completed", "Failed", "Stopped", "Superseded"])
def test_workflow_terminal_status_requires_completion(status: str) -> None:
    data = workflow_data()
    data["status"] = status
    with pytest.raises(ValidationError):
        WorkflowExecution.model_validate(data)


@pytest.mark.parametrize("status", ["Completed", "Failed", "Stopped", "Superseded"])
def test_workflow_terminal_status_accepts_completion(status: str) -> None:
    data = workflow_data()
    data["status"] = status
    data["completed_at_utc"] = "2026-11-30T10:30:00Z"
    assert WorkflowExecution.model_validate(data).completed_at_utc is not None


def test_agent_execution_accepts_valid_required_fields() -> None:
    model = AgentExecution.model_validate(agent_data())
    assert model.status.value == "Running"


@pytest.mark.parametrize(
    "status",
    ["Running", "Completed", "Failed", "Stopped", "Superseded"],
)
def test_agent_execution_accepts_all_specified_statuses(status: str) -> None:
    data = agent_data()
    data["status"] = status
    if status in {"Completed", "Failed", "Stopped", "Superseded"}:
        data["completed_at_utc"] = "2026-11-30T10:30:00Z"
    assert AgentExecution.model_validate(data).status.value == status


def test_agent_execution_rejects_invalid_status() -> None:
    data = agent_data()
    data["status"] = "Waiting"
    with pytest.raises(ValidationError):
        AgentExecution.model_validate(data)


def test_agent_execution_rejects_reversed_completion() -> None:
    data = agent_data()
    data["status"] = "Completed"
    data["completed_at_utc"] = "2026-11-30T09:59:00Z"
    with pytest.raises(ValidationError):
        AgentExecution.model_validate(data)


def test_agent_execution_permission_snapshot_is_frozen() -> None:
    model = AgentExecution.model_validate(agent_data())

    with pytest.raises(Exception):
        model.tool_permissions.allowed_tools = ("changed",)


def test_tool_permission_snapshot_uses_immutable_tuple() -> None:
    permissions = ToolPermissionSnapshot(allowed_tools=("erp_read",))
    assert isinstance(permissions.allowed_tools, tuple)


def test_agent_input_references_use_uuid_values() -> None:
    data = agent_data()
    data["input_reference_ids"] = ("not-a-uuid",)
    with pytest.raises(ValidationError):
        AgentExecution.model_validate(data)


def test_tool_call_accepts_valid_required_fields() -> None:
    model = ToolCallEvent.model_validate(tool_call_data())
    assert model.input_hash == VALID_HASH


@pytest.mark.parametrize("status", ["Running", "Completed", "Failed", "Rejected"])
def test_tool_call_accepts_all_specified_statuses(status: str) -> None:
    data = tool_call_data()
    data["status"] = status
    if status in {"Completed", "Failed", "Rejected"}:
        data["completed_at_utc"] = "2026-11-30T10:30:00Z"
    assert ToolCallEvent.model_validate(data).status.value == status


def test_tool_call_rejects_invalid_status() -> None:
    data = tool_call_data()
    data["status"] = "Cancelled"
    with pytest.raises(ValidationError):
        ToolCallEvent.model_validate(data)


def test_tool_call_rejects_reversed_completion() -> None:
    data = tool_call_data()
    data["status"] = "Completed"
    data["completed_at_utc"] = "2026-11-30T09:59:00Z"
    with pytest.raises(ValidationError):
        ToolCallEvent.model_validate(data)


@pytest.mark.parametrize("invalid_hash", ["A" * 64, "b" * 63, "z" * 64])
def test_tool_call_rejects_invalid_input_hash(invalid_hash: str) -> None:
    data = tool_call_data()
    data["input_hash"] = invalid_hash
    with pytest.raises(ValidationError):
        ToolCallEvent.model_validate(data)


def test_tool_call_accepts_valid_output_hash() -> None:
    data = tool_call_data()
    data["output_hash"] = VALID_HASH
    assert ToolCallEvent.model_validate(data).output_hash == VALID_HASH


def test_tool_call_rejects_invalid_output_hash() -> None:
    data = tool_call_data()
    data["output_hash"] = "uppercase-A-not-valid"
    with pytest.raises(ValidationError):
        ToolCallEvent.model_validate(data)


def test_approval_accepts_approve_action() -> None:
    model = ApprovalRecord.model_validate(approval_data("Approve"))
    assert model.action == ApprovalAction.APPROVE


@pytest.mark.parametrize("action", ["Approve", "Reject", "Modify", "Defer", "Escalate"])
def test_approval_accepts_all_specified_actions(action: str) -> None:
    model = ApprovalRecord.model_validate(approval_data(action))
    assert model.action.value == action


@pytest.mark.parametrize(
    "checkpoint",
    ["Uncertainty", "RiskReview", "MCDAApproval", "FinalRecommendationReview"],
)
def test_approval_accepts_all_specified_checkpoints(checkpoint: str) -> None:
    data = approval_data("Defer")
    data["checkpoint"] = checkpoint
    assert ApprovalRecord.model_validate(data).checkpoint.value == checkpoint


def test_approval_rejects_missing_reviewer_id() -> None:
    data = approval_data("Defer")
    data["reviewer_id"] = ""
    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate(data)


def test_approval_rejects_missing_reviewer_role() -> None:
    data = approval_data("Defer")
    data["reviewer_role"] = ""
    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate(data)


def test_approve_action_requires_approved_snapshot() -> None:
    data = approval_data("Approve")
    data["approved_values"] = None
    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate(data)


def test_modify_action_requires_modified_snapshot() -> None:
    data = approval_data("Modify")
    data["modified_values"] = None
    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate(data)


def test_approval_snapshots_are_structurally_distinct() -> None:
    data = approval_data("Modify")
    data["approved_values"] = ApprovedSnapshot(entries=(
        {"key": "calculation_method", "value": "WeightedSum"},
    ))

    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate(data)


def test_approval_snapshot_is_frozen() -> None:
    model = ApprovalRecord.model_validate(approval_data("Approve"))
    assert model.approved_values is not None

    with pytest.raises(Exception):
        model.approved_values.entries = ()


def test_approval_snapshot_entry_is_frozen() -> None:
    model = ApprovalRecord.model_validate(approval_data("Approve"))
    assert model.approved_values is not None

    entry = model.approved_values.entries[0]

    with pytest.raises(ValidationError):
        entry.key = "changed"


def test_modified_snapshot_is_frozen() -> None:
    model = ApprovalRecord.model_validate(approval_data("Modify"))
    assert model.modified_values is not None

    with pytest.raises(ValidationError):
        model.modified_values.entries = ()


def test_approval_rejects_invalid_action() -> None:
    data = approval_data("Unknown")
    data["action"] = "Unknown"
    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate(data)


def test_approval_rejects_invalid_checkpoint() -> None:
    data = approval_data("Defer")
    data["checkpoint"] = "Unknown"
    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate(data)


@pytest.mark.parametrize("invalid_hash", ["A" * 64, "c" * 63, "z" * 64])
def test_approval_rejects_invalid_snapshot_hash(invalid_hash: str) -> None:
    data = approval_data("Defer")
    data["snapshot_hash"] = invalid_hash
    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate(data)


def test_approval_rejects_invalid_uuid() -> None:
    data = approval_data("Defer")
    data["target_entity_id"] = "not-a-uuid"
    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate(data)


def test_approval_rejects_naive_timestamp() -> None:
    data = approval_data("Defer")
    data["timestamp_utc"] = datetime(2026, 11, 30, 10, 30)
    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate(data)


def test_approval_rejects_non_utc_timestamp() -> None:
    data = approval_data("Defer")
    data["timestamp_utc"] = "2026-11-30T10:30:00+01:00"
    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate(data)


def test_approval_rejects_unexpected_field() -> None:
    data = approval_data("Defer")
    data["database_primary_key"] = 123
    with pytest.raises(ValidationError):
        ApprovalRecord.model_validate(data)


def test_workflow_running_with_completion_is_rejected() -> None:
    data = workflow_data()
    data["completed_at_utc"] = "2026-11-30T10:30:00Z"
    with pytest.raises(ValidationError):
        WorkflowExecution.model_validate(data)


def test_workflow_waiting_approval_with_completion_is_rejected() -> None:
    data = workflow_data()
    data["status"] = "WaitingApproval"
    data["completed_at_utc"] = "2026-11-30T10:30:00Z"
    with pytest.raises(ValidationError):
        WorkflowExecution.model_validate(data)


@pytest.mark.parametrize("status", ["Completed", "Failed", "Stopped", "Superseded"])
def test_workflow_terminal_status_requires_completion(status: str) -> None:
    data = workflow_data()
    data["status"] = status
    with pytest.raises(ValidationError):
        WorkflowExecution.model_validate(data)


@pytest.mark.parametrize("status", ["Completed", "Failed", "Stopped", "Superseded"])
def test_workflow_terminal_status_accepts_completion(status: str) -> None:
    data = workflow_data()
    data["status"] = status
    data["completed_at_utc"] = "2026-11-30T10:30:00Z"
    assert WorkflowExecution.model_validate(data).completed_at_utc is not None


def test_agent_running_with_completion_is_rejected() -> None:
    data = agent_data()
    data["completed_at_utc"] = "2026-11-30T10:30:00Z"
    with pytest.raises(ValidationError):
        AgentExecution.model_validate(data)


@pytest.mark.parametrize("status", ["Completed", "Failed", "Stopped", "Superseded"])
def test_agent_terminal_status_requires_completion(status: str) -> None:
    data = agent_data()
    data["status"] = status
    with pytest.raises(ValidationError):
        AgentExecution.model_validate(data)


@pytest.mark.parametrize("status", ["Completed", "Failed", "Stopped", "Superseded"])
def test_agent_terminal_status_accepts_completion(status: str) -> None:
    data = agent_data()
    data["status"] = status
    data["completed_at_utc"] = "2026-11-30T10:30:00Z"
    assert AgentExecution.model_validate(data).completed_at_utc is not None


def test_tool_call_running_with_completion_is_rejected() -> None:
    data = tool_call_data()
    data["completed_at_utc"] = "2026-11-30T10:30:00Z"
    with pytest.raises(ValidationError):
        ToolCallEvent.model_validate(data)


@pytest.mark.parametrize("status", ["Completed", "Failed", "Rejected"])
def test_tool_call_terminal_status_requires_completion(status: str) -> None:
    data = tool_call_data()
    data["status"] = status
    with pytest.raises(ValidationError):
        ToolCallEvent.model_validate(data)


@pytest.mark.parametrize("status", ["Completed", "Failed", "Rejected"])
def test_tool_call_terminal_status_accepts_completion(status: str) -> None:
    data = tool_call_data()
    data["status"] = status
    data["completed_at_utc"] = "2026-11-30T10:30:00Z"
    assert ToolCallEvent.model_validate(data).completed_at_utc is not None
