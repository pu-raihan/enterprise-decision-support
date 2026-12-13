from __future__ import annotations

from collections import Counter

from backend.domain.decision import DecisionRequest
from backend.domain.workflow import (
    AgentExecution,
    ToolCallEvent,
    WorkflowExecution,
)
from backend.integration.validation import (
    IntegrationValidationIssue,
    IntegrationValidationReport,
    
)


REQUEST_WORKFLOW = "DecisionRequest-to-WorkflowExecution"
WORKFLOW_AGENT = "WorkflowExecution-to-AgentExecution"
AGENT_TOOL_CALL = "AgentExecution-to-ToolCallEvent"
WORKFLOW_TOOL_CALL = "WorkflowExecution-to-ToolCallEvent"


def validate_workflow_graph(
    request: DecisionRequest,
    workflows: tuple[WorkflowExecution, ...],
    agents: tuple[AgentExecution, ...],
    tool_calls: tuple[ToolCallEvent, ...],
) -> IntegrationValidationReport:
    issues: list[IntegrationValidationIssue] = []

    workflow_by_id: dict[object, WorkflowExecution] = {}
    for workflow in workflows:
        workflow_by_id.setdefault(workflow.id, workflow)

    # 1. Request-to-workflow ownership mismatches.
    for workflow in workflows:
        if workflow.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=REQUEST_WORKFLOW,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="WorkflowExecution",
                target_entity_id=workflow.id,
                explanation="The workflow execution references a different decision request.",
            ))

    # 2. Duplicate workflow IDs.
    workflow_id_counts = Counter(workflow.id for workflow in workflows)
    reported_workflow_ids: set[object] = set()
    for workflow in workflows:
        duplicated_id = workflow.id
        if (
            workflow_id_counts[duplicated_id] > 1
            and duplicated_id not in reported_workflow_ids
        ):
            reported_workflow_ids.add(duplicated_id)
            issues.append(IntegrationValidationIssue(
                relationship=REQUEST_WORKFLOW,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="WorkflowExecution",
                target_entity_id=duplicated_id,
                explanation="Multiple supplied workflow executions use the same workflow ID.",
            ))

    agent_by_id: dict[object, AgentExecution] = {}
    for agent in agents:
        agent_by_id.setdefault(agent.id, agent)

    # 3. Agent workflow references.
    for agent in agents:
        referenced_workflow = workflow_by_id.get(agent.workflow_execution_id)
        if referenced_workflow is None:
            issues.append(IntegrationValidationIssue(
                relationship=WORKFLOW_AGENT,
                source_entity_type="AgentExecution",
                source_entity_id=agent.id,
                target_entity_type="WorkflowExecution",
                target_entity_id=agent.workflow_execution_id,
                explanation="The agent references a workflow execution absent from the supplied workflow collection.",
            ))
        elif referenced_workflow.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=WORKFLOW_AGENT,
                source_entity_type="AgentExecution",
                source_entity_id=agent.id,
                target_entity_type="WorkflowExecution",
                target_entity_id=agent.workflow_execution_id,
                explanation="The agent's workflow execution belongs outside the supplied request's workflow scope.",
            ))

    # 4. Duplicate agent IDs.
    agent_id_counts = Counter(agent.id for agent in agents)
    reported_agent_ids: set[object] = set()
    for agent in agents:
        duplicated_id = agent.id
        if (
            agent_id_counts[duplicated_id] > 1
            and duplicated_id not in reported_agent_ids
        ):
            reported_agent_ids.add(duplicated_id)
            issues.append(IntegrationValidationIssue(
                relationship=WORKFLOW_AGENT,
                source_entity_type="WorkflowExecution",
                source_entity_id=agent.workflow_execution_id,
                target_entity_type="AgentExecution",
                target_entity_id=duplicated_id,
                explanation="Multiple supplied agent executions use the same agent ID.",
            ))

    # 5. Tool-call agent references.
    for tool_call in tool_calls:
        if tool_call.agent_execution_id not in agent_by_id:
            issues.append(IntegrationValidationIssue(
                relationship=AGENT_TOOL_CALL,
                source_entity_type="ToolCallEvent",
                source_entity_id=tool_call.id,
                target_entity_type="AgentExecution",
                target_entity_id=tool_call.agent_execution_id,
                explanation="The tool call references an agent execution absent from the supplied agent collection.",
            ))

    # 6. Tool-call workflow references.
    for tool_call in tool_calls:
        if tool_call.workflow_execution_id not in workflow_by_id:
            issues.append(IntegrationValidationIssue(
                relationship=WORKFLOW_TOOL_CALL,
                source_entity_type="ToolCallEvent",
                source_entity_id=tool_call.id,
                target_entity_type="WorkflowExecution",
                target_entity_id=tool_call.workflow_execution_id,
                explanation="The tool call references a workflow execution absent from the supplied workflow collection.",
            ))

    # 7. Agent/workflow consistency when both references resolve.
    reported_consistency_ids: set[object] = set()
    for tool_call in tool_calls:
        agent = agent_by_id.get(tool_call.agent_execution_id)
        workflow = workflow_by_id.get(tool_call.workflow_execution_id)
        if agent is not None and workflow is not None:
            if (
                agent.workflow_execution_id != tool_call.workflow_execution_id
                and tool_call.id not in reported_consistency_ids
            ):
                reported_consistency_ids.add(tool_call.id)
                issues.append(IntegrationValidationIssue(
                    relationship=AGENT_TOOL_CALL,
                    source_entity_type="AgentExecution",
                    source_entity_id=agent.id,
                    target_entity_type="ToolCallEvent",
                    target_entity_id=tool_call.id,
                    explanation="The tool call workflow is different from the workflow of the referenced agent execution.",
                ))

    # 8. Duplicate tool-call IDs.
    tool_call_id_counts = Counter(tool_call.id for tool_call in tool_calls)
    reported_tool_call_ids: set[object] = set()
    for tool_call in tool_calls:
        duplicated_id = tool_call.id
        if (
            tool_call_id_counts[duplicated_id] > 1
            and duplicated_id not in reported_tool_call_ids
        ):
            reported_tool_call_ids.add(duplicated_id)
            issues.append(IntegrationValidationIssue(
                relationship=AGENT_TOOL_CALL,
                source_entity_type="AgentExecution",
                source_entity_id=tool_call.agent_execution_id,
                target_entity_type="ToolCallEvent",
                target_entity_id=duplicated_id,
                explanation="Multiple supplied tool-call events use the same tool-call ID.",
            ))

    return IntegrationValidationReport(issues=tuple(issues))
