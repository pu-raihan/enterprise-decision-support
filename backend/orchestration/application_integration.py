from __future__ import annotations

from uuid import UUID

from backend.application.application_facade import ApplicationFacade
from backend.application.decision_request_service import (
    DecisionRequestApplicationError,
    DecisionRequestService,
)
from backend.application.validation_service import DecisionRequestAggregateInput
from backend.domain.decision import RiskRecord


class DuplicateRiskRecordError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID, risk_id: UUID) -> None:
        self.request_id = request_id
        self.risk_id = risk_id
        super().__init__(f"A risk record with ID {risk_id} already exists for decision request {request_id}.")


class RiskRecordOutOfScopeError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID, risk_id: UUID) -> None:
        self.request_id = request_id
        self.risk_id = risk_id
        super().__init__(f"Risk record {risk_id} is outside decision request {request_id} scope.")


class RiskRecordApplicationIntegration:
    """Explicitly accepts generated risk records through the M2 aggregate boundary."""

    def __init__(
        self,
        decision_request_service: DecisionRequestService | None = None,
        facade: ApplicationFacade | None = None,
    ) -> None:
        if facade is not None:
            if (
                decision_request_service is not None
                and decision_request_service is not facade.decision_requests
            ):
                raise ValueError(
                    "facade and decision_request_service must reference the same service"
                )
            self._decision_request_service = facade.decision_requests
        elif decision_request_service is not None:
            self._decision_request_service = decision_request_service
        else:
            self._decision_request_service = DecisionRequestService()

    def accept_risk_records(
        self,
        request_id: UUID,
        risk_records: tuple[RiskRecord, ...],
    ) -> DecisionRequestAggregateInput:
        aggregate = self._decision_request_service.get_by_id(request_id)

        for record in risk_records:
            if record.decision_request_id != request_id:
                raise RiskRecordOutOfScopeError(request_id, record.id)

        existing_ids = {item.id for item in aggregate.risks}
        incoming_ids = {item.id for item in risk_records}
        if len(incoming_ids) != len(risk_records):
            duplicated = next(record.id for record in risk_records if sum(other.id == record.id for other in risk_records) > 1)
            raise DuplicateRiskRecordError(request_id, duplicated)

        duplicate_ids = existing_ids.intersection(incoming_ids)
        if duplicate_ids:
            duplicated = sorted(duplicate_ids, key=str)[0]
            raise DuplicateRiskRecordError(request_id, duplicated)

        aggregate_data = aggregate.model_dump()
        aggregate_data["risks"] = aggregate.risks + tuple(risk_records)
        updated = DecisionRequestAggregateInput.model_validate(aggregate_data)
        return self._decision_request_service.replace_aggregate(request_id, updated)
