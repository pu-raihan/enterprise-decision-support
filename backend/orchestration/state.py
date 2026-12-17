from __future__ import annotations

from enum import StrEnum
from types import MappingProxyType
from typing import Any

from pydantic import ConfigDict, Field, field_validator, model_validator

from backend.domain.common import FrozenBaseModel, UTCDateTime, UUIDValue
from backend.domain.workflow import WorkflowStatus
from backend.orchestration.analysis import (
    ContextInterpretation,
    EvidenceAssessmentResult,
    RiskAnalysisResult,
)


class HumanCheckpointStatus(StrEnum):
    PENDING = "Pending"
    RESPONDED = "Responded"
    DECLINED = "Declined"


class HumanResponseStatus(StrEnum):
    APPROVE = "Approve"
    REJECT = "Reject"
    INVALID = "Invalid"


class PendingHumanCheckpoint(FrozenBaseModel):
    checkpoint_id: UUIDValue
    description: str = Field(min_length=1)
    status: HumanCheckpointStatus = HumanCheckpointStatus.PENDING


class HumanCheckpointResponse(FrozenBaseModel):
    checkpoint_id: UUIDValue
    status: HumanResponseStatus
    comment: str | None = None


class OrchestrationError(FrozenBaseModel):
    code: str = Field(min_length=1)
    message: str = Field(min_length=1)


class WorkflowState(FrozenBaseModel):
    decision_request_id: UUIDValue
    workflow_execution_id: UUIDValue
    current_stage: str | None = Field(default=None, min_length=1)
    status: WorkflowStatus = WorkflowStatus.RUNNING
    current_task: str | None = Field(default=None, min_length=1)
    context_ids: tuple[UUIDValue, ...] = ()
    evidence_ids: tuple[UUIDValue, ...] = ()
    risk_ids: tuple[UUIDValue, ...] = ()
    alternative_ids: tuple[UUIDValue, ...] = ()
    agent_execution_ids: tuple[UUIDValue, ...] = ()
    tool_call_ids: tuple[UUIDValue, ...] = ()
    pending_checkpoint: PendingHumanCheckpoint | None = None
    human_response: HumanCheckpointResponse | None = None
    error: OrchestrationError | None = None
    execution_metadata: MappingProxyType[str, str | int | bool] = Field(default_factory=dict)
    context_interpretation: ContextInterpretation | None = None
    evidence_assessment: EvidenceAssessmentResult | None = None
    risk_analysis: RiskAnalysisResult | None = None

    @model_validator(mode="after")
    def validate_human_checkpoint(self) -> "WorkflowState":
        if self.pending_checkpoint is not None:
            if (
                self.pending_checkpoint.status == HumanCheckpointStatus.PENDING
                and self.status != WorkflowStatus.WAITING_APPROVAL
            ):
                raise ValueError("A pending human checkpoint requires WaitingApproval status")
            if self.human_response is not None:
                if self.human_response.checkpoint_id != self.pending_checkpoint.checkpoint_id:
                    raise ValueError("Human response must target the pending checkpoint")
        if self.human_response is not None and self.pending_checkpoint is None:
            raise ValueError("A human response requires a pending checkpoint")
        if self.status == WorkflowStatus.FAILED and self.error is None:
            raise ValueError("Failed workflow status requires error information")
        return self

    @field_validator("execution_metadata", mode="before")
    @classmethod
    def validate_execution_metadata(
        cls, value: object
    ) -> MappingProxyType[str, str | int | bool]:
        if isinstance(value, MappingProxyType):
            copied = dict(value)
        elif isinstance(value, dict):
            copied = dict(value)
        else:
            raise ValueError("execution_metadata must be a mapping")
        if not all(isinstance(key, str) and isinstance(val, (str, int, bool)) for key, val in copied.items()):
            raise ValueError("execution_metadata keys must be strings and values primitive")
        return MappingProxyType(copied)

    def update(self, **changes: Any) -> "WorkflowState":
        """Validate an updated copy without mutating this state or other fields."""
        return WorkflowState.model_validate(
            {**self.model_dump(), **changes}
        )

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, validate_default=True, arbitrary_types_allowed=True)
