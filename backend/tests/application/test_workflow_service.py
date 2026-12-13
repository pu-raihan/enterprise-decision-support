from datetime import date
from unittest.mock import patch
from uuid import uuid4

import pytest

from backend.application.decision_request_service import (
    AggregateValidationFailure,
    DecisionRequestService,
    InMemoryDecisionRequestRepository,
)
from backend.application.validation_service import (
    DecisionRequestAggregateInput,
)
from backend.application.workflow_service import (
    DecisionWorkflowService,
    UnsupportedStageProgressionError,
    WorkflowNotFoundError,
)
from backend.domain.decision import (
    DecisionContext,
    DecisionRequest,
    StrategicAlternative,
)
from backend.domain.workflow import WorkflowExecution
from backend.integration.validation import IntegrationValidationIssue, IntegrationValidationReport


def decision_request(status: str = "Draft") -> DecisionRequest:
    return DecisionRequest.model_validate({
        "id": uuid4(),
        "title": "Choose an investment",
        "category_id": "investment_selection",
        "status": status,
        "created_by": "reviewer-001",
        "created_at_utc": "2026-12-13T12:00:00Z",
        "updated_at_utc": "2026-12-13T12:30:00Z",
        "requested_decision_type": "Investment selection",
    })


def valid_aggregate(status: str = "Draft") -> DecisionRequestAggregateInput:
    request = decision_request(status)
    context = DecisionContext.model_validate({
        "id": uuid4(),
        "decision_request_id": request.id,
        "objective": "Choose an investment",
        "scope": "Investment portfolio",
        "constraints": [],
        "decision_horizon_start": date(2027, 1, 1),
        "decision_horizon_end": date(2027, 12, 31),
        "version": 1,
        "status": "Active",
    })
    alternative = StrategicAlternative.model_validate({
        "id": uuid4(),
        "decision_request_id": request.id,
        "name": "Alternative A",
        "description": "First investment option.",
        "status": "Proposed",
        "source_type": "HumanProposed",
        "source_execution_id": None,
        "created_at_utc": "2026-12-13T12:00:00Z",
    })
    return DecisionRequestAggregateInput(
        request=request,
        contexts=(context,),
        alternatives=(alternative,),
    )


class RejectAllValidation:
    def validate(self, aggregate: DecisionRequestAggregateInput) -> IntegrationValidationReport:
        issue = IntegrationValidationIssue(
            relationship="WorkflowTestRelationship",
            explanation="The proposed aggregate update is invalid.",
        )
        return IntegrationValidationReport(issues=(issue,))


def test_start_workflow_for_existing_request() -> None:
    decision_service = DecisionRequestService()
    aggregate = valid_aggregate()
    decision_service.create(aggregate)
    workflow_service = DecisionWorkflowService(decision_service)

    workflow = workflow_service.start(aggregate.request.id)

    assert workflow.decision_request_id == aggregate.request.id
    assert workflow.status == "Running"
    assert workflow.workflow_version == "1.0.0"
    assert workflow.started_at_utc.tzinfo is not None
    assert workflow.completed_at_utc is None
    assert workflow.created_at_utc == workflow.started_at_utc


def test_start_unknown_request_raises_not_found() -> None:
    from backend.application.decision_request_service import DecisionRequestNotFoundError

    workflow_service = DecisionWorkflowService()

    with pytest.raises(DecisionRequestNotFoundError):
        workflow_service.start(uuid4())


def test_start_preserves_existing_workflows() -> None:
    decision_service = DecisionRequestService()
    aggregate = valid_aggregate()
    existing = WorkflowExecution.model_validate({
        "id": uuid4(),
        "decision_request_id": aggregate.request.id,
        "workflow_version": "1.0.0",
        "status": "Completed",
        "started_at_utc": "2026-12-13T12:00:00Z",
        "completed_at_utc": "2026-12-13T12:30:00Z",
        "current_stage": None,
        "stopping_reason": None,
        "error_summary": None,
        "created_at_utc": "2026-12-13T11:59:00Z",
    })
    aggregate = DecisionRequestAggregateInput.model_validate(
        {**aggregate.model_dump(), "workflows": (existing,)}
    )
    decision_service.create(aggregate)

    workflow = DecisionWorkflowService(decision_service).start(aggregate.request.id)

    stored = decision_service.get_by_id(aggregate.request.id)
    assert existing.id in tuple(item.id for item in stored.workflows)
    assert workflow.id not in (existing.id,)


def test_duplicate_generated_workflow_id_is_skipped() -> None:
    decision_service = DecisionRequestService()
    aggregate = valid_aggregate()
    existing = WorkflowExecution.model_validate({
        "id": uuid4(),
        "decision_request_id": aggregate.request.id,
        "workflow_version": "1.0.0",
        "status": "Running",
        "started_at_utc": "2026-12-13T12:00:00Z",
        "completed_at_utc": None,
        "current_stage": None,
        "stopping_reason": None,
        "error_summary": None,
        "created_at_utc": "2026-12-13T12:00:00Z",
    })
    aggregate = aggregate.model_copy(update={"workflows": (existing,)})
    decision_service.create(aggregate)
    new_id = uuid4()

    with patch(
        "backend.application.workflow_service.uuid4",
        side_effect=(existing.id, new_id),
    ):
        workflow = DecisionWorkflowService(decision_service).start(aggregate.request.id)

    assert workflow.id == new_id


def test_failed_workflow_creation_preserves_original_aggregate() -> None:
    repository = InMemoryDecisionRequestRepository()
    aggregate = valid_aggregate()
    real_decision_service = DecisionRequestService(repository=repository)
    real_decision_service.create(aggregate)
    before = repository.get(aggregate.request.id)

    rejecting_decision_service = DecisionRequestService(
        repository=repository,
        validation_service=RejectAllValidation(),
    )

    with pytest.raises(AggregateValidationFailure) as exc_info:
        DecisionWorkflowService(rejecting_decision_service).start(aggregate.request.id)

    assert exc_info.value.report.issues[0].relationship == "WorkflowTestRelationship"
    assert repository.get(aggregate.request.id).model_dump() == before.model_dump()


def test_get_workflows_returns_request_workflows_in_deterministic_order() -> None:
    decision_service = DecisionRequestService()
    aggregate = valid_aggregate()
    first = WorkflowExecution.model_validate({
        "id": uuid4(),
        "decision_request_id": aggregate.request.id,
        "workflow_version": "1.0.0",
        "status": "Running",
        "started_at_utc": "2026-12-13T12:10:00Z",
        "completed_at_utc": None,
        "current_stage": None,
        "stopping_reason": None,
        "error_summary": None,
        "created_at_utc": "2026-12-13T12:10:00Z",
    })
    second = WorkflowExecution.model_validate({
        "id": uuid4(),
        "decision_request_id": aggregate.request.id,
        "workflow_version": "1.0.0",
        "status": "Running",
        "started_at_utc": "2026-12-13T12:05:00Z",
        "completed_at_utc": None,
        "current_stage": None,
        "stopping_reason": None,
        "error_summary": None,
        "created_at_utc": "2026-12-13T12:05:00Z",
    })
    aggregate = aggregate.model_copy(update={"workflows": (first, second)})
    decision_service.create(aggregate)
    workflow_service = DecisionWorkflowService(decision_service)

    result = workflow_service.get_workflows(aggregate.request.id)

    assert tuple(item.id for item in result) == (second.id, first.id)
    assert result == workflow_service.get_workflows(aggregate.request.id)


def test_get_specific_workflow_is_request_scoped() -> None:
    decision_service = DecisionRequestService()
    aggregate = valid_aggregate()
    decision_service.create(aggregate)
    workflow = DecisionWorkflowService(decision_service).start(aggregate.request.id)

    result = DecisionWorkflowService(decision_service).get_workflow(
        aggregate.request.id,
        workflow.id,
    )

    assert result.id == workflow.id


def test_get_workflow_rejects_another_request_or_unknown_id() -> None:
    decision_service = DecisionRequestService()
    aggregate = valid_aggregate()
    decision_service.create(aggregate)
    workflow_service = DecisionWorkflowService(decision_service)
    workflow = workflow_service.start(aggregate.request.id)

    with pytest.raises(WorkflowNotFoundError):
        workflow_service.get_workflow(uuid4(), workflow.id)

    with pytest.raises(WorkflowNotFoundError):
        workflow_service.get_workflow(aggregate.request.id, uuid4())


def test_returned_workflows_do_not_expose_repository_state() -> None:
    decision_service = DecisionRequestService()
    aggregate = valid_aggregate()
    decision_service.create(aggregate)
    workflow_service = DecisionWorkflowService(decision_service)
    workflow = workflow_service.start(aggregate.request.id)

    workflow.error_summary = "caller mutation"

    retrieved = workflow_service.get_workflow(aggregate.request.id, workflow.id)
    assert retrieved.error_summary is None


def test_stage_progression_is_explicitly_unsupported() -> None:
    decision_service = DecisionRequestService()
    aggregate = valid_aggregate()
    decision_service.create(aggregate)
    workflow_service = DecisionWorkflowService(decision_service)
    workflow = workflow_service.start(aggregate.request.id)

    with pytest.raises(UnsupportedStageProgressionError):
        workflow_service.advance_stage(
            aggregate.request.id,
            workflow.id,
            "ContextInterpretation",
        )


def test_workflow_service_preserves_existing_data_and_input() -> None:
    decision_service = DecisionRequestService()
    aggregate = valid_aggregate()
    decision_service.create(aggregate)
    original = decision_service.get_by_id(aggregate.request.id).model_dump()

    workflow_service = DecisionWorkflowService(decision_service)
    result = workflow_service.start(aggregate.request.id)

    assert decision_service.get_by_id(aggregate.request.id).model_dump()["workflows"]
    assert aggregate.model_dump() == original
    assert result.id is not None


def test_invalid_aggregate_update_error_is_exported_from_application_package() -> None:
    from backend.application import InvalidAggregateUpdateError

    assert InvalidAggregateUpdateError.__name__ == "InvalidAggregateUpdateError"


@pytest.mark.parametrize(
    "status",
    ("Draft", "Active", "WaitingApproval", "Completed", "Cancelled", "Superseded"),
)
def test_workflow_creation_is_not_restricted_by_request_status(status: str) -> None:
    decision_service = DecisionRequestService()
    aggregate = valid_aggregate(status)
    decision_service.create(aggregate)

    workflow = DecisionWorkflowService(decision_service).start(aggregate.request.id)

    assert workflow.decision_request_id == aggregate.request.id
