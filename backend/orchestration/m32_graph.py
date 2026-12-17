from __future__ import annotations

from uuid import NAMESPACE_URL, uuid5

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import ValidationError

from backend.domain.workflow import WorkflowStatus
from backend.orchestration.agents import (
    ContextInterpretationAgent,
    EvidenceProcessingAgent,
    RiskAnalysisAgent,
)
from backend.orchestration.analysis import (
    ContextInterpretationInput,
    EvidenceProcessingInput,
    M32AnalysisInput,
    RiskAnalysisInput,
)
from backend.orchestration.contracts import ExecutionContext
from backend.orchestration.errors import InvalidWorkflowStateError
from backend.orchestration.state import (
    HumanCheckpointStatus,
    HumanResponseStatus,
    OrchestrationError,
    PendingHumanCheckpoint,
    WorkflowState,
)


def _agent_execution_id(input: M32AnalysisInput, agent_id: str):
    if input.agent_execution_ids:
        role_index = {
            "enterprise-context-interpreter": 0,
            "enterprise-evidence-processor": 1,
            "enterprise-risk-analyzer": 2,
        }.get(agent_id, 0)
        if role_index < len(input.agent_execution_ids):
            return input.agent_execution_ids[role_index]
    return uuid5(NAMESPACE_URL, f"m3.2:{input.request.id}:{input.workflow_execution_id}:{agent_id}")


def build_m32_analysis_graph(analysis_input: M32AnalysisInput) -> CompiledStateGraph:
    analysis_input = M32AnalysisInput.model_validate(analysis_input.model_dump())

    context_agent = ContextInterpretationAgent()
    evidence_agent = EvidenceProcessingAgent()
    risk_agent = RiskAnalysisAgent()

    def validate_node(state: WorkflowState) -> WorkflowState:
        try:
            validated = WorkflowState.model_validate(state.model_dump())
            if validated.decision_request_id != analysis_input.request.id:
                raise ValueError("State decision request does not match the analysis input")
            if validated.workflow_execution_id != analysis_input.workflow_execution_id:
                raise ValueError("State workflow execution does not match the analysis input")
        except (ValidationError, ValueError) as exc:
            raise InvalidWorkflowStateError("Invalid M3.2 workflow state", exc) from exc

        if validated.status in {WorkflowStatus.FAILED, WorkflowStatus.STOPPED, WorkflowStatus.COMPLETED}:
            return validated
        if validated.pending_checkpoint is not None:
            return validated
        return validated.update(current_stage="m3.2_validate", status=WorkflowStatus.RUNNING)

    def context_node(state: WorkflowState) -> WorkflowState:
        if state.pending_checkpoint is not None or state.status in {WorkflowStatus.STOPPED, WorkflowStatus.FAILED}:
            return state
        agent_id = context_agent.contract.agent_id
        agent_execution_id = _agent_execution_id(analysis_input, agent_id)
        execution_context = ExecutionContext(
            decision_request_id=analysis_input.request.id,
            workflow_execution_id=analysis_input.workflow_execution_id,
            agent_execution_id=agent_execution_id,
            agent_id=agent_id,
            agent_role=context_agent.contract.role,
            allowed_tool_ids=(),
            allowed_capabilities=context_agent.contract.permitted_capabilities,
            task_scope="Interpret the supplied enterprise decision context",
            context_ids=tuple(item.id for item in analysis_input.contexts),
            evidence_ids=tuple(item.id for item in analysis_input.evidence_records),
        )
        result = context_agent.interpret(
            execution_context,
            ContextInterpretationInput(
                request=analysis_input.request,
                contexts=analysis_input.contexts,
            ),
        )
        return state.update(
            current_stage="context_interpretation",
            context_interpretation=result,
            context_ids=result.context_reference_ids,
            evidence_ids=tuple(item.id for item in analysis_input.evidence_records),
            agent_execution_ids=tuple(dict.fromkeys((*state.agent_execution_ids, agent_execution_id))),
        )

    def evidence_node(state: WorkflowState) -> WorkflowState:
        if state.pending_checkpoint is not None or state.status in {WorkflowStatus.STOPPED, WorkflowStatus.FAILED}:
            return state
        if state.context_interpretation is None:
            return state.update(status=WorkflowStatus.FAILED, error=OrchestrationError(code="MISSING_CONTEXT_INTERPRETATION", message="Evidence processing requires context interpretation"))
        agent_id = evidence_agent.contract.agent_id
        agent_execution_id = _agent_execution_id(analysis_input, agent_id)
        execution_context = ExecutionContext(
            decision_request_id=analysis_input.request.id,
            workflow_execution_id=analysis_input.workflow_execution_id,
            agent_execution_id=agent_execution_id,
            agent_id=agent_id,
            agent_role=evidence_agent.contract.role,
            allowed_tool_ids=(),
            allowed_capabilities=evidence_agent.contract.permitted_capabilities,
            task_scope="Assess supplied evidence provenance and relevance",
            context_ids=tuple(item.id for item in analysis_input.contexts),
            evidence_ids=tuple(item.id for item in analysis_input.evidence_records),
        )
        result = evidence_agent.assess(
            execution_context,
            EvidenceProcessingInput(
                request=analysis_input.request,
                evidence_records=analysis_input.evidence_records,
                context_interpretation=state.context_interpretation,
            ),
        )
        return state.update(
            current_stage="evidence_processing",
            evidence_assessment=result,
            agent_execution_ids=tuple(dict.fromkeys((*state.agent_execution_ids, agent_execution_id))),
        )

    def risk_node(state: WorkflowState) -> WorkflowState:
        if state.pending_checkpoint is not None or state.status in {WorkflowStatus.STOPPED, WorkflowStatus.FAILED}:
            return state
        if state.context_interpretation is None or state.evidence_assessment is None:
            return state.update(status=WorkflowStatus.FAILED, error=OrchestrationError(code="MISSING_ANALYSIS_INPUT", message="Risk analysis requires context and evidence results"))
        agent_id = risk_agent.contract.agent_id
        agent_execution_id = _agent_execution_id(analysis_input, agent_id)
        execution_context = ExecutionContext(
            decision_request_id=analysis_input.request.id,
            workflow_execution_id=analysis_input.workflow_execution_id,
            agent_execution_id=agent_execution_id,
            agent_id=agent_id,
            agent_role=risk_agent.contract.role,
            allowed_tool_ids=(),
            allowed_capabilities=risk_agent.contract.permitted_capabilities,
            task_scope="Identify and assess risks without MCDA conversion",
            context_ids=tuple(item.id for item in analysis_input.contexts),
            evidence_ids=tuple(item.id for item in analysis_input.evidence_records),
        )
        result = risk_agent.assess(
            execution_context,
            RiskAnalysisInput(
                request=analysis_input.request,
                context_interpretation=state.context_interpretation,
                evidence_assessment=state.evidence_assessment,
                assessment_timestamp_utc=analysis_input.assessment_timestamp_utc,
            ),
        )
        risk_ids = tuple(item.id for item in result.risk_records)
        return state.update(
            current_stage="risk_analysis",
            risk_analysis=result,
            risk_ids=risk_ids,
            agent_execution_ids=tuple(dict.fromkeys((*state.agent_execution_ids, agent_execution_id))),
        )

    def human_checkpoint_node(state: WorkflowState) -> WorkflowState:
        if state.status in {WorkflowStatus.STOPPED, WorkflowStatus.FAILED, WorkflowStatus.COMPLETED}:
            return state
        if state.pending_checkpoint is not None:
            pending = state.pending_checkpoint
            if pending.status in {HumanCheckpointStatus.RESPONDED, HumanCheckpointStatus.DECLINED}:
                return state
            response = state.human_response
            if response is None:
                return state.update(status=WorkflowStatus.WAITING_APPROVAL)
            if response.checkpoint_id != pending.checkpoint_id:
                return state.update(
                    status=WorkflowStatus.STOPPED,
                    pending_checkpoint=PendingHumanCheckpoint.model_validate({**pending.model_dump(), "status": HumanCheckpointStatus.DECLINED}),
                    error=OrchestrationError(code="INVALID_CHECKPOINT_RESPONSE", message="Human response must reference the pending checkpoint"),
                )
            if response.status == HumanResponseStatus.APPROVE:
                return state.update(
                    status=WorkflowStatus.RUNNING,
                    pending_checkpoint=PendingHumanCheckpoint.model_validate({**pending.model_dump(), "status": HumanCheckpointStatus.RESPONDED}),
                    current_stage="m3.2_human_response_approved",
                )
            if response.status == HumanResponseStatus.REJECT:
                return state.update(
                    status=WorkflowStatus.STOPPED,
                    pending_checkpoint=PendingHumanCheckpoint.model_validate({**pending.model_dump(), "status": HumanCheckpointStatus.DECLINED}),
                    current_stage="m3.2_human_response_rejected",
                )
            return state.update(status=WorkflowStatus.STOPPED, pending_checkpoint=PendingHumanCheckpoint.model_validate({**pending.model_dump(), "status": HumanCheckpointStatus.DECLINED}), error=OrchestrationError(code="INVALID_HUMAN_RESPONSE", message="Invalid human response"))

        requires_review = (
            state.risk_analysis is not None
            and state.risk_analysis.requires_human_review
        )
        if not requires_review:
            return state.update(status=WorkflowStatus.COMPLETED, current_stage="m3.2_completed")

        checkpoint = PendingHumanCheckpoint(
            checkpoint_id=uuid5(NAMESPACE_URL, f"m3.2-checkpoint:{state.decision_request_id}:{state.workflow_execution_id}"),
            description="Human review is required for context, evidence or risk uncertainties",
            status=HumanCheckpointStatus.PENDING,
        )
        return state.update(status=WorkflowStatus.WAITING_APPROVAL, current_stage="m3.2_human_checkpoint", pending_checkpoint=checkpoint)

    def complete_node(state: WorkflowState) -> WorkflowState:
        if state.status == WorkflowStatus.STOPPED:
            return state
        if state.status == WorkflowStatus.WAITING_APPROVAL:
            return state
        return state.update(status=WorkflowStatus.COMPLETED, current_stage="m3.2_completed")

    def initial_route(state: WorkflowState) -> str:
        if state.status in {WorkflowStatus.STOPPED, WorkflowStatus.FAILED, WorkflowStatus.COMPLETED}:
            return "stop"
        if state.pending_checkpoint is not None:
            return "checkpoint"
        return "context"

    def checkpoint_route(state: WorkflowState) -> str:
        if state.status == WorkflowStatus.WAITING_APPROVAL:
            return "wait"
        if state.status in {WorkflowStatus.STOPPED, WorkflowStatus.FAILED}:
            return "stop"
        if state.pending_checkpoint is not None:
            if state.pending_checkpoint.status == HumanCheckpointStatus.DECLINED:
                return "stop"
            if state.pending_checkpoint.status == HumanCheckpointStatus.RESPONDED:
                return "complete"
        return "complete"

    graph = StateGraph(WorkflowState)
    graph.add_node("validate", validate_node)
    graph.add_node("context", context_node)
    graph.add_node("evidence", evidence_node)
    graph.add_node("risk", risk_node)
    graph.add_node("human_checkpoint", human_checkpoint_node)
    graph.add_node("complete", complete_node)

    graph.add_edge(START, "validate")
    graph.add_conditional_edges("validate", initial_route, {"context": "context", "checkpoint": "human_checkpoint", "stop": END})
    graph.add_edge("context", "evidence")
    graph.add_edge("evidence", "risk")
    graph.add_edge("risk", "human_checkpoint")
    graph.add_conditional_edges("human_checkpoint", checkpoint_route, {"wait": END, "stop": END, "complete": "complete"})
    graph.add_edge("complete", END)
    return graph.compile()


def execute_m32_analysis(compiled_graph: CompiledStateGraph, initial_state: WorkflowState) -> WorkflowState:
    try:
        state = WorkflowState.model_validate(initial_state.model_dump())
    except ValidationError as exc:
        raise InvalidWorkflowStateError("Invalid M3.2 workflow state", exc) from exc

    try:
        result = compiled_graph.invoke(state.model_dump())
        return WorkflowState.model_validate(result)
    except ValidationError as exc:
        raise InvalidWorkflowStateError("Invalid M3.2 workflow state during graph execution", exc) from exc
