from __future__ import annotations

from uuid import UUID

from backend.application.approval_service import ApprovalService
from backend.application.decision_request_service import (
    DecisionRequestApplicationError,
    DecisionRequestService,
)
from backend.application.final_decision_service import FinalHumanDecisionService
from backend.application.validation_service import (
    AggregateValidationService,
    DecisionRequestAggregateInput,
)
from backend.application.workflow_service import DecisionWorkflowService
from backend.domain.human_decision import FinalHumanDecision
from backend.domain.workflow import ApprovalRecord, WorkflowExecution
from backend.integration.validation import IntegrationValidationReport


class InconsistentApplicationDependenciesError(DecisionRequestApplicationError):
    """Raised when injected services are backed by different request services."""


class ApplicationFacade:
    """Coherent injectable interface over the M2 application services."""

    def __init__(
        self,
        decision_request_service: DecisionRequestService | None = None,
        workflow_service: DecisionWorkflowService | None = None,
        approval_service: ApprovalService | None = None,
        final_decision_service: FinalHumanDecisionService | None = None,
        validation_service: AggregateValidationService | None = None,
    ) -> None:
        injected_support = tuple(
            service
            for service in (workflow_service, approval_service, final_decision_service)
            if service is not None
        )

        if decision_request_service is None and injected_support:
            decision_request_service = injected_support[0].decision_request_service

        if decision_request_service is None:
            chosen_validation = (
                validation_service
                if validation_service is not None
                else AggregateValidationService()
            )
            self.decision_requests = DecisionRequestService(
                validation_service=chosen_validation
            )
        else:
            if (
                validation_service is not None
                and validation_service is not decision_request_service.validation_service
            ):
                raise InconsistentApplicationDependenciesError(
                    "A custom DecisionRequestService and validation service must govern the same validator instance."
                )
            self.decision_requests = decision_request_service

        self.validation_service = self.decision_requests.validation_service

        for service in injected_support:
            if service.decision_request_service is not self.decision_requests:
                raise InconsistentApplicationDependenciesError(
                    "All injected supporting services must be backed by the facade DecisionRequestService."
                )

        self.workflows = (
            workflow_service
            if workflow_service is not None
            else DecisionWorkflowService(self.decision_requests)
        )
        self.approvals = (
            approval_service
            if approval_service is not None
            else ApprovalService(self.decision_requests)
        )
        self.final_decisions = (
            final_decision_service
            if final_decision_service is not None
            else FinalHumanDecisionService(self.decision_requests)
        )

    def create_request(
        self,
        aggregate: DecisionRequestAggregateInput,
    ) -> DecisionRequestAggregateInput:
        return self.decision_requests.create(aggregate)

    def get_request(self, request_id: UUID) -> DecisionRequestAggregateInput:
        return self.decision_requests.get_by_id(request_id)

    def start_workflow(self, request_id: UUID) -> WorkflowExecution:
        return self.workflows.start(request_id)

    def get_workflows(self, request_id: UUID) -> tuple[WorkflowExecution, ...]:
        return self.workflows.get_workflows(request_id)

    def record_approval(
        self,
        request_id: UUID,
        approval: ApprovalRecord,
    ) -> ApprovalRecord:
        return self.approvals.record(request_id, approval)

    def get_approval(self, request_id: UUID, approval_id: UUID) -> ApprovalRecord:
        return self.approvals.get_by_id(request_id, approval_id)

    def record_final_decision(
        self,
        request_id: UUID,
        decision: FinalHumanDecision,
    ) -> FinalHumanDecision:
        return self.final_decisions.record(request_id, decision)

    def get_final_decision(
        self,
        request_id: UUID,
        decision_id: UUID,
    ) -> FinalHumanDecision:
        return self.final_decisions.get_by_id(request_id, decision_id)

    def get_current_aggregate(
        self,
        request_id: UUID,
    ) -> tuple[DecisionRequestAggregateInput, IntegrationValidationReport]:
        aggregate = self.decision_requests.get_by_id(request_id)
        report = self.validation_service.validate(aggregate)
        return aggregate, report

    def get_workflow(self, request_id: UUID, workflow_id: UUID) -> WorkflowExecution:
        return self.workflows.get_workflow(request_id, workflow_id)

    def list_approvals(self, request_id: UUID) -> tuple[ApprovalRecord, ...]:
        return self.approvals.list_for_request(request_id)

    def list_final_decisions(self, request_id: UUID) -> tuple[FinalHumanDecision, ...]:
        return self.final_decisions.list_for_request(request_id)
