from __future__ import annotations

from backend.domain.common import StrategicAlternativeSourceType
from backend.domain.decision import DecisionRequest, StrategicAlternative
from backend.domain.workflow import AgentExecution, WorkflowExecution
from backend.integration.validation import (
    IntegrationValidationIssue,
    IntegrationValidationReport,
)


ALTERNATIVE_AGENT = "StrategicAlternative-to-AgentExecution"
AGENT_WORKFLOW = "AgentExecution-to-WorkflowExecution"


def validate_alternative_source_executions(
    request: DecisionRequest,
    alternatives: tuple[StrategicAlternative, ...],
    workflows: tuple[WorkflowExecution, ...],
    agents: tuple[AgentExecution, ...],
) -> IntegrationValidationReport:
    issues: list[IntegrationValidationIssue] = []

    agent_by_id: dict[object, AgentExecution] = {}
    for agent in agents:
        agent_by_id.setdefault(agent.id, agent)

    workflow_by_id: dict[object, WorkflowExecution] = {}
    for workflow in workflows:
        workflow_by_id.setdefault(workflow.id, workflow)

    for alternative in alternatives:
        if alternative.source_type != StrategicAlternativeSourceType.AGENT_GENERATED:
            continue

        source_execution_id = alternative.source_execution_id
        if source_execution_id is None:
            continue

        source_agent = agent_by_id.get(source_execution_id)
        if source_agent is None:
            issues.append(IntegrationValidationIssue(
                relationship=ALTERNATIVE_AGENT,
                source_entity_type="StrategicAlternative",
                source_entity_id=alternative.id,
                target_entity_type="AgentExecution",
                target_entity_id=source_execution_id,
                explanation="The agent-generated alternative references an agent execution absent from the supplied agent collection.",
            ))
            continue

        source_workflow = workflow_by_id.get(source_agent.workflow_execution_id)
        if source_workflow is None:
            issues.append(IntegrationValidationIssue(
                relationship=AGENT_WORKFLOW,
                source_entity_type="AgentExecution",
                source_entity_id=source_agent.id,
                target_entity_type="WorkflowExecution",
                target_entity_id=source_agent.workflow_execution_id,
                explanation="The agent execution references a workflow execution absent from the supplied workflow collection.",
            ))
        elif source_workflow.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=AGENT_WORKFLOW,
                source_entity_type="AgentExecution",
                source_entity_id=source_agent.id,
                target_entity_type="WorkflowExecution",
                target_entity_id=source_agent.workflow_execution_id,
                explanation="The agent execution's workflow belongs outside the supplied request's workflow scope.",
            ))

    return IntegrationValidationReport(issues=tuple(issues))
