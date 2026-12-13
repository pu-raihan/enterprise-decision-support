from datetime import date
from uuid import uuid4

import pytest

from backend.application.application_facade import ApplicationFacade
from backend.application.approval_service import (
    ApprovalNotFoundError,
    ApprovalOutOfScopeError,
    DuplicateApprovalError,
)
from backend.application.decision_request_service import (
    AggregateValidationFailure,
    DecisionRequestApplicationError,
    DecisionRequestService,
)
from backend.application.final_decision_service import (
    DuplicateFinalHumanDecisionError,
    FinalHumanDecisionOutOfScopeError,
)
from backend.application.validation_service import (
    AggregateValidationService,
    DecisionRequestAggregateInput,
)
from backend.application.workflow_service import WorkflowNotFoundError
from backend.domain.decision import DecisionContext, DecisionRequest, StrategicAlternative
from backend.domain.human_decision import FinalHumanDecision
from backend.domain.recommendation import DecisionRecommendation
from backend.domain.workflow import (
    ApprovalRecord,
    ApprovalSnapshotEntry,
    ApprovedSnapshot,
    WorkflowExecution,
)


HASH = "a" * 64


def request() -> DecisionRequest:
    return DecisionRequest.model_validate({
        "id": uuid4(),
        "title": "Choose an investment",
        "category_id": "investment_selection",
        "status": "Draft",
        "created_by": "reviewer-001",
        "created_at_utc": "2026-12-13T12:00:00Z",
        "updated_at_utc": "2026-12-13T12:30:00Z",
        "requested_decision_type": "Investment selection",
    })


def alternative(request_id) -> StrategicAlternative:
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


def aggregate() -> DecisionRequestAggregateInput:
    decision_request = request()
    context = DecisionContext.model_validate({
        "id": uuid4(),
        "decision_request_id": decision_request.id,
        "objective": "Choose an investment",
        "scope": "Investment portfolio",
        "constraints": [],
        "decision_horizon_start": date(2027, 1, 1),
        "decision_horizon_end": date(2027, 12, 31),
        "version": 1,
        "status": "Active",
    })
    selected = alternative(decision_request.id)
    return DecisionRequestAggregateInput(
        request=decision_request,
        contexts=(context,),
        alternatives=(selected,),
    )


def approval(request_id, *, approval_id=None, workflow_id=None) -> ApprovalRecord:
    return ApprovalRecord.model_validate({
        "id": approval_id or uuid4(),
        "decision_request_id": request_id,
        "workflow_execution_id": workflow_id,
        "action": "Approve",
        "checkpoint": "FinalRecommendationReview",
        "reviewer_id": "reviewer-001",
        "reviewer_role": "DecisionReviewer",
        "timestamp_utc": "2026-12-13T13:00:00Z",
        "approved_values": ApprovedSnapshot(entries=(
            ApprovalSnapshotEntry(key="decision_outcome", value="Approved"),
        )),
        "modified_values": None,
        "comment": None,
        "target_entity_type": "DecisionRecommendation",
        "target_entity_id": uuid4(),
        "status": "Active",
        "snapshot_hash": HASH,
    })


def recommendation(request_id, workflow_id, *, recommendation_id=None) -> DecisionRecommendation:
    return DecisionRecommendation.model_validate({
        "id": recommendation_id or uuid4(),
        "decision_request_id": request_id,
        "workflow_execution_id": workflow_id,
        "recommended_alternative_id": None,
        "summary": "Select the proposed investment.",
        "rationale": "A synthetic recommendation for application testing.",
        "mcda_result_id": None,
        "risk_ids": None,
        "evidence_ids": None,
        "limitations": None,
        "status": "Prepared",
        "prepared_by": "test-agent",
        "created_at_utc": "2026-12-13T12:50:00Z",
        "recommendation_approval_id": None,
    })


def final_decision(request_id, approval_id, *, decision_id=None, recommendation_id=None, alternative_id=None) -> FinalHumanDecision:
    return FinalHumanDecision.model_validate({
        "id": decision_id or uuid4(),
        "decision_request_id": request_id,
        "recommendation_id": recommendation_id,
        "selected_alternative_id": alternative_id,
        "decision_outcome": "Approved",
        "reviewer_id": "decision-maker-001",
        "reviewer_role": "DecisionMaker",
        "approval_record_id": approval_id,
        "rationale": "Approved by a synthetic human reviewer.",
        "conditions": None,
        "decided_at_utc": "2026-12-13T13:30:00Z",
        "status": "Final",
    })


def test_application_facade_request_workflow_and_approval_lifecycle() -> None:
    facade = ApplicationFacade()
    initial = aggregate()

    created = facade.create_request(initial)
    retrieved = facade.get_request(initial.request.id)
    workflow = facade.start_workflow(initial.request.id)
    approval_record = approval(initial.request.id, workflow_id=workflow.id)

    stored_approval = facade.record_approval(initial.request.id, approval_record)

    assert created.request.id == initial.request.id
    assert retrieved.request.id == initial.request.id
    assert workflow.decision_request_id == initial.request.id
    assert facade.get_workflows(initial.request.id)[0].id == workflow.id
    assert facade.get_approval(initial.request.id, stored_approval.id).id == stored_approval.id


def test_record_approval_rejects_wrong_request_scope() -> None:
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)

    foreign = approval(uuid4())

    with pytest.raises(ApprovalOutOfScopeError):
        facade.record_approval(initial.request.id, foreign)


def test_record_approval_rejects_unknown_workflow_and_duplicate() -> None:
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)

    unknown_workflow = approval(initial.request.id, workflow_id=uuid4())
    with pytest.raises(ApprovalOutOfScopeError):
        facade.record_approval(initial.request.id, unknown_workflow)

    workflow = facade.start_workflow(initial.request.id)
    first = approval(initial.request.id, workflow_id=workflow.id)
    facade.record_approval(initial.request.id, first)

    with pytest.raises(DuplicateApprovalError):
        facade.record_approval(initial.request.id, first)


def test_failed_approval_update_preserves_aggregate() -> None:
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)
    before = facade.get_request(initial.request.id).model_dump()

    with pytest.raises(ApprovalOutOfScopeError):
        facade.record_approval(initial.request.id, approval(uuid4()))

    assert facade.get_request(initial.request.id).model_dump() == before


def test_application_facade_records_and_retrieves_final_decision() -> None:
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)
    workflow = facade.start_workflow(initial.request.id)
    recommendation_record = recommendation(initial.request.id, workflow.id)

    decision_request_service = facade.decision_requests
    stored = decision_request_service.get_by_id(initial.request.id)
    aggregate_data = stored.model_dump()
    aggregate_data["recommendations"] = (recommendation_record,)
    updated = DecisionRequestAggregateInput.model_validate(aggregate_data)
    decision_request_service.replace_aggregate(initial.request.id, updated)

    approval_record = approval(initial.request.id, workflow_id=workflow.id)
    facade.record_approval(initial.request.id, approval_record)
    decision = final_decision(
        initial.request.id,
        approval_record.id,
        recommendation_id=recommendation_record.id,
        alternative_id=initial.alternatives[0].id,
    )

    stored_decision = facade.record_final_decision(initial.request.id, decision)

    assert facade.get_final_decision(initial.request.id, stored_decision.id).id == stored_decision.id


def test_final_decision_rejects_invalid_references_and_duplicate() -> None:
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)
    workflow = facade.start_workflow(initial.request.id)
    approval_record = approval(initial.request.id, workflow_id=workflow.id)
    facade.record_approval(initial.request.id, approval_record)

    invalid_recommendation = final_decision(
        initial.request.id,
        approval_record.id,
        recommendation_id=uuid4(),
    )
    with pytest.raises(FinalHumanDecisionOutOfScopeError):
        facade.record_final_decision(initial.request.id, invalid_recommendation)

    valid = final_decision(initial.request.id, approval_record.id)
    facade.record_final_decision(initial.request.id, valid)

    with pytest.raises(DuplicateFinalHumanDecisionError):
        facade.record_final_decision(initial.request.id, valid)


def test_current_aggregate_is_validated_and_cross_request_workflow_is_rejected() -> None:
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)
    workflow = facade.start_workflow(initial.request.id)

    current, report = facade.get_current_aggregate(initial.request.id)

    assert report.is_valid is True
    assert current.request.id == initial.request.id
    with pytest.raises(WorkflowNotFoundError):
        facade.workflows.get_workflow(uuid4(), workflow.id)


def test_application_exports_m2_services() -> None:
    from backend.application import (
        ApplicationFacade,
        ApprovalService,
        FinalHumanDecisionService,
        InvalidAggregateUpdateError,
    )

    assert ApplicationFacade is not None
    assert ApprovalService is not None
    assert FinalHumanDecisionService is not None
    assert InvalidAggregateUpdateError is not None


def test_default_facade_services_share_one_request_service() -> None:
    facade = ApplicationFacade()

    assert facade.workflows.decision_request_service is facade.decision_requests
    assert facade.approvals.decision_request_service is facade.decision_requests
    assert facade.final_decisions.decision_request_service is facade.decision_requests


def test_facade_accepts_custom_request_service() -> None:
    request_service = DecisionRequestService()
    facade = ApplicationFacade(decision_request_service=request_service)

    assert facade.decision_requests is request_service
    assert facade.validation_service is request_service.validation_service


def test_facade_accepts_consistent_custom_supporting_services() -> None:
    request_service = DecisionRequestService()
    from backend.application.workflow_service import DecisionWorkflowService
    from backend.application.approval_service import ApprovalService
    from backend.application.final_decision_service import FinalHumanDecisionService

    workflow_service = DecisionWorkflowService(request_service)
    approval_service = ApprovalService(request_service)
    final_decision_service = FinalHumanDecisionService(request_service)

    facade = ApplicationFacade(
        decision_request_service=request_service,
        workflow_service=workflow_service,
        approval_service=approval_service,
        final_decision_service=final_decision_service,
    )

    assert facade.workflows is workflow_service
    assert facade.approvals is approval_service
    assert facade.final_decisions is final_decision_service


def test_facade_rejects_inconsistent_custom_supporting_service() -> None:
    from backend.application.application_facade import InconsistentApplicationDependenciesError
    from backend.application.workflow_service import DecisionWorkflowService

    first = DecisionRequestService()
    second = DecisionRequestService()

    with pytest.raises(InconsistentApplicationDependenciesError):
        ApplicationFacade(
            decision_request_service=first,
            workflow_service=DecisionWorkflowService(second),
        )


def test_facade_rejects_inconsistent_custom_validation_service() -> None:
    from backend.application.application_facade import InconsistentApplicationDependenciesError

    request_service = DecisionRequestService()

    with pytest.raises(InconsistentApplicationDependenciesError):
        ApplicationFacade(
            decision_request_service=request_service,
            validation_service=AggregateValidationService(),
        )


def test_get_current_aggregate_uses_request_service_validation_service() -> None:
    class CountingValidation(AggregateValidationService):
        def __init__(self) -> None:
            self.calls = 0

        def validate(self, aggregate):
            self.calls += 1
            return super().validate(aggregate)

    validation = CountingValidation()
    request_service = DecisionRequestService(validation_service=validation)
    facade = ApplicationFacade(decision_request_service=request_service)
    initial = aggregate()
    facade.create_request(initial)

    _, report = facade.get_current_aggregate(initial.request.id)

    assert report.is_valid is True
    assert validation.calls >= 2


def test_facade_specific_workflow_and_list_operations() -> None:
    facade = ApplicationFacade()
    initial = aggregate()
    facade.create_request(initial)
    workflow = facade.start_workflow(initial.request.id)

    assert facade.get_workflow(initial.request.id, workflow.id).id == workflow.id

    approval_record = approval(initial.request.id, workflow_id=workflow.id)
    facade.record_approval(initial.request.id, approval_record)
    assert tuple(item.id for item in facade.list_approvals(initial.request.id)) == (
        approval_record.id,
    )

    decision = final_decision(initial.request.id, approval_record.id)
    stored_decision = facade.record_final_decision(initial.request.id, decision)
    assert tuple(item.id for item in facade.list_final_decisions(initial.request.id)) == (
        stored_decision.id,
    )


def test_facade_missing_request_and_missing_record_behaviour() -> None:
    from backend.application.decision_request_service import DecisionRequestNotFoundError
    from backend.application.final_decision_service import FinalHumanDecisionNotFoundError

    facade = ApplicationFacade()
    missing_request_id = uuid4()

    with pytest.raises(DecisionRequestNotFoundError):
        facade.list_approvals(missing_request_id)
    with pytest.raises(DecisionRequestNotFoundError):
        facade.list_final_decisions(missing_request_id)
    with pytest.raises(WorkflowNotFoundError):
        facade.get_workflow(missing_request_id, uuid4())

    initial = aggregate()
    facade.create_request(initial)
    with pytest.raises(ApprovalNotFoundError):
        facade.get_approval(initial.request.id, uuid4())
    with pytest.raises(FinalHumanDecisionNotFoundError):
        facade.get_final_decision(initial.request.id, uuid4())


def test_failed_aggregate_replacement_preserves_stored_state() -> None:
    class RejectReplacementValidation(AggregateValidationService):
        def validate(self, aggregate):
            from backend.integration.validation import IntegrationValidationIssue, IntegrationValidationReport
            issue = IntegrationValidationIssue(
                relationship="TestRelationship",
                explanation="Reject replacement.",
            )
            return IntegrationValidationReport(issues=(issue,))

    request_service = DecisionRequestService()
    initial = aggregate()
    request_service.create(initial)
    before = request_service.get_by_id(initial.request.id).model_dump()

    rejecting_service = DecisionRequestService(
        repository=request_service.repository,
        validation_service=RejectReplacementValidation(),
    )
    updated = rejecting_service.get_by_id(initial.request.id)

    with pytest.raises(AggregateValidationFailure):
        rejecting_service.replace_aggregate(initial.request.id, updated)

    assert request_service.get_by_id(initial.request.id).model_dump() == before


def test_inconsistent_dependencies_error_is_application_error() -> None:
    from backend.application.application_facade import InconsistentApplicationDependenciesError

    error = InconsistentApplicationDependenciesError("inconsistent test dependencies")

    assert isinstance(error, DecisionRequestApplicationError)
    assert str(error) == "inconsistent test dependencies"
