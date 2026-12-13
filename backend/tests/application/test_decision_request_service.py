from datetime import date, datetime, timezone
from uuid import uuid4

import pytest

from backend.application.decision_request_service import (
    AggregateValidationFailure,
    DecisionRequestNotFoundError,
    DecisionRequestService,
    DuplicateDecisionRequestError,
    InMemoryDecisionRequestRepository,
    InvalidDecisionRequestStatusError,
)
from backend.application.validation_service import (
    AggregateValidationService,
    DecisionRequestAggregateInput,
)
from backend.domain.common import DecisionStatus
from backend.domain.decision import DecisionContext, DecisionRequest, StrategicAlternative
from backend.integration.validation import IntegrationValidationIssue, IntegrationValidationReport


def decision_request(*, status: DecisionStatus = DecisionStatus.DRAFT) -> DecisionRequest:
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


def context(request_id: object, *, status: str = "Active") -> DecisionContext:
    return DecisionContext.model_validate({
        "id": uuid4(),
        "decision_request_id": request_id,
        "objective": "Choose an investment",
        "scope": "Investment portfolio",
        "constraints": [],
        "stakeholders": None,
        "decision_horizon_start": date(2027, 1, 1),
        "decision_horizon_end": date(2027, 12, 31),
        "version": 1,
        "status": status,
    })


def alternative(request_id: object) -> StrategicAlternative:
    return StrategicAlternative.model_validate({
        "id": uuid4(),
        "decision_request_id": request_id,
        "name": "Alternative A",
        "description": "First investment option.",
        "status": "Proposed",
        "source_type": "HumanProposed",
        "source_execution_id": None,
        "created_at_utc": "2026-12-13T12:00:00Z",
    })


def valid_aggregate() -> DecisionRequestAggregateInput:
    request = decision_request()
    return DecisionRequestAggregateInput(
        request=request,
        contexts=(context(request.id),),
        alternatives=(alternative(request.id),),
    )


class RejectFirstThenValidValidation:
    def __init__(self) -> None:
        self.calls = 0

    def validate(self, aggregate: DecisionRequestAggregateInput) -> IntegrationValidationReport:
        self.calls += 1
        if self.calls == 1:
            issue = IntegrationValidationIssue(
                relationship="TestRelationship",
                explanation="Rejected before repository storage.",
            )
            return IntegrationValidationReport(issues=(issue,))
        return IntegrationValidationReport()


class RejectUpdateValidation:
    def __init__(self) -> None:
        self.calls = 0

    def validate(self, aggregate: DecisionRequestAggregateInput) -> IntegrationValidationReport:
        self.calls += 1
        if self.calls == 2:
            issue = IntegrationValidationIssue(
                relationship="TestRelationship",
                explanation="The proposed status update creates an invalid aggregate.",
            )
            return IntegrationValidationReport(issues=(issue,))
        return IntegrationValidationReport()


def test_create_and_retrieve_valid_aggregate() -> None:
    service = DecisionRequestService()
    aggregate = valid_aggregate()

    created = service.create(aggregate)
    retrieved = service.get_by_id(aggregate.request.id)

    assert retrieved == created


def test_create_rejects_invalid_aggregate_and_preserves_report() -> None:
    service = DecisionRequestService()
    aggregate = valid_aggregate()
    invalid = aggregate.model_copy(update={"contexts": ()})

    with pytest.raises(AggregateValidationFailure) as exc_info:
        service.create(invalid)

    assert exc_info.value.report.is_valid is False
    assert len(exc_info.value.report.issues) > 0


def test_create_rejects_duplicate_request_id() -> None:
    service = DecisionRequestService()
    aggregate = valid_aggregate()
    service.create(aggregate)

    duplicate = aggregate.model_copy(deep=True)

    with pytest.raises(DuplicateDecisionRequestError) as exc_info:
        service.create(duplicate)

    assert exc_info.value.request_id == aggregate.request.id


def test_failed_create_does_not_modify_repository_state() -> None:
    repository = InMemoryDecisionRequestRepository()
    validation = RejectFirstThenValidValidation()
    service = DecisionRequestService(repository=repository, validation_service=validation)
    aggregate = valid_aggregate()

    with pytest.raises(AggregateValidationFailure):
        service.create(aggregate)

    assert repository.get(aggregate.request.id) is None


def test_retrieve_unknown_id_raises_not_found() -> None:
    service = DecisionRequestService()
    request_id = uuid4()

    with pytest.raises(DecisionRequestNotFoundError) as exc_info:
        service.get_by_id(request_id)

    assert exc_info.value.request_id == request_id


def test_retrieval_does_not_expose_mutable_internal_state() -> None:
    service = DecisionRequestService()
    aggregate = valid_aggregate()
    service.create(aggregate)

    first = service.get_by_id(aggregate.request.id)
    first.request.title = "Caller mutation"
    first.contexts[0].objective = "Caller mutation"

    second = service.get_by_id(aggregate.request.id)

    assert second.request.title == "Choose an investment"
    assert second.contexts[0].objective == "Choose an investment"


def test_update_status_supports_all_domain_status_values() -> None:
    service = DecisionRequestService()
    aggregate = valid_aggregate()
    service.create(aggregate)

    updated = service.update_status(aggregate.request.id, DecisionStatus.ACTIVE)

    assert updated.request.status == DecisionStatus.ACTIVE
    assert service.get_by_id(aggregate.request.id).request.status == DecisionStatus.ACTIVE


def test_update_status_accepts_domain_status_string() -> None:
    service = DecisionRequestService()
    aggregate = valid_aggregate()
    service.create(aggregate)

    updated = service.update_status(aggregate.request.id, "Completed")

    assert updated.request.status == DecisionStatus.COMPLETED


def test_update_status_rejects_unknown_status() -> None:
    service = DecisionRequestService()
    aggregate = valid_aggregate()
    service.create(aggregate)

    with pytest.raises(InvalidDecisionRequestStatusError) as exc_info:
        service.update_status(aggregate.request.id, "Unknown")

    assert exc_info.value.new_status == "Unknown"


def test_failed_status_update_preserves_original_aggregate() -> None:
    repository = InMemoryDecisionRequestRepository()
    validation = RejectUpdateValidation()
    service = DecisionRequestService(repository=repository, validation_service=validation)
    aggregate = valid_aggregate()
    service.create(aggregate)

    with pytest.raises(AggregateValidationFailure):
        service.update_status(aggregate.request.id, DecisionStatus.ACTIVE)

    preserved = service.get_by_id(aggregate.request.id)
    assert preserved.request.status == DecisionStatus.DRAFT


def test_status_update_validates_before_replacement() -> None:
    repository = InMemoryDecisionRequestRepository()
    validation = RejectUpdateValidation()
    service = DecisionRequestService(repository=repository, validation_service=validation)
    aggregate = valid_aggregate()
    service.create(aggregate)

    with pytest.raises(AggregateValidationFailure) as exc_info:
        service.update_status(aggregate.request.id, DecisionStatus.CANCELLED)

    assert exc_info.value.report.issues[0].relationship == "TestRelationship"
    assert service.get_by_id(aggregate.request.id).request.status == DecisionStatus.DRAFT


def test_service_and_repository_are_separate() -> None:
    repository = InMemoryDecisionRequestRepository()
    service = DecisionRequestService(repository=repository)

    aggregate = valid_aggregate()
    service.create(aggregate)

    assert repository.get(aggregate.request.id) is not None


def test_create_does_not_mutate_input() -> None:
    service = DecisionRequestService()
    aggregate = valid_aggregate()
    dump = aggregate.model_dump()

    service.create(aggregate)

    assert aggregate.model_dump() == dump


def test_repeated_operations_are_deterministic() -> None:
    service = DecisionRequestService()
    aggregate = valid_aggregate()

    created = service.create(aggregate)
    first = service.get_by_id(aggregate.request.id)
    second = service.get_by_id(aggregate.request.id)

    assert created == first == second


def test_independent_service_instances_have_independent_repository_state() -> None:
    first_service = DecisionRequestService()
    second_service = DecisionRequestService()
    aggregate = valid_aggregate()

    first_service.create(aggregate)

    with pytest.raises(DecisionRequestNotFoundError):
        second_service.get_by_id(aggregate.request.id)


class FalseyRepository(InMemoryDecisionRequestRepository):
    def __bool__(self) -> bool:
        return False


class FalseyValidationService(AggregateValidationService):
    def __bool__(self) -> bool:
        return False


def test_explicit_falsey_repository_is_retained() -> None:
    repository = FalseyRepository()
    service = DecisionRequestService(repository=repository)
    aggregate = valid_aggregate()

    service.create(aggregate)

    assert repository.get(aggregate.request.id) is not None


def test_explicit_falsey_validation_service_is_retained() -> None:
    validation = FalseyValidationService()
    service = DecisionRequestService(validation_service=validation)
    aggregate = valid_aggregate()

    created = service.create(aggregate)

    assert created.request.id == aggregate.request.id


def test_status_update_preserves_created_timestamp_and_updates_modified_timestamp() -> None:
    service = DecisionRequestService()
    aggregate = valid_aggregate()
    service.create(aggregate)
    created_at = aggregate.request.created_at_utc
    original_updated_at = aggregate.request.updated_at_utc

    updated = service.update_status(aggregate.request.id, DecisionStatus.ACTIVE)

    assert updated.request.created_at_utc == created_at
    assert updated.request.updated_at_utc > original_updated_at
    assert isinstance(updated.request.updated_at_utc, datetime)
    assert updated.request.updated_at_utc.tzinfo == timezone.utc


def test_failed_status_update_does_not_modify_stored_timestamp() -> None:
    repository = InMemoryDecisionRequestRepository()
    validation = RejectUpdateValidation()
    service = DecisionRequestService(repository=repository, validation_service=validation)
    aggregate = valid_aggregate()
    service.create(aggregate)
    original_dump = service.get_by_id(aggregate.request.id).model_dump()

    with pytest.raises(AggregateValidationFailure):
        service.update_status(aggregate.request.id, DecisionStatus.ACTIVE)

    preserved = service.get_by_id(aggregate.request.id)
    assert preserved.model_dump() == original_dump
    assert preserved.request.updated_at_utc == aggregate.request.updated_at_utc
