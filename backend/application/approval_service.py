from __future__ import annotations

from uuid import UUID

from backend.application.decision_request_service import (
    DecisionRequestApplicationError,
    DecisionRequestNotFoundError,
    DecisionRequestService,
)
from backend.application.validation_service import DecisionRequestAggregateInput
from backend.domain.workflow import ApprovalRecord


class ApprovalNotFoundError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID, approval_id: UUID) -> None:
        self.request_id = request_id
        self.approval_id = approval_id
        super().__init__(f"No approval {approval_id} exists for decision request {request_id}.")


class DuplicateApprovalError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID, approval_id: UUID) -> None:
        self.request_id = request_id
        self.approval_id = approval_id
        super().__init__(f"An approval with ID {approval_id} already exists for decision request {request_id}.")


class ApprovalOutOfScopeError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID, approval: ApprovalRecord) -> None:
        self.request_id = request_id
        self.approval = approval
        super().__init__(f"Approval {approval.id} is outside decision request {request_id} scope.")


class ApprovalService:
    """Application operations for approval records in a DecisionRequest aggregate."""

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

    def record(self, request_id: UUID, approval: ApprovalRecord) -> ApprovalRecord:
        aggregate = self._decision_request_service.get_by_id(request_id)

        if approval.decision_request_id != request_id:
            raise ApprovalOutOfScopeError(request_id, approval)

        if approval.workflow_execution_id is not None:
            workflow_ids = {workflow.id for workflow in aggregate.workflows}
            if approval.workflow_execution_id not in workflow_ids:
                raise ApprovalOutOfScopeError(request_id, approval)

        if any(existing.id == approval.id for existing in aggregate.approvals):
            raise DuplicateApprovalError(request_id, approval.id)

        aggregate_data = aggregate.model_dump()
        aggregate_data["approvals"] = aggregate.approvals + (approval,)
        updated = DecisionRequestAggregateInput.model_validate(aggregate_data)
        stored = self._decision_request_service.replace_aggregate(request_id, updated)

        stored_approval = next(
            item for item in stored.approvals if item.id == approval.id
        )
        return stored_approval.model_copy(deep=True)

    def get_by_id(self, request_id: UUID, approval_id: UUID) -> ApprovalRecord:
        try:
            aggregate = self._decision_request_service.get_by_id(request_id)
        except DecisionRequestNotFoundError as exc:
            raise ApprovalNotFoundError(request_id, approval_id) from exc

        for approval in aggregate.approvals:
            if approval.id == approval_id:
                if approval.decision_request_id != request_id:
                    raise ApprovalNotFoundError(request_id, approval_id)
                return approval.model_copy(deep=True)
        raise ApprovalNotFoundError(request_id, approval_id)

    def list_for_request(self, request_id: UUID) -> tuple[ApprovalRecord, ...]:
        aggregate = self._decision_request_service.get_by_id(request_id)
        approvals = tuple(sorted(
            (item for item in aggregate.approvals if item.decision_request_id == request_id),
            key=lambda item: (item.timestamp_utc, str(item.id)),
        ))
        return tuple(item.model_copy(deep=True) for item in approvals)
