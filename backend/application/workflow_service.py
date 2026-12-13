from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from backend.application.decision_request_service import (
    DecisionRequestApplicationError,
    DecisionRequestNotFoundError,
    DecisionRequestService,
)
from backend.application.validation_service import DecisionRequestAggregateInput
from backend.domain.workflow import WorkflowExecution


class WorkflowNotFoundError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID, workflow_id: UUID) -> None:
        self.request_id = request_id
        self.workflow_id = workflow_id
        super().__init__(
            f"No workflow {workflow_id} exists for decision request {request_id}."
        )


class WorkflowCreationNotPermittedError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID, reason: str) -> None:
        self.request_id = request_id
        self.reason = reason
        super().__init__(
            f"Workflow creation is not permitted for decision request {request_id}: {reason}"
        )


class DuplicateWorkflowError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID, workflow_id: UUID) -> None:
        self.request_id = request_id
        self.workflow_id = workflow_id
        super().__init__(
            f"A workflow with ID {workflow_id} already exists for decision request {request_id}."
        )


class UnsupportedStageProgressionError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID, workflow_id: UUID) -> None:
        self.request_id = request_id
        self.workflow_id = workflow_id
        super().__init__(
            "Explicit workflow stage progression is unsupported: WorkflowExecution "
            "defines an open current_stage string but no domain stage transition table."
        )


class DecisionWorkflowService:
    """Deterministic application boundary for decision workflow executions."""

    WORKFLOW_VERSION = "1.0.0"

    def __init__(
        self,
        decision_request_service: DecisionRequestService | None = None,
    ) -> None:
        self._decision_request_service = (
            decision_request_service
            if decision_request_service is not None
            else DecisionRequestService()
        )

    @property
    def decision_request_service(self) -> DecisionRequestService:
        return self._decision_request_service

    def start(self, request_id: UUID) -> WorkflowExecution:
        # The domain and integration validators do not define a request-status
        # eligibility rule for workflow creation, so status is not restricted here.
        aggregate = self._decision_request_service.get_by_id(request_id)

        existing_ids = {workflow.id for workflow in aggregate.workflows}
        workflow_id = uuid4()
        while workflow_id in existing_ids:
            workflow_id = uuid4()

        now = datetime.now(timezone.utc)
        workflow = WorkflowExecution.model_validate({
            "id": workflow_id,
            "decision_request_id": request_id,
            "workflow_version": self.WORKFLOW_VERSION,
            "status": "Running",
            "started_at_utc": now,
            "completed_at_utc": None,
            "current_stage": None,
            "stopping_reason": None,
            "error_summary": None,
            "created_at_utc": now,
        })

        aggregate_data = aggregate.model_dump()
        aggregate_data["workflows"] = tuple(
            aggregate.workflows
        ) + (workflow,)
        updated_aggregate = DecisionRequestAggregateInput.model_validate(
            aggregate_data
        )

        stored = self._decision_request_service.replace_aggregate(
            request_id,
            updated_aggregate,
        )
        for stored_workflow in stored.workflows:
            if stored_workflow.id == workflow_id:
                return stored_workflow.model_copy(deep=True)

        raise WorkflowCreationNotPermittedError(
            request_id,
            "the workflow was not present after validated aggregate replacement",
        )

    def get_workflows(self, request_id: UUID) -> tuple[WorkflowExecution, ...]:
        aggregate = self._decision_request_service.get_by_id(request_id)
        workflows = tuple(sorted(
            aggregate.workflows,
            key=lambda workflow: (
                workflow.started_at_utc,
                str(workflow.id),
            ),
        ))
        return tuple(workflow.model_copy(deep=True) for workflow in workflows)

    def get_workflow(
        self,
        request_id: UUID,
        workflow_id: UUID,
    ) -> WorkflowExecution:
        try:
            aggregate = self._decision_request_service.get_by_id(request_id)
        except DecisionRequestNotFoundError as exc:
            raise WorkflowNotFoundError(request_id, workflow_id) from exc
        for workflow in aggregate.workflows:
            if workflow.id == workflow_id:
                if workflow.decision_request_id != request_id:
                    raise WorkflowNotFoundError(request_id, workflow_id)
                return workflow.model_copy(deep=True)
        raise WorkflowNotFoundError(request_id, workflow_id)

    def advance_stage(
        self,
        request_id: UUID,
        workflow_id: UUID,
        new_stage: str,
    ) -> WorkflowExecution:
        aggregate = self._decision_request_service.get_by_id(request_id)
        workflow = next(
            (
                item
                for item in aggregate.workflows
                if item.id == workflow_id
                and item.decision_request_id == request_id
            ),
            None,
        )
        if workflow is None:
            raise WorkflowNotFoundError(request_id, workflow_id)
        raise UnsupportedStageProgressionError(request_id, workflow_id)
