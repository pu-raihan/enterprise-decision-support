from uuid import uuid4

import pytest

from backend.domain.decision import (
    DecisionRequest,
    StrategicAlternative,
)
from backend.domain.workflow import (
    AgentExecution,
    ToolPermissionSnapshot,
    WorkflowExecution,
)
from backend.integration.alternative_provenance import (
    AGENT_WORKFLOW,
    ALTERNATIVE_AGENT,
    validate_alternative_source_executions,
)


def decision_request() -> DecisionRequest:
    return DecisionRequest.model_validate({
        "id": uuid4(),
        "title": "Expand into a target market",
        "category_id": "market_expansion",
        "status": "Draft",
        "created_by": "reviewer-001",
        "created_at_utc": "2026-12-08T12:00:00Z",
        "updated_at_utc": "2026-12-08T12:30:00Z",
        "requested_decision_type": "Market expansion recommendation",
    })


def workflow(request_id, *, workflow_id=None) -> WorkflowExecution:
    return WorkflowExecution.model_validate({
        "id": workflow_id or uuid4(),
        "decision_request_id": request_id,
        "workflow_version": "1.0.0",
        "status": "Running",
        "started_at_utc": "2026-12-08T12:00:00Z",
        "completed_at_utc": None,
        "current_stage": "EvidenceAnalysis",
        "stopping_reason": None,
        "error_summary": None,
        "created_at_utc": "2026-12-08T11:59:00Z",
    })


def agent(workflow_id, *, agent_id=None) -> AgentExecution:
    return AgentExecution.model_validate({
        "id": agent_id or uuid4(),
        "workflow_execution_id": workflow_id,
        "agent_role": "market-research-agent",
        "task_scope": "Generate strategic alternatives",
        "status": "Running",
        "tool_permissions": ToolPermissionSnapshot(allowed_tools=("erp_read",)),
        "input_reference_ids": (uuid4(),),
        "output_summary": None,
        "error_record": None,
        "started_at_utc": "2026-12-08T12:00:00Z",
        "completed_at_utc": None,
        "stopping_reason": None,
    })


def alternative(
    request_id,
    *,
    source_type: str,
    source_execution_id=None,
    alternative_id=None,
) -> StrategicAlternative:
    data = {
        "id": alternative_id or uuid4(),
        "decision_request_id": request_id,
        "name": "Agent proposed entry",
        "description": "Enter through an authorised local partner.",
        "status": "Proposed",
        "source_type": source_type,
        "source_execution_id": source_execution_id,
        "created_at_utc": "2026-12-08T12:10:00Z",
    }
    return StrategicAlternative.model_validate(data)


def test_empty_alternatives_tuple_is_valid() -> None:
    report = validate_alternative_source_executions(decision_request(), (), (), ())
    assert report.is_valid is True


def test_human_proposed_without_source_execution_is_valid() -> None:
    request = decision_request()
    record = alternative(request.id, source_type="HumanProposed", source_execution_id=None)
    report = validate_alternative_source_executions(request, (record,), (), ())
    assert report.is_valid is True


def test_system_imported_without_source_execution_is_valid() -> None:
    request = decision_request()
    record = alternative(request.id, source_type="SystemImported", source_execution_id=None)
    report = validate_alternative_source_executions(request, (record,), (), ())
    assert report.is_valid is True


def test_human_proposed_with_unresolved_source_execution_is_ignored() -> None:
    request = decision_request()
    record = alternative(request.id, source_type="HumanProposed", source_execution_id=uuid4())
    report = validate_alternative_source_executions(request, (record,), (), ())
    assert report.is_valid is True


def test_system_imported_with_unresolved_source_execution_is_ignored() -> None:
    request = decision_request()
    record = alternative(request.id, source_type="SystemImported", source_execution_id=uuid4())
    report = validate_alternative_source_executions(request, (record,), (), ())
    assert report.is_valid is True


def test_agent_generated_alternative_resolves_valid_agent_and_workflow() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    agent_record = agent(workflow_record.id)
    record = alternative(request.id, source_type="AgentGenerated", source_execution_id=agent_record.id)
    report = validate_alternative_source_executions(
        request,
        (record,),
        (workflow_record,),
        (agent_record,),
    )
    assert report.is_valid is True


def test_multiple_agent_generated_alternatives_resolve_same_agent_and_workflow() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    agent_record = agent(workflow_record.id)
    alternatives = (
        alternative(request.id, source_type="AgentGenerated", source_execution_id=agent_record.id),
        alternative(request.id, source_type="AgentGenerated", source_execution_id=agent_record.id),
    )
    report = validate_alternative_source_executions(
        request,
        alternatives,
        (workflow_record,),
        (agent_record,),
    )
    assert report.is_valid is True


def test_empty_agents_and_workflows_with_no_agent_generated_alternative_is_valid() -> None:
    request = decision_request()
    human = alternative(request.id, source_type="HumanProposed")
    imported = alternative(request.id, source_type="SystemImported")
    report = validate_alternative_source_executions(request, (human, imported), (), ())
    assert report.is_valid is True


def test_agent_generated_alternative_references_missing_agent() -> None:
    request = decision_request()
    missing_agent_id = uuid4()
    record = alternative(request.id, source_type="AgentGenerated", source_execution_id=missing_agent_id)
    report = validate_alternative_source_executions(request, (record,), (), ())

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == ALTERNATIVE_AGENT
    assert issue.source_entity_type == "StrategicAlternative"
    assert issue.source_entity_id == record.id
    assert issue.target_entity_type == "AgentExecution"
    assert issue.target_entity_id == missing_agent_id
    assert issue.explanation == "The agent-generated alternative references an agent execution absent from the supplied agent collection."


def test_multiple_alternatives_reference_missing_agents() -> None:
    request = decision_request()
    missing_one = uuid4()
    missing_two = uuid4()
    alternatives = (
        alternative(request.id, source_type="AgentGenerated", source_execution_id=missing_one),
        alternative(request.id, source_type="AgentGenerated", source_execution_id=missing_two),
    )
    report = validate_alternative_source_executions(request, alternatives, (), ())

    assert len(report.issues) == 2
    assert [issue.target_entity_id for issue in report.issues] == [missing_one, missing_two]


def test_resolved_agent_references_missing_workflow() -> None:
    request = decision_request()
    agent_record = agent(uuid4())
    record = alternative(request.id, source_type="AgentGenerated", source_execution_id=agent_record.id)
    report = validate_alternative_source_executions(request, (record,), (), (agent_record,))

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == AGENT_WORKFLOW
    assert issue.source_entity_type == "AgentExecution"
    assert issue.source_entity_id == agent_record.id
    assert issue.target_entity_type == "WorkflowExecution"
    assert issue.target_entity_id == agent_record.workflow_execution_id
    assert issue.explanation == "The agent execution references a workflow execution absent from the supplied workflow collection."


def test_resolved_agent_references_out_of_scope_workflow() -> None:
    request = decision_request()
    workflow_record = workflow(uuid4())
    agent_record = agent(workflow_record.id)
    record = alternative(request.id, source_type="AgentGenerated", source_execution_id=agent_record.id)
    report = validate_alternative_source_executions(
        request,
        (record,),
        (workflow_record,),
        (agent_record,),
    )

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == AGENT_WORKFLOW
    assert issue.source_entity_type == "AgentExecution"
    assert issue.source_entity_id == agent_record.id
    assert issue.target_entity_type == "WorkflowExecution"
    assert issue.target_entity_id == workflow_record.id
    assert issue.explanation == "The agent execution's workflow belongs outside the supplied request's workflow scope."


def test_multiple_alternatives_resolve_to_agents_with_different_workflow_problems() -> None:
    request = decision_request()
    missing_workflow_id = uuid4()
    agent_missing_workflow = agent(missing_workflow_id)
    outside_workflow = workflow(uuid4())
    agent_outside = agent(outside_workflow.id)
    alternatives = (
        alternative(request.id, source_type="AgentGenerated", source_execution_id=agent_missing_workflow.id),
        alternative(request.id, source_type="AgentGenerated", source_execution_id=agent_outside.id),
    )
    report = validate_alternative_source_executions(
        request,
        alternatives,
        (outside_workflow,),
        (agent_missing_workflow, agent_outside),
    )

    assert len(report.issues) == 2
    assert report.issues[0].target_entity_id == missing_workflow_id
    assert report.issues[1].target_entity_id == outside_workflow.id


def test_missing_agent_and_out_of_scope_workflow_in_one_invocation() -> None:
    request = decision_request()
    missing_agent_id = uuid4()
    outside_workflow = workflow(uuid4())
    agent_record = agent(outside_workflow.id)
    alternatives = (
        alternative(request.id, source_type="AgentGenerated", source_execution_id=missing_agent_id),
        alternative(request.id, source_type="AgentGenerated", source_execution_id=agent_record.id),
    )
    report = validate_alternative_source_executions(
        request,
        alternatives,
        (outside_workflow,),
        (agent_record,),
    )

    assert len(report.issues) == 2
    assert report.issues[0].relationship == ALTERNATIVE_AGENT
    assert report.issues[1].relationship == AGENT_WORKFLOW


def test_duplicate_agent_ids_use_first_agent_without_duplicate_issue() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    duplicated_agent_id = uuid4()
    first_agent = agent(workflow_record.id, agent_id=duplicated_agent_id)
    second_agent = agent(uuid4(), agent_id=duplicated_agent_id)
    record = alternative(request.id, source_type="AgentGenerated", source_execution_id=duplicated_agent_id)
    report = validate_alternative_source_executions(
        request,
        (record,),
        (workflow_record,),
        (first_agent, second_agent),
    )

    assert report.is_valid is True


def test_duplicate_workflow_ids_use_first_workflow_without_duplicate_issue() -> None:
    request = decision_request()
    duplicated_workflow_id = uuid4()
    first_workflow = workflow(request.id, workflow_id=duplicated_workflow_id)
    second_workflow = workflow(uuid4(), workflow_id=duplicated_workflow_id)
    agent_record = agent(duplicated_workflow_id)
    record = alternative(request.id, source_type="AgentGenerated", source_execution_id=agent_record.id)
    report = validate_alternative_source_executions(
        request,
        (record,),
        (first_workflow, second_workflow),
        (agent_record,),
    )

    assert report.is_valid is True


def test_human_and_system_alternatives_do_not_validate_source_references() -> None:
    request = decision_request()
    alternatives = (
        alternative(request.id, source_type="HumanProposed", source_execution_id=uuid4()),
        alternative(request.id, source_type="SystemImported", source_execution_id=uuid4()),
    )
    report = validate_alternative_source_executions(request, alternatives, (), ())
    assert report.is_valid is True


def test_supplied_tuples_and_entities_are_not_mutated() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    agent_record = agent(workflow_record.id)
    record = alternative(request.id, source_type="AgentGenerated", source_execution_id=agent_record.id)
    alternatives = (record,)
    workflows = (workflow_record,)
    agents = (agent_record,)

    validate_alternative_source_executions(request, alternatives, workflows, agents)

    assert alternatives[0] is record
    assert workflows[0] is workflow_record
    assert agents[0] is agent_record


def test_repeated_calls_produce_equal_deterministic_reports() -> None:
    request = decision_request()
    missing_agent_id = uuid4()
    record = alternative(request.id, source_type="AgentGenerated", source_execution_id=missing_agent_id)

    first = validate_alternative_source_executions(request, (record,), (), ())
    second = validate_alternative_source_executions(request, (record,), (), ())

    assert first == second
