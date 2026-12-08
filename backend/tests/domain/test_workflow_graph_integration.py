from datetime import datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.domain.decision import DecisionRequest
from backend.domain.workflow import (
    AgentExecution,
    ToolCallEvent,
    ToolPermissionSnapshot,
    WorkflowExecution,
)
from backend.integration.workflow_graph import (
    AGENT_TOOL_CALL,
    REQUEST_WORKFLOW,
    WORKFLOW_AGENT,
    WORKFLOW_TOOL_CALL,
    validate_workflow_graph,
)


VALID_HASH = "b" * 64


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
        "agent_role": "evidence-analysis",
        "task_scope": "Analyse authorised evidence",
        "status": "Running",
        "tool_permissions": ToolPermissionSnapshot(allowed_tools=("erp_read", "document_search")),
        "input_reference_ids": (uuid4(),),
        "output_summary": None,
        "error_record": None,
        "started_at_utc": "2026-12-08T12:00:00Z",
        "completed_at_utc": None,
        "stopping_reason": None,
    })


def tool_call(agent_id, workflow_id, *, tool_call_id=None) -> ToolCallEvent:
    return ToolCallEvent.model_validate({
        "id": tool_call_id or uuid4(),
        "agent_execution_id": agent_id,
        "workflow_execution_id": workflow_id,
        "tool_name": "erp_read",
        "tool_version": "1.0.0",
        "started_at_utc": "2026-12-08T12:05:00Z",
        "completed_at_utc": None,
        "status": "Running",
        "input_hash": VALID_HASH,
        "output_reference": None,
        "output_hash": None,
        "error_record": None,
    })


def test_empty_collections_are_valid() -> None:
    report = validate_workflow_graph(decision_request(), (), (), ())
    assert report.is_valid is True


def test_one_request_owned_workflow_is_valid() -> None:
    request = decision_request()
    report = validate_workflow_graph(request, (workflow(request.id),), (), ())
    assert report.is_valid is True


def test_multiple_workflows_for_request_are_valid() -> None:
    request = decision_request()
    report = validate_workflow_graph(
        request,
        (workflow(request.id), workflow(request.id)),
        (),
        (),
    )
    assert report.is_valid is True


def test_multiple_agents_in_one_workflow_are_valid() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    report = validate_workflow_graph(
        request,
        (workflow_record,),
        (agent(workflow_record.id), agent(workflow_record.id)),
        (),
    )
    assert report.is_valid is True


def test_valid_tool_call_is_valid() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    agent_record = agent(workflow_record.id)
    report = validate_workflow_graph(
        request,
        (workflow_record,),
        (agent_record,),
        (tool_call(agent_record.id, workflow_record.id),),
    )
    assert report.is_valid is True


def test_multiple_valid_tool_calls_are_valid() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    agent_record = agent(workflow_record.id)
    report = validate_workflow_graph(
        request,
        (workflow_record,),
        (agent_record,),
        (
            tool_call(agent_record.id, workflow_record.id),
            tool_call(agent_record.id, workflow_record.id),
        ),
    )
    assert report.is_valid is True


def test_complete_valid_request_workflow_agent_tool_chain() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    agent_record = agent(workflow_record.id)
    tool_call_record = tool_call(agent_record.id, workflow_record.id)
    report = validate_workflow_graph(
        request,
        (workflow_record,),
        (agent_record,),
        (tool_call_record,),
    )
    assert report.is_valid is True


def test_workflow_references_another_request() -> None:
    request = decision_request()
    mismatched = workflow(uuid4())
    report = validate_workflow_graph(request, (mismatched,), (), ())

    assert not report.is_valid
    issue = report.issues[0]
    assert issue.relationship == REQUEST_WORKFLOW
    assert issue.source_entity_type == "DecisionRequest"
    assert issue.source_entity_id == request.id
    assert issue.target_entity_type == "WorkflowExecution"
    assert issue.target_entity_id == mismatched.id


def test_multiple_workflows_reference_different_requests() -> None:
    request = decision_request()
    mismatched_one = workflow(uuid4())
    mismatched_two = workflow(uuid4())
    report = validate_workflow_graph(request, (mismatched_one, mismatched_two), (), ())

    issues = [issue for issue in report.issues if issue.relationship == REQUEST_WORKFLOW]
    assert len(issues) == 2


def test_duplicate_workflow_id_once() -> None:
    request = decision_request()
    duplicated_id = uuid4()
    workflows = (
        workflow(request.id, workflow_id=duplicated_id),
        workflow(request.id, workflow_id=duplicated_id),
    )
    report = validate_workflow_graph(request, workflows, (), ())

    duplicate_issues = [issue for issue in report.issues if "same workflow ID" in issue.explanation]
    assert len(duplicate_issues) == 1


def test_workflow_id_three_times_still_once() -> None:
    request = decision_request()
    duplicated_id = uuid4()
    workflows = tuple(workflow(request.id, workflow_id=duplicated_id) for _ in range(3))
    report = validate_workflow_graph(request, workflows, (), ())

    duplicate_issues = [issue for issue in report.issues if "same workflow ID" in issue.explanation]
    assert len(duplicate_issues) == 1


def test_agent_references_missing_workflow() -> None:
    request = decision_request()
    missing_workflow_id = uuid4()
    mismatched_agent = agent(missing_workflow_id)
    report = validate_workflow_graph(request, (), (mismatched_agent,), ())

    issue = report.issues[0]
    assert issue.relationship == WORKFLOW_AGENT
    assert issue.source_entity_type == "AgentExecution"
    assert issue.source_entity_id == mismatched_agent.id
    assert issue.target_entity_type == "WorkflowExecution"
    assert issue.target_entity_id == missing_workflow_id


def test_agent_references_workflow_outside_request_scope() -> None:
    request = decision_request()
    outside_workflow = workflow(uuid4())
    mismatched_agent = agent(outside_workflow.id)
    report = validate_workflow_graph(request, (outside_workflow,), (mismatched_agent,), ())

    issue = next(issue for issue in report.issues if issue.relationship == WORKFLOW_AGENT)
    assert issue.target_entity_id == outside_workflow.id


def test_duplicate_agent_id_once() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    duplicated_id = uuid4()
    agents = (
        agent(workflow_record.id, agent_id=duplicated_id),
        agent(workflow_record.id, agent_id=duplicated_id),
    )
    report = validate_workflow_graph(request, (workflow_record,), agents, ())

    duplicate_issues = [issue for issue in report.issues if "same agent ID" in issue.explanation]
    assert len(duplicate_issues) == 1
    assert duplicate_issues[0].relationship == WORKFLOW_AGENT
    assert duplicate_issues[0].source_entity_type == "WorkflowExecution"
    assert duplicate_issues[0].source_entity_id == workflow_record.id
    assert duplicate_issues[0].target_entity_type == "AgentExecution"
    assert duplicate_issues[0].target_entity_id == duplicated_id


def test_agent_id_three_times_still_once() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    duplicated_id = uuid4()
    agents = tuple(agent(workflow_record.id, agent_id=duplicated_id) for _ in range(3))
    report = validate_workflow_graph(request, (workflow_record,), agents, ())

    duplicate_issues = [issue for issue in report.issues if "same agent ID" in issue.explanation]
    assert len(duplicate_issues) == 1


def test_tool_call_references_missing_agent() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    missing_agent_id = uuid4()
    mismatched_call = tool_call(missing_agent_id, workflow_record.id)
    report = validate_workflow_graph(request, (workflow_record,), (), (mismatched_call,))

    issue = next(issue for issue in report.issues if issue.relationship == AGENT_TOOL_CALL)
    assert issue.target_entity_type == "AgentExecution"
    assert issue.target_entity_id == missing_agent_id


def test_tool_call_references_missing_workflow() -> None:
    request = decision_request()
    agent_record = agent(uuid4())
    missing_workflow_id = uuid4()
    mismatched_call = tool_call(agent_record.id, missing_workflow_id)
    report = validate_workflow_graph(request, (), (agent_record,), (mismatched_call,))

    issues = [issue for issue in report.issues if issue.relationship == WORKFLOW_TOOL_CALL]
    assert len(issues) == 1


def test_tool_call_references_agent_and_different_existing_workflow() -> None:
    request = decision_request()
    first_workflow = workflow(request.id)
    second_workflow = workflow(request.id)
    agent_record = agent(first_workflow.id)
    mismatched_call = tool_call(agent_record.id, second_workflow.id)
    report = validate_workflow_graph(
        request,
        (first_workflow, second_workflow),
        (agent_record,),
        (mismatched_call,),
    )

    consistency_issues = [issue for issue in report.issues if "workflow is different from" in issue.explanation]
    assert len(consistency_issues) == 1


def test_tool_call_agent_workflow_belongs_to_another_request() -> None:
    request = decision_request()
    outside_workflow = workflow(uuid4())
    agent_record = agent(outside_workflow.id)
    mismatched_call = tool_call(agent_record.id, outside_workflow.id)
    report = validate_workflow_graph(
        request,
        (outside_workflow,),
        (agent_record,),
        (mismatched_call,),
    )

    agent_workflow_issues = [issue for issue in report.issues if issue.relationship == WORKFLOW_AGENT]
    assert len(agent_workflow_issues) == 1


def test_duplicate_tool_call_id_once() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    agent_record = agent(workflow_record.id)
    duplicated_id = uuid4()
    calls = (
        tool_call(agent_record.id, workflow_record.id, tool_call_id=duplicated_id),
        tool_call(agent_record.id, workflow_record.id, tool_call_id=duplicated_id),
    )
    report = validate_workflow_graph(request, (workflow_record,), (agent_record,), calls)

    duplicate_issues = [issue for issue in report.issues if "same tool-call ID" in issue.explanation]
    assert len(duplicate_issues) == 1


def test_tool_call_id_three_times_still_once() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    agent_record = agent(workflow_record.id)
    duplicated_id = uuid4()
    calls = tuple(
        tool_call(agent_record.id, workflow_record.id, tool_call_id=duplicated_id)
        for _ in range(3)
    )
    report = validate_workflow_graph(request, (workflow_record,), (agent_record,), calls)

    duplicate_issues = [issue for issue in report.issues if "same tool-call ID" in issue.explanation]
    assert len(duplicate_issues) == 1


def test_workflow_ownership_and_missing_agent_workflow() -> None:
    request = decision_request()
    mismatched_workflow = workflow(uuid4())
    mismatched_agent = agent(uuid4())
    report = validate_workflow_graph(request, (mismatched_workflow,), (mismatched_agent,), ())

    assert len(report.issues) == 2


def test_agent_missing_workflow_and_tool_call_missing_agent() -> None:
    request = decision_request()
    missing_workflow_id = uuid4()
    missing_agent_id = uuid4()
    mismatched_agent = agent(missing_workflow_id)
    mismatched_call = tool_call(missing_agent_id, missing_workflow_id)
    report = validate_workflow_graph(request, (), (mismatched_agent,), (mismatched_call,))

    assert len(report.issues) == 3


def test_tool_call_mismatch_and_duplicate_ids() -> None:
    request = decision_request()
    first_workflow = workflow(request.id)
    second_workflow = workflow(request.id)
    agent_record = agent(first_workflow.id)
    duplicated_call_id = uuid4()
    mismatched_call = tool_call(agent_record.id, second_workflow.id, tool_call_id=duplicated_call_id)
    report = validate_workflow_graph(
        request,
        (first_workflow, second_workflow),
        (agent_record,),
        (mismatched_call, mismatched_call),
    )

    assert len(report.issues) == 2


def test_several_independent_errors_accumulate() -> None:
    request = decision_request()
    mismatched_workflow = workflow(uuid4())
    missing_workflow_id = uuid4()
    mismatched_agent = agent(missing_workflow_id)
    missing_agent_id = uuid4()
    missing_tool_workflow_id = uuid4()
    mismatched_call = tool_call(missing_agent_id, missing_tool_workflow_id)
    report = validate_workflow_graph(
        request,
        (mismatched_workflow,),
        (mismatched_agent,),
        (mismatched_call,),
    )

    assert report.is_valid is False
    assert len(report.issues) == 4


def test_supplied_tuples_and_entities_are_not_mutated() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    agent_record = agent(workflow_record.id)
    tool_call_record = tool_call(agent_record.id, workflow_record.id)
    workflows = (workflow_record,)
    agents = (agent_record,)
    calls = (tool_call_record,)

    original_workflow_ids = tuple(item.id for item in workflows)
    original_agent_ids = tuple(item.id for item in agents)
    original_call_ids = tuple(item.id for item in calls)
    validate_workflow_graph(request, workflows, agents, calls)

    assert tuple(item.id for item in workflows) == original_workflow_ids
    assert tuple(item.id for item in agents) == original_agent_ids
    assert tuple(item.id for item in calls) == original_call_ids
    assert workflows[0] is workflow_record
    assert agents[0] is agent_record
    assert calls[0] is tool_call_record


def test_repeated_calls_produce_equivalent_deterministic_reports() -> None:
    request = decision_request()
    first_workflow = workflow(request.id)
    second_workflow = workflow(uuid4())
    agent_record = agent(uuid4())
    call_record = tool_call(uuid4(), uuid4())

    first = validate_workflow_graph(
        request,
        (first_workflow, second_workflow),
        (agent_record,),
        (call_record,),
    )
    second = validate_workflow_graph(
        request,
        (first_workflow, second_workflow),
        (agent_record,),
        (call_record,),
    )

    assert first == second
