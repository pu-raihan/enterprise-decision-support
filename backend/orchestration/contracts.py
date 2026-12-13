from __future__ import annotations

from enum import StrEnum
from typing import Protocol, runtime_checkable

from pydantic import Field, ValidationError

from backend.domain.common import FrozenBaseModel, UUIDValue


class ExecutionStatus(StrEnum):
    SUCCEEDED = "Succeeded"
    FAILED = "Failed"
    STOPPED = "Stopped"


class ExecutionContext(FrozenBaseModel):
    decision_request_id: UUIDValue
    workflow_execution_id: UUIDValue
    agent_execution_id: UUIDValue
    agent_id: str = Field(min_length=1)
    agent_role: str = Field(min_length=1)
    allowed_tool_ids: tuple[str, ...] = ()
    allowed_capabilities: tuple[str, ...] = ()
    task_scope: str = Field(min_length=1)
    context_ids: tuple[UUIDValue, ...] = ()
    evidence_ids: tuple[UUIDValue, ...] = ()
    max_steps: int = Field(default=1, ge=1, le=100)
    human_approval_required: bool = False


class AgentInput(FrozenBaseModel):
    task: str = Field(min_length=1)
    reference_ids: tuple[UUIDValue, ...] = ()


class AgentOutput(FrozenBaseModel):
    summary: str = Field(min_length=1)
    reference_ids: tuple[UUIDValue, ...] = ()


class AgentExecutionResult(FrozenBaseModel):
    status: ExecutionStatus
    output: AgentOutput | None = None
    error: str | None = None
    error_code: str | None = None


class AgentContract(FrozenBaseModel):
    agent_id: str = Field(min_length=1)
    role: str = Field(min_length=1)
    responsibility: str = Field(min_length=1)
    permitted_capabilities: tuple[str, ...] = ()
    permitted_tool_ids: tuple[str, ...] = ()


@runtime_checkable
class AgentProtocol(Protocol):
    @property
    def contract(self) -> AgentContract: ...

    def execute(
        self,
        context: ExecutionContext,
        input: AgentInput,
    ) -> AgentExecutionResult: ...


class ToolInput(FrozenBaseModel):
    values: dict[str, str | int | float | bool] = Field(default_factory=dict)


class ToolOutput(FrozenBaseModel):
    values: dict[str, str | int | float | bool] = Field(default_factory=dict)


class ToolContract(FrozenBaseModel):
    tool_id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    required_capability: str = Field(min_length=1)
    input_keys: tuple[str, ...] = ()
    output_keys: tuple[str, ...] = ()


@runtime_checkable
class ToolProtocol(Protocol):
    @property
    def contract(self) -> ToolContract: ...

    def execute(
        self,
        context: ExecutionContext,
        input: ToolInput,
    ) -> ToolOutput: ...


class DeterministicAgent:
    def __init__(self, contract: AgentContract) -> None:
        self.contract = contract

    def execute(
        self,
        context: ExecutionContext,
        input: AgentInput,
    ) -> AgentExecutionResult:
        try:
            validated_context = ExecutionContext.model_validate(context.model_dump())
            validated_input = AgentInput.model_validate(input.model_dump())
        except ValidationError as exc:
            return AgentExecutionResult(
                status=ExecutionStatus.FAILED,
                error="Invalid agent execution context or input",
                error_code="INVALID_AGENT_INPUT",
            )

        if self.contract.agent_id != validated_context.agent_id:
            return AgentExecutionResult(
                status=ExecutionStatus.FAILED,
                error="Agent identity does not match the execution context",
                error_code="AGENT_IDENTITY_MISMATCH",
            )
        if self.contract.role != validated_context.agent_role:
            return AgentExecutionResult(
                status=ExecutionStatus.FAILED,
                error="Agent role does not match the execution context",
                error_code="AGENT_ROLE_MISMATCH",
            )
        if validated_input.task != validated_context.task_scope:
            return AgentExecutionResult(
                status=ExecutionStatus.FAILED,
                error="Agent input task is outside the execution task scope",
                error_code="TASK_SCOPE_VIOLATION",
            )

        missing_capabilities = set(
            self.contract.permitted_capabilities
        ).difference(validated_context.allowed_capabilities)
        if missing_capabilities:
            return AgentExecutionResult(
                status=ExecutionStatus.FAILED,
                error="Agent required capabilities are missing",
                error_code="MISSING_CAPABILITY",
            )

        missing_tools = set(self.contract.permitted_tool_ids).difference(
            validated_context.allowed_tool_ids
        )
        if missing_tools:
            return AgentExecutionResult(
                status=ExecutionStatus.FAILED,
                error="Agent permitted tools are missing from the execution context",
                error_code="MISSING_TOOL_PERMISSION",
            )

        return AgentExecutionResult(
            status=ExecutionStatus.SUCCEEDED,
            output=AgentOutput(
                summary=f"Deterministic result for: {validated_input.task}",
                reference_ids=validated_input.reference_ids,
            ),
        )
