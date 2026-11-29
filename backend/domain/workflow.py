from __future__ import annotations

import re
from enum import StrEnum

from pydantic import Field, field_validator, model_validator

from .common import (
    DecimalValue,
    FrozenBaseModel,
    StrictBaseModel,
    UTCDateTime,
    UUIDValue,
)


SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class WorkflowStatus(StrEnum):
    RUNNING = "Running"
    WAITING_APPROVAL = "WaitingApproval"
    COMPLETED = "Completed"
    FAILED = "Failed"
    STOPPED = "Stopped"
    SUPERSEDED = "Superseded"


class AgentExecutionStatus(StrEnum):
    RUNNING = "Running"
    COMPLETED = "Completed"
    FAILED = "Failed"
    STOPPED = "Stopped"
    SUPERSEDED = "Superseded"


class ToolCallStatus(StrEnum):
    RUNNING = "Running"
    COMPLETED = "Completed"
    FAILED = "Failed"
    REJECTED = "Rejected"


class ApprovalAction(StrEnum):
    APPROVE = "Approve"
    REJECT = "Reject"
    MODIFY = "Modify"
    DEFER = "Defer"
    ESCALATE = "Escalate"


class ApprovalCheckpoint(StrEnum):
    UNCERTAINTY = "Uncertainty"
    RISK_REVIEW = "RiskReview"
    MCDA_APPROVAL = "MCDAApproval"
    FINAL_RECOMMENDATION_REVIEW = "FinalRecommendationReview"


class ApprovalRecordStatus(StrEnum):
    ACTIVE = "Active"
    SUPERSEDED = "Superseded"


class ToolPermissionSnapshot(FrozenBaseModel):
    allowed_tools: tuple[str, ...]


class ApprovalSnapshotEntry(FrozenBaseModel):
    key: str = Field(min_length=1)
    value: str | DecimalValue | int | bool | None


class ApprovedSnapshot(FrozenBaseModel):
    entries: tuple[ApprovalSnapshotEntry, ...]


class ModifiedSnapshot(FrozenBaseModel):
    entries: tuple[ApprovalSnapshotEntry, ...]


class WorkflowExecution(StrictBaseModel):
    id: UUIDValue
    decision_request_id: UUIDValue
    workflow_version: str = Field(min_length=1)
    status: WorkflowStatus
    started_at_utc: UTCDateTime
    completed_at_utc: UTCDateTime | None = None
    current_stage: str | None = Field(default=None, min_length=1)
    stopping_reason: str | None = Field(default=None, min_length=1)
    error_summary: str | None = None
    created_at_utc: UTCDateTime

    @model_validator(mode="after")
    def validate_completion_timestamp(self) -> "WorkflowExecution":
        terminal_statuses = {
            WorkflowStatus.COMPLETED,
            WorkflowStatus.FAILED,
            WorkflowStatus.STOPPED,
            WorkflowStatus.SUPERSEDED,
        }

        if self.status in {WorkflowStatus.RUNNING, WorkflowStatus.WAITING_APPROVAL}:
            if self.completed_at_utc is not None:
                raise ValueError("Running or WaitingApproval workflow must not have completed_at_utc")

        if self.status in terminal_statuses and self.completed_at_utc is None:
            raise ValueError("terminal workflow status requires completed_at_utc")

        if self.completed_at_utc is not None and self.completed_at_utc < self.started_at_utc:
            raise ValueError("completed_at_utc must not precede started_at_utc")
        return self


class AgentExecution(StrictBaseModel):
    id: UUIDValue
    workflow_execution_id: UUIDValue
    agent_role: str = Field(min_length=1)
    task_scope: str = Field(min_length=1)
    status: AgentExecutionStatus
    tool_permissions: ToolPermissionSnapshot
    input_reference_ids: tuple[UUIDValue, ...] | None = None
    output_summary: str | None = None
    error_record: str | None = None
    started_at_utc: UTCDateTime
    completed_at_utc: UTCDateTime | None = None
    stopping_reason: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def validate_completion_timestamp(self) -> "AgentExecution":
        terminal_statuses = {
            AgentExecutionStatus.COMPLETED,
            AgentExecutionStatus.FAILED,
            AgentExecutionStatus.STOPPED,
            AgentExecutionStatus.SUPERSEDED,
        }

        if self.status == AgentExecutionStatus.RUNNING and self.completed_at_utc is not None:
            raise ValueError("Running agent execution must not have completed_at_utc")

        if self.status in terminal_statuses and self.completed_at_utc is None:
            raise ValueError("terminal agent status requires completed_at_utc")

        if self.completed_at_utc is not None and self.completed_at_utc < self.started_at_utc:
            raise ValueError("completed_at_utc must not precede started_at_utc")
        return self


class ToolCallEvent(StrictBaseModel):
    id: UUIDValue
    agent_execution_id: UUIDValue
    workflow_execution_id: UUIDValue
    tool_name: str = Field(min_length=1)
    tool_version: str = Field(min_length=1)
    started_at_utc: UTCDateTime
    completed_at_utc: UTCDateTime | None = None
    status: ToolCallStatus
    input_hash: str
    output_reference: str | None = None
    output_hash: str | None = None
    error_record: str | None = None

    @field_validator("input_hash")
    @classmethod
    def validate_input_hash(cls, value: str) -> str:
        if SHA256_PATTERN.fullmatch(value) is None:
            raise ValueError("input_hash must be a lowercase 64-character hexadecimal SHA-256 value")
        return value

    @field_validator("output_hash")
    @classmethod
    def validate_output_hash(cls, value: str | None) -> str | None:
        if value is not None and SHA256_PATTERN.fullmatch(value) is None:
            raise ValueError("output_hash must be a lowercase 64-character hexadecimal SHA-256 value")
        return value

    @model_validator(mode="after")
    def validate_completion_timestamp(self) -> "ToolCallEvent":
        terminal_statuses = {
            ToolCallStatus.COMPLETED,
            ToolCallStatus.FAILED,
            ToolCallStatus.REJECTED,
        }

        if self.status == ToolCallStatus.RUNNING and self.completed_at_utc is not None:
            raise ValueError("Running tool call must not have completed_at_utc")

        if self.status in terminal_statuses and self.completed_at_utc is None:
            raise ValueError("terminal tool-call status requires completed_at_utc")

        if self.completed_at_utc is not None and self.completed_at_utc < self.started_at_utc:
            raise ValueError("completed_at_utc must not precede started_at_utc")
        return self


class ApprovalRecord(StrictBaseModel):
    id: UUIDValue
    decision_request_id: UUIDValue
    workflow_execution_id: UUIDValue | None = None
    action: ApprovalAction
    checkpoint: ApprovalCheckpoint
    reviewer_id: str = Field(min_length=1)
    reviewer_role: str = Field(min_length=1)
    timestamp_utc: UTCDateTime
    approved_values: ApprovedSnapshot | None = None
    modified_values: ModifiedSnapshot | None = None
    comment: str | None = None
    target_entity_type: str = Field(min_length=1)
    target_entity_id: UUIDValue
    status: ApprovalRecordStatus
    snapshot_hash: str

    @field_validator("snapshot_hash")
    @classmethod
    def validate_snapshot_hash(cls, value: str) -> str:
        if SHA256_PATTERN.fullmatch(value) is None:
            raise ValueError("snapshot_hash must be a lowercase 64-character hexadecimal SHA-256 value")
        return value

    @model_validator(mode="after")
    def validate_approval_snapshot(self) -> "ApprovalRecord":
        if self.action == ApprovalAction.APPROVE and self.approved_values is None:
            raise ValueError("Approve action requires approved_values")
        if self.action == ApprovalAction.MODIFY and self.modified_values is None:
            raise ValueError("Modify action requires modified_values")
        if self.approved_values is not None and self.modified_values is not None:
            raise ValueError("approved_values and modified_values must be structurally distinct")
        return self
