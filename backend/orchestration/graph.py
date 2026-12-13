from __future__ import annotations

from typing import Any
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import ValidationError

from backend.domain.workflow import WorkflowStatus
from backend.orchestration.errors import InvalidWorkflowStateError
from backend.orchestration.state import (
    HumanCheckpointStatus,
    HumanResponseStatus,
    OrchestrationError,
    PendingHumanCheckpoint,
    WorkflowState,
)


def _validate_initial(state: WorkflowState) -> WorkflowState:
    if state.status in {WorkflowStatus.FAILED, WorkflowStatus.STOPPED, WorkflowStatus.COMPLETED}:
        return state
    if (
        state.pending_checkpoint is not None
        and state.pending_checkpoint.status == HumanCheckpointStatus.PENDING
    ):
        return state
    return state.update(current_stage="initialization", status=WorkflowStatus.RUNNING)


def _analyse(state: WorkflowState) -> WorkflowState:
    if state.status in {WorkflowStatus.FAILED, WorkflowStatus.STOPPED, WorkflowStatus.COMPLETED}:
        return state
    if (
        state.pending_checkpoint is not None
        and state.pending_checkpoint.status == HumanCheckpointStatus.PENDING
    ):
        return state
    return state.update(
        current_stage="deterministic_analysis",
        current_task="Perform bounded deterministic orchestration foundation analysis",
        execution_metadata={**dict(state.execution_metadata), "foundation": True},
    )


def _human_checkpoint(state: WorkflowState) -> WorkflowState:
    if state.status in {WorkflowStatus.FAILED, WorkflowStatus.STOPPED, WorkflowStatus.COMPLETED}:
        return state

    if state.pending_checkpoint is not None:
        pending = state.pending_checkpoint
        if pending.status in {
            HumanCheckpointStatus.RESPONDED,
            HumanCheckpointStatus.DECLINED,
        }:
            return state
        if pending.status == HumanCheckpointStatus.PENDING:
            response = state.human_response
            if response is None:
                return state
            if response.checkpoint_id != pending.checkpoint_id:
                return state.update(
                    status=WorkflowStatus.STOPPED,
                    pending_checkpoint=PendingHumanCheckpoint.model_validate(
                        {**pending.model_dump(), "status": HumanCheckpointStatus.DECLINED}
                    ),
                    error=OrchestrationError(
                        code="INVALID_CHECKPOINT_RESPONSE",
                        message="Human response must reference the pending checkpoint",
                    ),
                )
            if response.status == HumanResponseStatus.APPROVE:
                return state.update(
                    status=WorkflowStatus.RUNNING,
                    pending_checkpoint=PendingHumanCheckpoint.model_validate(
                        {**pending.model_dump(), "status": HumanCheckpointStatus.RESPONDED}
                    ),
                    current_stage="human_response_approved",
                )
            if response.status == HumanResponseStatus.REJECT:
                return state.update(
                    status=WorkflowStatus.STOPPED,
                    pending_checkpoint=PendingHumanCheckpoint.model_validate(
                        {**pending.model_dump(), "status": HumanCheckpointStatus.DECLINED}
                    ),
                    current_stage="human_response_rejected",
                )
            return state.update(
                status=WorkflowStatus.STOPPED,
                pending_checkpoint=pending.model_validate(
                    {**pending.model_dump(), "status": HumanCheckpointStatus.DECLINED}
                ),
                error=OrchestrationError(
                    code="INVALID_HUMAN_RESPONSE",
                    message="The supplied human response was invalid",
                ),
            )

    if state.pending_checkpoint is None:
        checkpoint = PendingHumanCheckpoint(
            checkpoint_id=uuid4(),
            description="Human review is required before orchestration completion",
            status=HumanCheckpointStatus.PENDING,
        )
        return state.update(
            status=WorkflowStatus.WAITING_APPROVAL,
            current_stage="human_checkpoint",
            pending_checkpoint=checkpoint,
        )

    return state


def _complete(state: WorkflowState) -> WorkflowState:
    if state.status == WorkflowStatus.WAITING_APPROVAL:
        return state
    if state.status == WorkflowStatus.STOPPED:
        return state
    if state.status == WorkflowStatus.FAILED:
        return state
    return state.update(status=WorkflowStatus.COMPLETED, current_stage="completed")


def _checkpoint_route(state: WorkflowState) -> str:
    if state.status == WorkflowStatus.WAITING_APPROVAL:
        return "wait"
    if state.status in {WorkflowStatus.FAILED, WorkflowStatus.STOPPED}:
        return "stop"
    if state.pending_checkpoint is not None:
        if state.pending_checkpoint.status == HumanCheckpointStatus.DECLINED:
            return "stop"
        if (
            state.pending_checkpoint.status == HumanCheckpointStatus.RESPONDED
            and state.status == WorkflowStatus.RUNNING
        ):
            return "analyse"
    return "complete"


def _initial_route(state: WorkflowState) -> str:
    if state.status in {WorkflowStatus.FAILED, WorkflowStatus.STOPPED, WorkflowStatus.COMPLETED}:
        return "stop"
    if state.pending_checkpoint is not None:
        if state.pending_checkpoint.status in {
            HumanCheckpointStatus.RESPONDED,
            HumanCheckpointStatus.DECLINED,
        }:
            return "stop"
    return "checkpoint"


def build_orchestration_graph() -> CompiledStateGraph:
    graph = StateGraph(WorkflowState)
    graph.add_node("validate", _validate_initial)
    graph.add_node("analyse", _analyse)
    graph.add_node("human_checkpoint", _human_checkpoint)
    graph.add_node("complete", _complete)

    graph.add_edge(START, "validate")
    graph.add_conditional_edges(
        "validate",
        _initial_route,
        {"checkpoint": "human_checkpoint", "stop": END},
    )
    graph.add_conditional_edges(
        "human_checkpoint",
        _checkpoint_route,
        {
            "wait": END,
            "stop": END,
            "analyse": "analyse",
            "complete": "complete",
        },
    )
    graph.add_edge("analyse", "complete")
    graph.add_edge("complete", END)
    return graph.compile()


def execute_orchestration(
    compiled_graph: CompiledStateGraph,
    initial_state: WorkflowState | dict[str, object],
) -> WorkflowState:
    try:
        if isinstance(initial_state, WorkflowState):
            state = WorkflowState.model_validate(initial_state.model_dump())
        else:
            state = WorkflowState.model_validate(initial_state)
    except ValidationError as exc:
        raise InvalidWorkflowStateError("Invalid initial workflow state", exc) from exc

    try:
        result = compiled_graph.invoke(state.model_dump())
        return WorkflowState.model_validate(result)
    except ValidationError as exc:
        raise InvalidWorkflowStateError("Invalid workflow state during graph execution", exc) from exc
