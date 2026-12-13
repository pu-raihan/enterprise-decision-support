from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.domain.workflow import WorkflowStatus
from backend.orchestration.contracts import (
    AgentContract,
    AgentInput,
    DeterministicAgent,
    ExecutionContext,
    ExecutionStatus,
    ToolContract,
    ToolInput,
    ToolOutput,
)
from backend.orchestration.errors import (
    DuplicateToolRegistrationError,
    InvalidExecutionContextError,
    InvalidToolContractError,
    InvalidToolInputError,
    InvalidToolOutputError,
    InvalidWorkflowStateError,
    MissingPermissionError,
    ToolExecutionError,
)
from backend.orchestration.graph import build_orchestration_graph, execute_orchestration
from backend.orchestration.state import (
    HumanCheckpointResponse,
    HumanCheckpointStatus,
    HumanResponseStatus,
    PendingHumanCheckpoint,
    WorkflowState,
)
from backend.orchestration.tools import ToolRegistry


def valid_state() -> WorkflowState:
    return WorkflowState(
        decision_request_id=uuid4(),
        workflow_execution_id=uuid4(),
        current_task="Perform bounded analysis",
    )


def valid_context() -> ExecutionContext:
    return ExecutionContext(
        decision_request_id=uuid4(),
        workflow_execution_id=uuid4(),
        agent_execution_id=uuid4(),
        agent_id="context-agent",
        agent_role="EnterpriseContextInterpreter",
        allowed_tool_ids=("bounded-summary",),
        allowed_capabilities=("summarize_context",),
        task_scope="Perform bounded analysis",
        max_steps=1,
        human_approval_required=True,
    )


class BoundedTool:
    def __init__(self) -> None:
        self.calls = 0
        self.contract = ToolContract(
            tool_id="bounded-summary",
            description="Create a deterministic bounded summary",
            required_capability="summarize_context",
            input_keys=("text",),
            output_keys=("summary",),
        )

    def execute(self, context: ExecutionContext, input: ToolInput) -> ToolOutput:
        self.calls += 1
        return ToolOutput(values={"summary": str(input.values.get("text", ""))})


class FailingTool:
    contract = ToolContract(
        tool_id="failing-tool",
        description="A deterministic failing test tool",
        required_capability="test_failure",
        input_keys=("text",),
        output_keys=("summary",),
    )

    def execute(self, context: ExecutionContext, input: ToolInput) -> ToolOutput:
        raise RuntimeError("synthetic tool failure")


def test_valid_initial_workflow_state() -> None:
    state = valid_state()

    assert state.status == WorkflowStatus.RUNNING
    assert state.pending_checkpoint is None


def test_invalid_required_workflow_identifiers_are_rejected() -> None:
    with pytest.raises(ValidationError):
        WorkflowState(
            decision_request_id="not-a-uuid",
            workflow_execution_id=uuid4(),
        )


def test_safe_state_update_preserves_unrelated_fields() -> None:
    state = valid_state().update(
        context_ids=(uuid4(),),
        execution_metadata={"foundation": True},
    )
    updated = state.update(current_stage="deterministic_analysis")

    assert updated.context_ids == state.context_ids
    assert updated.execution_metadata == state.execution_metadata
    assert state.current_stage is None


def test_failed_status_requires_error() -> None:
    with pytest.raises(ValidationError):
        valid_state().update(status=WorkflowStatus.FAILED)


def test_valid_agent_contract_and_successful_execution() -> None:
    contract = AgentContract(
        agent_id="context-agent",
        role="EnterpriseContextInterpreter",
        responsibility="Interpret supplied context only",
        permitted_capabilities=("summarize_context",),
        permitted_tool_ids=("bounded-summary",),
    )
    agent = DeterministicAgent(contract)

    result = agent.execute(
        valid_context(),
        AgentInput(task="Perform bounded analysis", reference_ids=(uuid4(),)),
    )

    assert result.error_code is None, result.error
    assert result.status == ExecutionStatus.SUCCEEDED
    assert result.output is not None


def test_agent_execution_outside_task_scope_fails() -> None:
    contract = AgentContract(
        agent_id="context-agent",
        role="EnterpriseContextInterpreter",
        responsibility="Interpret supplied context only",
        permitted_capabilities=("summarize_context",),
    )
    agent = DeterministicAgent(contract)

    result = agent.execute(valid_context(), AgentInput(task="Unrelated task"))

    assert result.status == ExecutionStatus.FAILED
    assert result.error is not None


def test_tool_invocation_succeeds_with_permission() -> None:
    registry = ToolRegistry()
    tool = BoundedTool()
    registry.register(tool)

    output = registry.invoke(
        valid_context(),
        "bounded-summary",
        ToolInput(values={"text": "safe summary"}),
    )

    assert output.values == {"summary": "safe summary"}
    assert tool.calls == 1


def test_tool_invocation_rejected_without_permission() -> None:
    registry = ToolRegistry()
    registry.register(BoundedTool())
    context = valid_context().model_copy(update={"allowed_tool_ids": ()})

    with pytest.raises(MissingPermissionError):
        registry.invoke(context, "bounded-summary", ToolInput())


def test_tool_invocation_rejected_for_missing_context() -> None:
    registry = ToolRegistry()
    registry.register(BoundedTool())

    with pytest.raises(ValidationError):
        ExecutionContext(
            decision_request_id=uuid4(),
            workflow_execution_id=uuid4(),
            agent_execution_id=uuid4(),
            agent_id="",
            agent_role="",
            task_scope="",
        )


def test_tool_execution_failure_is_typed() -> None:
    registry = ToolRegistry()
    registry.register(FailingTool())
    context = valid_context().model_copy(update={
        "allowed_tool_ids": ("failing-tool",),
        "allowed_capabilities": ("test_failure",),
    })

    with pytest.raises(ToolExecutionError):
        registry.invoke(context, "failing-tool", ToolInput(values={"text": "test"}))


def test_invalid_tool_input_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ToolInput(values={"bad": object()})


def test_langgraph_graph_compiles_and_completes_deterministically() -> None:
    graph = build_orchestration_graph()

    first = execute_orchestration(graph, valid_state())
    second = execute_orchestration(graph, valid_state())

    assert first.status == WorkflowStatus.WAITING_APPROVAL
    assert first.current_stage == "human_checkpoint"
    assert first.pending_checkpoint is not None
    assert first.pending_checkpoint.status == HumanCheckpointStatus.PENDING
    assert second.pending_checkpoint is not None


def test_invalid_initial_state_is_reported() -> None:
    graph = build_orchestration_graph()

    with pytest.raises(InvalidWorkflowStateError):
        execute_orchestration(graph, {"decision_request_id": "invalid"})


def test_pending_checkpoint_does_not_auto_approve() -> None:
    graph = build_orchestration_graph()
    state = execute_orchestration(graph, valid_state())

    assert state.status == WorkflowStatus.WAITING_APPROVAL
    assert state.pending_checkpoint is not None
    assert state.pending_checkpoint.status == HumanCheckpointStatus.PENDING
    assert state.human_response is None


def test_pending_checkpoint_requires_matching_human_approval() -> None:
    graph = build_orchestration_graph()
    pending = execute_orchestration(graph, valid_state())
    checkpoint = pending.pending_checkpoint
    assert checkpoint is not None

    approved = HumanCheckpointResponse(
        checkpoint_id=checkpoint.checkpoint_id,
        status=HumanResponseStatus.APPROVE,
    )
    resumed = execute_orchestration(
        graph,
        pending.model_copy(update={"human_response": approved}),
    )

    assert resumed.status == WorkflowStatus.COMPLETED
    assert resumed.pending_checkpoint is not None
    assert resumed.pending_checkpoint.status == HumanCheckpointStatus.RESPONDED


def test_missing_or_invalid_human_response_does_not_approve() -> None:
    graph = build_orchestration_graph()
    pending = execute_orchestration(graph, valid_state())
    checkpoint = pending.pending_checkpoint
    assert checkpoint is not None

    rejected = pending.model_copy(update={
        "human_response": HumanCheckpointResponse(
            checkpoint_id=checkpoint.checkpoint_id,
            status=HumanResponseStatus.REJECT,
        )
    })
    stopped = execute_orchestration(graph, rejected)

    invalid = pending.model_copy(update={
        "human_response": HumanCheckpointResponse(
            checkpoint_id=uuid4(),
            status=HumanResponseStatus.APPROVE,
        )
    })

    assert stopped.status == WorkflowStatus.STOPPED
    with pytest.raises(InvalidWorkflowStateError):
        execute_orchestration(graph, invalid)


def test_orchestration_package_exports_foundation_symbols() -> None:
    from backend.orchestration import (
        AgentContract,
        ExecutionContext,
        ToolRegistry,
        WorkflowState,
        build_orchestration_graph,
    )

    assert AgentContract is not None
    assert ExecutionContext is not None
    assert ToolRegistry is not None
    assert WorkflowState is not None
    assert callable(build_orchestration_graph)


def test_invalid_constructed_workflow_state_is_rejected_at_execution() -> None:
    graph = build_orchestration_graph()
    invalid = WorkflowState.model_construct(
        decision_request_id=uuid4(),
        workflow_execution_id=uuid4(),
        status=WorkflowStatus.FAILED,
        error=None,
        execution_metadata={"mutable": True},
    )

    with pytest.raises(InvalidWorkflowStateError):
        execute_orchestration(graph, invalid)


def test_execution_metadata_is_read_only() -> None:
    state = valid_state().update(execution_metadata={"foundation": True})

    assert isinstance(state.execution_metadata, object)
    with pytest.raises(TypeError):
        state.execution_metadata["foundation"] = False


def test_pending_checkpoint_replay_does_not_reexecute_analysis() -> None:
    import backend.orchestration.graph as graph_module

    calls = {"analyse": 0}
    original_analyse = graph_module._analyse

    def counted_analyse(state: WorkflowState) -> WorkflowState:
        calls["analyse"] += 1
        return original_analyse(state)

    graph_module._analyse = counted_analyse
    try:
        graph = build_orchestration_graph()
        pending = execute_orchestration(graph, valid_state())
        replayed = execute_orchestration(graph, pending)
    finally:
        graph_module._analyse = original_analyse

    assert replayed.status == WorkflowStatus.WAITING_APPROVAL
    assert calls["analyse"] == 0


def test_rejection_is_terminal_when_graph_is_reinvoked() -> None:
    graph = build_orchestration_graph()
    pending = execute_orchestration(graph, valid_state())
    checkpoint = pending.pending_checkpoint
    assert checkpoint is not None

    rejected = pending.model_copy(update={
        "human_response": HumanCheckpointResponse(
            checkpoint_id=checkpoint.checkpoint_id,
            status=HumanResponseStatus.REJECT,
        )
    })
    stopped = execute_orchestration(graph, rejected)
    replayed = execute_orchestration(graph, stopped)

    assert stopped.status == WorkflowStatus.STOPPED
    assert replayed.status == WorkflowStatus.STOPPED


def test_resolved_approval_checkpoint_cannot_be_reused() -> None:
    graph = build_orchestration_graph()
    pending = execute_orchestration(graph, valid_state())
    checkpoint = pending.pending_checkpoint
    assert checkpoint is not None

    approved = pending.model_copy(update={
        "human_response": HumanCheckpointResponse(
            checkpoint_id=checkpoint.checkpoint_id,
            status=HumanResponseStatus.APPROVE,
        )
    })
    completed = execute_orchestration(graph, approved)

    reused = completed.model_copy(update={
        "human_response": HumanCheckpointResponse(
            checkpoint_id=checkpoint.checkpoint_id,
            status=HumanResponseStatus.APPROVE,
        )
    })
    replayed = execute_orchestration(graph, reused)

    assert completed.status == WorkflowStatus.COMPLETED
    assert replayed.status == WorkflowStatus.COMPLETED


def test_agent_identity_and_role_mismatches_are_rejected() -> None:
    contract = AgentContract(
        agent_id="context-agent",
        role="EnterpriseContextInterpreter",
        responsibility="Interpret supplied context only",
        permitted_capabilities=("summarize_context",),
    )
    agent = DeterministicAgent(contract)

    identity_result = agent.execute(
        valid_context().model_copy(update={"agent_id": "different-agent"}),
        AgentInput(task="Perform bounded analysis"),
    )
    role_result = agent.execute(
        valid_context().model_copy(update={"agent_role": "DifferentRole"}),
        AgentInput(task="Perform bounded analysis"),
    )

    assert identity_result.error_code == "AGENT_IDENTITY_MISMATCH"
    assert role_result.error_code == "AGENT_ROLE_MISMATCH"


def test_agent_requires_every_declared_capability_and_tool() -> None:
    contract = AgentContract(
        agent_id="context-agent",
        role="EnterpriseContextInterpreter",
        responsibility="Interpret supplied context only",
        permitted_capabilities=("summarize_context", "classify_context"),
        permitted_tool_ids=("bounded-summary", "second-tool"),
    )
    agent = DeterministicAgent(contract)

    capability_result = agent.execute(valid_context(), AgentInput(task="Perform bounded analysis"))
    tool_result = agent.execute(
        valid_context().model_copy(update={
            "allowed_capabilities": ("summarize_context", "classify_context"),
        }),
        AgentInput(task="Perform bounded analysis"),
    )

    assert capability_result.error_code == "MISSING_CAPABILITY"
    assert tool_result.error_code == "MISSING_TOOL_PERMISSION"


def test_tool_permission_is_checked_before_execution() -> None:
    registry = ToolRegistry()
    tool = BoundedTool()
    registry.register(tool)

    with pytest.raises(MissingPermissionError):
        registry.invoke(
            valid_context().model_copy(update={"allowed_capabilities": ()}),
            "bounded-summary",
            ToolInput(values={"text": "blocked"}),
        )

    assert tool.calls == 0


def test_duplicate_tool_registration_and_invalid_contract_are_rejected() -> None:
    registry = ToolRegistry()
    tool = BoundedTool()
    registry.register(tool)

    with pytest.raises(DuplicateToolRegistrationError):
        registry.register(BoundedTool())

    class InvalidContractTool:
        contract = object()

    with pytest.raises(InvalidToolContractError):
        registry.register(InvalidContractTool())


def test_invalid_tool_input_output_and_context_are_rejected() -> None:
    registry = ToolRegistry()
    registry.register(BoundedTool())

    with pytest.raises(InvalidToolInputError):
        registry.invoke(
            valid_context(),
            "bounded-summary",
            ToolInput(values={"unexpected": True}),
        )

    class MissingOutputTool:
        contract = ToolContract(
            tool_id="missing-output",
            description="Invalid output test",
            required_capability="summarize_context",
            input_keys=("text",),
            output_keys=("summary",),
        )

        def execute(self, context: ExecutionContext, input: ToolInput) -> ToolOutput:
            return ToolOutput(values={})

    registry.register(MissingOutputTool())
    missing_context = valid_context().model_copy(update={
        "allowed_tool_ids": ("missing-output",),
    })

    with pytest.raises(InvalidToolOutputError):
        registry.invoke(missing_context, "missing-output", ToolInput(values={"text": "test"}))

    with pytest.raises(InvalidExecutionContextError):
        registry.invoke(
            object(),
            "bounded-summary",
            ToolInput(values={"text": "test"}),
        )


def test_empty_input_declaration_permits_no_fields_and_rejects_before_execution() -> None:
    class EmptyInputTool:
        def __init__(self) -> None:
            self.calls = 0
            self.contract = ToolContract(
                tool_id="empty-input",
                description="A tool accepting no input fields",
                required_capability="summarize_context",
                input_keys=(),
                output_keys=("summary",),
            )

        def execute(self, context: ExecutionContext, input: ToolInput) -> ToolOutput:
            self.calls += 1
            return ToolOutput(values={"summary": "ok"})

    registry = ToolRegistry()
    tool = EmptyInputTool()
    registry.register(tool)
    context = valid_context().model_copy(update={
        "allowed_tool_ids": ("empty-input",),
        "allowed_capabilities": ("summarize_context",),
    })

    assert registry.invoke(context, "empty-input", ToolInput()).values == {"summary": "ok"}
    assert tool.calls == 1

    with pytest.raises(InvalidToolInputError):
        registry.invoke(context, "empty-input", ToolInput(values={"unexpected": True}))

    assert tool.calls == 1


def test_empty_output_declaration_permits_no_fields() -> None:
    class EmptyOutputTool:
        contract = ToolContract(
            tool_id="empty-output",
            description="A tool returning no output fields",
            required_capability="summarize_context",
            input_keys=("text",),
            output_keys=(),
        )

        def execute(self, context: ExecutionContext, input: ToolInput) -> ToolOutput:
            return ToolOutput(values={})

    registry = ToolRegistry()
    tool = EmptyOutputTool()
    registry.register(tool)
    context = valid_context().model_copy(update={
        "allowed_tool_ids": ("empty-output",),
        "allowed_capabilities": ("summarize_context",),
    })

    assert registry.invoke(context, "empty-output", ToolInput(values={"text": "test"})) == ToolOutput()


def test_empty_output_declaration_rejects_returned_fields() -> None:
    class ExtraOutputTool:
        def __init__(self) -> None:
            self.calls = 0
            self.contract = ToolContract(
                tool_id="extra-output",
                description="A tool returning unexpected fields",
                required_capability="summarize_context",
                input_keys=("text",),
                output_keys=(),
            )

        def execute(self, context: ExecutionContext, input: ToolInput) -> ToolOutput:
            self.calls += 1
            return ToolOutput(values={"unexpected": True})

    registry = ToolRegistry()
    tool = ExtraOutputTool()
    registry.register(tool)
    context = valid_context().model_copy(update={
        "allowed_tool_ids": ("extra-output",),
        "allowed_capabilities": ("summarize_context",),
    })

    with pytest.raises(InvalidToolOutputError):
        registry.invoke(context, "extra-output", ToolInput(values={"text": "test"}))

    assert tool.calls == 1
