from __future__ import annotations

from uuid import UUID

from backend.application.decision_request_service import (
    DecisionRequestApplicationError,
    DecisionRequestNotFoundError,
    DecisionRequestService,
)
from backend.application.validation_service import DecisionRequestAggregateInput
from backend.domain.human_decision import FinalHumanDecision


class FinalHumanDecisionNotFoundError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID, decision_id: UUID) -> None:
        self.request_id = request_id
        self.decision_id = decision_id
        super().__init__(f"No final human decision {decision_id} exists for decision request {request_id}.")


class DuplicateFinalHumanDecisionError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID, decision_id: UUID) -> None:
        self.request_id = request_id
        self.decision_id = decision_id
        super().__init__(f"A final human decision with ID {decision_id} already exists for decision request {request_id}.")


class FinalHumanDecisionOutOfScopeError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID, decision: FinalHumanDecision) -> None:
        self.request_id = request_id
        self.decision = decision
        super().__init__(f"Final human decision {decision.id} is outside decision request {request_id} scope.")


class FinalHumanDecisionService:
    """Application operations for explicitly supplied final human decisions."""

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

    def record(
        self,
        request_id: UUID,
        decision: FinalHumanDecision,
    ) -> FinalHumanDecision:
        aggregate = self._decision_request_service.get_by_id(request_id)

        if decision.decision_request_id != request_id:
            raise FinalHumanDecisionOutOfScopeError(request_id, decision)

        if decision.recommendation_id is not None:
            recommendation_ids = {
                item.id
                for item in aggregate.recommendations
                if item.decision_request_id == request_id
            }
            if decision.recommendation_id not in recommendation_ids:
                raise FinalHumanDecisionOutOfScopeError(request_id, decision)

        if decision.selected_alternative_id is not None:
            alternative_ids = {
                item.id
                for item in aggregate.alternatives
                if item.decision_request_id == request_id
            }
            if decision.selected_alternative_id not in alternative_ids:
                raise FinalHumanDecisionOutOfScopeError(request_id, decision)

        approval_ids = {
            item.id
            for item in aggregate.approvals
            if item.decision_request_id == request_id
        }
        if decision.approval_record_id not in approval_ids:
            raise FinalHumanDecisionOutOfScopeError(request_id, decision)

        if any(existing.id == decision.id for existing in aggregate.final_decisions):
            raise DuplicateFinalHumanDecisionError(request_id, decision.id)

        aggregate_data = aggregate.model_dump()
        aggregate_data["final_decisions"] = aggregate.final_decisions + (decision,)
        updated = DecisionRequestAggregateInput.model_validate(aggregate_data)
        stored = self._decision_request_service.replace_aggregate(request_id, updated)

        stored_decision = next(
            item for item in stored.final_decisions if item.id == decision.id
        )
        return stored_decision.model_copy(deep=True)

    def get_by_id(
        self,
        request_id: UUID,
        decision_id: UUID,
    ) -> FinalHumanDecision:
        try:
            aggregate = self._decision_request_service.get_by_id(request_id)
        except DecisionRequestNotFoundError as exc:
            raise FinalHumanDecisionNotFoundError(request_id, decision_id) from exc

        for decision in aggregate.final_decisions:
            if decision.id == decision_id:
                if decision.decision_request_id != request_id:
                    raise FinalHumanDecisionNotFoundError(request_id, decision_id)
                return decision.model_copy(deep=True)
        raise FinalHumanDecisionNotFoundError(request_id, decision_id)

    def list_for_request(self, request_id: UUID) -> tuple[FinalHumanDecision, ...]:
        aggregate = self._decision_request_service.get_by_id(request_id)
        decisions = tuple(sorted(
            (
                item
                for item in aggregate.final_decisions
                if item.decision_request_id == request_id
            ),
            key=lambda item: (item.decided_at_utc, str(item.id)),
        ))
        return tuple(item.model_copy(deep=True) for item in decisions)
