from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Protocol
from uuid import UUID

from pydantic import ValidationError

from backend.application.validation_service import (
    AggregateValidationService,
    DecisionRequestAggregateInput,
)
from backend.domain.common import DecisionStatus
from backend.domain.decision import DecisionRequest
from backend.integration.validation import IntegrationValidationReport


class DecisionRequestApplicationError(Exception):
    """Base class for decision-request application failures."""


class DuplicateDecisionRequestError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID) -> None:
        self.request_id = request_id
        super().__init__(f"A decision request with ID {request_id} already exists.")


class DecisionRequestNotFoundError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID) -> None:
        self.request_id = request_id
        super().__init__(f"No decision request exists with ID {request_id}.")


class AggregateValidationFailure(DecisionRequestApplicationError):
    def __init__(self, report: IntegrationValidationReport) -> None:
        self.report = report
        super().__init__("The decision-request aggregate failed integration validation.")


class InvalidDecisionRequestStatusError(DecisionRequestApplicationError):
    def __init__(self, new_status: object, cause: ValidationError | ValueError) -> None:
        self.new_status = new_status
        self.cause = cause
        super().__init__(f"Invalid decision request status: {new_status!r}")


class InvalidAggregateUpdateError(DecisionRequestApplicationError):
    def __init__(self, request_id: UUID, cause: object) -> None:
        self.request_id = request_id
        self.cause = cause
        super().__init__(f"The aggregate update is invalid for decision request {request_id}.")


class DecisionRequestRepository(Protocol):
    def contains(self, request_id: UUID) -> bool: ...

    def add(self, aggregate: DecisionRequestAggregateInput) -> DecisionRequestAggregateInput: ...

    def get(self, request_id: UUID) -> DecisionRequestAggregateInput | None: ...

    def replace(self, aggregate: DecisionRequestAggregateInput) -> DecisionRequestAggregateInput: ...


class InMemoryDecisionRequestRepository:
    """Small isolated in-memory repository for DecisionRequest aggregates."""

    def __init__(self) -> None:
        self._aggregates: dict[UUID, DecisionRequestAggregateInput] = {}

    def contains(self, request_id: UUID) -> bool:
        return request_id in self._aggregates

    def add(self, aggregate: DecisionRequestAggregateInput) -> DecisionRequestAggregateInput:
        request_id = aggregate.request.id
        if request_id in self._aggregates:
            raise DuplicateDecisionRequestError(request_id)
        stored = aggregate.model_copy(deep=True)
        self._aggregates[request_id] = stored
        return stored.model_copy(deep=True)

    def get(self, request_id: UUID) -> DecisionRequestAggregateInput | None:
        stored = self._aggregates.get(request_id)
        if stored is None:
            return None
        return stored.model_copy(deep=True)

    def replace(self, aggregate: DecisionRequestAggregateInput) -> DecisionRequestAggregateInput:
        request_id = aggregate.request.id
        stored = aggregate.model_copy(deep=True)
        self._aggregates[request_id] = stored
        return stored.model_copy(deep=True)


class DecisionRequestService:
    """Application interface for create, retrieve and status update operations."""

    def __init__(
        self,
        repository: DecisionRequestRepository | None = None,
        validation_service: AggregateValidationService | None = None,
    ) -> None:
        self._repository = (
            repository
            if repository is not None
            else InMemoryDecisionRequestRepository()
        )
        self._validation_service = (
            validation_service
            if validation_service is not None
            else AggregateValidationService()
        )

    @property
    def validation_service(self) -> AggregateValidationService:
        return self._validation_service

    @property
    def repository(self) -> DecisionRequestRepository:
        return self._repository

    def create(self, aggregate: DecisionRequestAggregateInput) -> DecisionRequestAggregateInput:
        report = self._validation_service.validate(aggregate)
        if not report.is_valid:
            raise AggregateValidationFailure(report)

        if self._repository.contains(aggregate.request.id):
            raise DuplicateDecisionRequestError(aggregate.request.id)

        return self._repository.add(aggregate)

    def get_by_id(self, request_id: UUID) -> DecisionRequestAggregateInput:
        aggregate = self._repository.get(request_id)
        if aggregate is None:
            raise DecisionRequestNotFoundError(request_id)
        return aggregate

    def update_status(
        self,
        request_id: UUID,
        new_status: DecisionStatus,
    ) -> DecisionRequestAggregateInput:
        existing = self.get_by_id(request_id)

        try:
            normalized_status = (
                new_status
                if isinstance(new_status, DecisionStatus)
                else DecisionStatus(new_status)
            )
        except (TypeError, ValueError) as exc:
            raise InvalidDecisionRequestStatusError(new_status, exc) from exc

        request_data = existing.request.model_dump()
        request_data["status"] = normalized_status
        updated_timestamp = datetime.now(timezone.utc)
        if updated_timestamp <= existing.request.updated_at_utc:
            updated_timestamp = existing.request.updated_at_utc + timedelta(microseconds=1)
        request_data["updated_at_utc"] = updated_timestamp
        try:
            updated_request = DecisionRequest.model_validate(request_data)
        except ValidationError as exc:
            raise InvalidDecisionRequestStatusError(new_status, exc) from exc

        aggregate_data = existing.model_dump()
        aggregate_data["request"] = updated_request.model_dump()
        try:
            updated_aggregate = DecisionRequestAggregateInput.model_validate(aggregate_data)
        except ValidationError as exc:
            raise InvalidDecisionRequestStatusError(new_status, exc) from exc

        report = self._validation_service.validate(updated_aggregate)
        if not report.is_valid:
            raise AggregateValidationFailure(report)

        return self._repository.replace(updated_aggregate)

    def replace_aggregate(
        self,
        request_id: UUID,
        updated_aggregate: DecisionRequestAggregateInput,
    ) -> DecisionRequestAggregateInput:
        self.get_by_id(request_id)

        if updated_aggregate.request.id != request_id:
            raise InvalidAggregateUpdateError(
                request_id,
                "DecisionRequest.id must remain unchanged.",
            )

        try:
            validated = DecisionRequestAggregateInput.model_validate(
                updated_aggregate.model_dump()
            )
        except ValidationError as exc:
            raise InvalidAggregateUpdateError(request_id, exc) from exc

        report = self._validation_service.validate(validated)
        if not report.is_valid:
            raise AggregateValidationFailure(report)

        return self._repository.replace(validated)
