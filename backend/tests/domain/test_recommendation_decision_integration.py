from datetime import date
from uuid import uuid4

import pytest

from backend.domain.common import DataQualityAssessment
from backend.domain.decision import DecisionRequest, RiskRecord, StrategicAlternative
from backend.domain.evidence import EvidenceRecord
from backend.domain.human_decision import FinalHumanDecision
from backend.domain.mcda import ApprovedMCDA, MCDAResult
from backend.domain.recommendation import DecisionRecommendation
from backend.domain.workflow import ApprovalRecord, WorkflowExecution
from backend.integration.recommendation_decision import (
    FINAL_ALTERNATIVE,
    FINAL_APPROVAL,
    FINAL_RECOMMENDATION,
    RECOMMENDATION_ALTERNATIVE,
    RECOMMENDATION_APPROVAL,
    RECOMMENDATION_EVIDENCE,
    RECOMMENDATION_MCDA_RESULT,
    RECOMMENDATION_RISK,
    RECOMMENDATION_WORKFLOW,
    REQUEST_FINAL_DECISION,
    REQUEST_RECOMMENDATION,
    RESULT_APPROVED,
    validate_recommendation_decision,
)


HASH_A = "a" * 64


def decision_request() -> DecisionRequest:
    return DecisionRequest.model_validate({
        "id": uuid4(),
        "title": "Expand into a target market",
        "category_id": "market_expansion",
        "status": "Draft",
        "created_by": "reviewer-001",
        "created_at_utc": "2026-12-11T12:00:00Z",
        "updated_at_utc": "2026-12-11T12:30:00Z",
        "requested_decision_type": "Market expansion recommendation",
    })


def alternative(request_id, *, alternative_id=None) -> StrategicAlternative:
    return StrategicAlternative.model_validate({
        "id": alternative_id or uuid4(),
        "decision_request_id": request_id,
        "name": "Partner entry",
        "description": "Enter through an authorised local partner.",
        "status": "Proposed",
        "source_type": "HumanProposed",
        "source_execution_id": None,
        "created_at_utc": "2026-12-11T12:10:00Z",
    })


def workflow(request_id, *, workflow_id=None) -> WorkflowExecution:
    return WorkflowExecution.model_validate({
        "id": workflow_id or uuid4(),
        "decision_request_id": request_id,
        "workflow_version": "1.0.0",
        "status": "Running",
        "started_at_utc": "2026-12-11T12:00:00Z",
        "completed_at_utc": None,
        "current_stage": "Recommendation",
        "stopping_reason": None,
        "error_summary": None,
        "created_at_utc": "2026-12-11T11:59:00Z",
    })


def evidence(request_id, *, evidence_id=None) -> EvidenceRecord:
    return EvidenceRecord.model_validate({
        "id": evidence_id or uuid4(),
        "decision_request_id": request_id,
        "evidence_type": "RetrievedFact",
        "source_type": "authorised_erp",
        "source_reference": "ERP/SALES/2026-Q3",
        "source_name": "Enterprise Sales ERP",
        "source_owner": "Enterprise Data Team",
        "is_authorised": True,
        "authorisation_reference": "governance://approval/evidence-001",
        "content_hash": HASH_A,
        "observed_at_utc": "2026-12-11T10:00:00Z",
        "retrieved_at_utc": "2026-12-11T10:05:00Z",
        "reporting_period_start": date(2026, 7, 1),
        "reporting_period_end": date(2026, 9, 30),
        "payload": {"market_size": 125000, "currency": "EUR"},
        "data_quality": DataQualityAssessment(
            assessed_dimensions=frozenset(),
            assessment_basis="No formal scoring scale is defined.",
        ),
        "confidence": "Medium",
        "sensitivity": "Internal",
        "created_by": "reviewer-001",
        "created_at_utc": "2026-12-11T10:10:00Z",
        "supersedes_id": None,
        "status": "Current",
    })


def risk(request_id, *, risk_id=None) -> RiskRecord:
    return RiskRecord.model_validate({
        "id": risk_id or uuid4(),
        "decision_request_id": request_id,
        "title": "Regulatory delay",
        "description": "Market approval may be delayed.",
        "category": "Regulatory",
        "probability_state": "Assessed",
        "impact_state": "Assessed",
        "probability_assessment": "Medium",
        "impact_assessment": "High",
        "confidence": "Medium",
        "assessment_basis": "Regulatory documentation and preliminary review.",
        "status": "Assessed",
        "created_by": "risk-agent-01",
        "created_at_utc": "2026-12-11T12:00:00Z",
    })


def mcda_result(*, result_id=None, approved_mcda_id=None) -> MCDAResult:
    return MCDAResult.model_validate({
        "id": result_id or uuid4(),
        "approved_mcda_id": approved_mcda_id or uuid4(),
        "engine_version": "1.0.0",
        "calculation_method": "WeightedSum",
        "calculation_version": "1.0.0",
        "calculation_timestamp_utc": "2026-12-11T12:50:00Z",
        "input_hash": HASH_A,
        "status": "Calculated",
        "ranking_status": "Complete",
        "alternative_ranking": ({
            "alternative_id": uuid4(), "weighted_score": "0.8", "rank": 1, "status": "Valid",
        },),
    })


def approval(request_id, *, approval_id=None, checkpoint="FinalRecommendationReview", target_type="AnyControlledType") -> ApprovalRecord:
    return ApprovalRecord.model_validate({
        "id": approval_id or uuid4(),
        "decision_request_id": request_id,
        "workflow_execution_id": None,
        "action": "Reject",
        "checkpoint": checkpoint,
        "reviewer_id": "reviewer-001",
        "reviewer_role": "DecisionReviewer",
        "timestamp_utc": "2026-12-11T12:30:00Z",
        "approved_values": None,
        "modified_values": None,
        "comment": None,
        "target_entity_type": target_type,
        "target_entity_id": uuid4(),
        "status": "Active",
        "snapshot_hash": HASH_A,
    })


def recommendation(
    request_id,
    workflow_id,
    *,
    recommendation_id=None,
    alternative_id=None,
    mcda_result_id=None,
    risk_ids=None,
    evidence_ids=None,
    approval_id=None,
    status="Prepared",
) -> DecisionRecommendation:
    return DecisionRecommendation.model_validate({
        "id": recommendation_id or uuid4(),
        "decision_request_id": request_id,
        "workflow_execution_id": workflow_id,
        "recommended_alternative_id": alternative_id,
        "summary": "Enter through a partner.",
        "rationale": "Highest ranked alternative.",
        "mcda_result_id": mcda_result_id,
        "risk_ids": risk_ids,
        "evidence_ids": evidence_ids,
        "status": status,
        "prepared_by": "recommendation-agent-01",
        "created_at_utc": "2026-12-11T12:45:00Z",
        "recommendation_approval_id": approval_id,
    })


def final_decision(
    request_id,
    approval_id,
    *,
    decision_id=None,
    recommendation_id=None,
    alternative_id=None,
    outcome="Approved",
) -> FinalHumanDecision:
    return FinalHumanDecision.model_validate({
        "id": decision_id or uuid4(),
        "decision_request_id": request_id,
        "recommendation_id": recommendation_id,
        "selected_alternative_id": alternative_id,
        "decision_outcome": outcome,
        "reviewer_id": "decision-maker-001",
        "reviewer_role": "DecisionMaker",
        "approval_record_id": approval_id,
        "rationale": "Reviewed and decided.",
        "decided_at_utc": "2026-12-11T13:00:00Z",
        "status": "Final",
    })


def run(
    request,
    *,
    alternatives=(),
    workflows=(),
    evidence_records=(),
    risks=(),
    mcda_results=(),
    approved_mcdas=(),
    approvals=(),
    recommendations=(),
    final_decisions=(),
):
    return validate_recommendation_decision(
        request,
        alternatives,
        workflows,
        evidence_records,
        risks,
        mcda_results,
        approved_mcdas,
        approvals,
        recommendations,
        final_decisions,
    )


def complete_graph():
    request = decision_request()
    selected = alternative(request.id)
    workflow_record = workflow(request.id)
    evidence_record = evidence(request.id)
    risk_record = risk(request.id)
    approved_record = approved_mcda(request.id, (selected.id,),)
    result_record = mcda_result(approved_mcda_id=approved_record.id)
    recommendation_approval = approval(request.id)
    decision_approval = approval(request.id, checkpoint="MCDAApproval")
    recommendation_record = recommendation(
        request.id,
        workflow_record.id,
        alternative_id=selected.id,
        mcda_result_id=result_record.id,
        risk_ids=(risk_record.id,),
        evidence_ids=(evidence_record.id,),
        approval_id=recommendation_approval.id,
        status="ApprovedAsRecommendation",
    )
    decision = final_decision(
        request.id,
        decision_approval.id,
        recommendation_id=recommendation_record.id,
        alternative_id=selected.id,
    )
    return {
        "request": request,
        "alternatives": (selected,),
        "workflows": (workflow_record,),
        "evidence_records": (evidence_record,),
        "risks": (risk_record,),
        "mcda_results": (result_record,),
        "approvals": (recommendation_approval, decision_approval),
        "recommendations": (recommendation_record,),
        "final_decisions": (decision,),
        "approved_mcdas": (approved_record,),
    }


def relationships(report) -> list[str]:
    return [issue.relationship for issue in report.issues]


# --- Valid graphs ------------------------------------------------------------


def test_complete_graph_is_valid() -> None:
    assert run(**complete_graph()).is_valid is True


def test_empty_collections_are_valid() -> None:
    assert run(decision_request()).is_valid is True


def test_recommendation_with_only_required_references_is_valid() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    record = recommendation(request.id, workflow_record.id)
    assert run(request, workflows=(workflow_record,), recommendations=(record,)).is_valid is True


def test_empty_optional_reference_tuples_are_valid() -> None:
    request = decision_request()
    workflow_record = workflow(request.id)
    record = recommendation(request.id, workflow_record.id, risk_ids=(), evidence_ids=())
    assert run(request, workflows=(workflow_record,), recommendations=(record,)).is_valid is True


def test_recommendation_without_final_decision_is_valid_even_when_approved() -> None:
    graph = complete_graph()
    graph["final_decisions"] = ()
    assert run(**graph).is_valid is True


def test_final_decision_without_recommendation_or_selected_alternative_is_valid() -> None:
    request = decision_request()
    decision_approval = approval(request.id)
    decision = final_decision(request.id, decision_approval.id, outcome="Deferred")
    assert run(request, approvals=(decision_approval,), final_decisions=(decision,)).is_valid is True


def test_final_decision_may_differ_from_recommendation_without_inference() -> None:
    graph = complete_graph()
    request = graph["request"]
    other = alternative(request.id)
    approval_record = approval(request.id)
    decision = final_decision(
        request.id,
        approval_record.id,
        recommendation_id=graph["recommendations"][0].id,
        alternative_id=other.id,
        outcome="Rejected",
    )
    graph.update(
        alternatives=graph["alternatives"] + (other,),
        approvals=graph["approvals"] + (approval_record,),
        final_decisions=(decision,),
    )
    assert run(**graph).is_valid is True


def test_approval_checkpoint_and_target_type_are_not_prescribed() -> None:
    graph = complete_graph()
    request = graph["request"]
    odd_approvals = (
        approval(request.id, checkpoint="Uncertainty", target_type="Unrelated"),
        approval(request.id, checkpoint="RiskReview", target_type="DecisionRecommendation"),
    )
    recommendation_record = recommendation(
        request.id, graph["workflows"][0].id, approval_id=odd_approvals[0].id,
    )
    decision = final_decision(request.id, odd_approvals[1].id, recommendation_id=recommendation_record.id)
    graph.update(
        approvals=odd_approvals,
        recommendations=(recommendation_record,),
        final_decisions=(decision,),
    )
    assert run(**graph).is_valid is True


def test_outcome_and_selected_alternative_combination_is_not_inferred() -> None:
    graph = complete_graph()
    request = graph["request"]
    selected = graph["alternatives"][0]
    decision_approval = graph["approvals"][1]
    decisions = tuple(
        final_decision(request.id, decision_approval.id, alternative_id=selected.id, outcome=outcome)
        for outcome in ("Rejected", "Deferred", "Escalated")
    ) + (final_decision(request.id, decision_approval.id, outcome="Approved"),)
    graph["final_decisions"] = decisions
    assert run(**graph).is_valid is True


# --- Recommendation ownership and duplicates -----------------------------------


def test_recommendation_ownership_mismatch() -> None:
    graph = complete_graph()
    foreign = recommendation(uuid4(), graph["workflows"][0].id)
    graph["recommendations"] = graph["recommendations"] + (foreign,)
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == REQUEST_RECOMMENDATION
    assert issue.source_entity_type == "DecisionRequest"
    assert issue.source_entity_id == graph["request"].id
    assert issue.target_entity_type == "DecisionRecommendation"
    assert issue.target_entity_id == foreign.id
    assert issue.explanation == "The decision recommendation references a different decision request."


def test_multiple_ownership_mismatches_keep_input_order() -> None:
    graph = complete_graph()
    first = recommendation(uuid4(), graph["workflows"][0].id)
    second = recommendation(uuid4(), graph["workflows"][0].id)
    graph["recommendations"] = (first, graph["recommendations"][0], second)
    graph["final_decisions"] = ()
    report = run(**graph)
    assert [issue.target_entity_id for issue in report.issues] == [first.id, second.id]


def test_duplicate_recommendation_ids_are_reported_once_in_first_occurrence_order() -> None:
    graph = complete_graph()
    request = graph["request"]
    workflow_id = graph["workflows"][0].id
    first_id, second_id = uuid4(), uuid4()
    records = tuple(
        recommendation(request.id, workflow_id, recommendation_id=item_id)
        for item_id in (second_id, first_id, second_id, first_id, second_id)
    )
    graph.update(recommendations=records, final_decisions=())
    report = run(**graph)

    assert [issue.target_entity_id for issue in report.issues] == [second_id, first_id]
    for issue in report.issues:
        assert issue.relationship == REQUEST_RECOMMENDATION
        assert issue.source_entity_id == request.id
        assert issue.explanation == "Multiple supplied decision recommendations use the same recommendation ID."


def test_duplicate_recommendation_lookup_uses_first_occurrence() -> None:
    graph = complete_graph()
    existing = graph["recommendations"][0]
    foreign_duplicate = recommendation(uuid4(), graph["workflows"][0].id, recommendation_id=existing.id)

    graph["recommendations"] = (existing, foreign_duplicate)
    in_scope_first = run(**graph)
    assert relationships(in_scope_first) == [REQUEST_RECOMMENDATION, REQUEST_RECOMMENDATION]

    graph["recommendations"] = (foreign_duplicate, existing)
    foreign_first = run(**graph)
    assert FINAL_RECOMMENDATION in relationships(foreign_first)


# --- Recommendation references -------------------------------------------------


def test_recommendation_references_missing_workflow() -> None:
    graph = complete_graph()
    missing_workflow_id = uuid4()
    record = recommendation(graph["request"].id, missing_workflow_id)
    graph.update(recommendations=(record,), final_decisions=())
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == RECOMMENDATION_WORKFLOW
    assert issue.source_entity_type == "DecisionRecommendation"
    assert issue.source_entity_id == record.id
    assert issue.target_entity_type == "WorkflowExecution"
    assert issue.target_entity_id == missing_workflow_id
    assert issue.explanation == (
        "The decision recommendation references a workflow execution absent from the supplied workflow collection."
    )


def test_recommendation_workflow_outside_request_scope() -> None:
    graph = complete_graph()
    foreign_workflow = workflow(uuid4())
    record = recommendation(graph["request"].id, foreign_workflow.id)
    graph.update(
        workflows=graph["workflows"] + (foreign_workflow,),
        recommendations=(record,),
        final_decisions=(),
    )
    report = run(**graph)

    assert len(report.issues) == 1
    assert report.issues[0].relationship == RECOMMENDATION_WORKFLOW
    assert report.issues[0].target_entity_id == foreign_workflow.id
    assert report.issues[0].explanation == (
        "The decision recommendation references a workflow execution outside the supplied request's workflow scope."
    )


def test_recommendation_alternative_unresolved_and_outside_scope() -> None:
    graph = complete_graph()
    request = graph["request"]
    workflow_id = graph["workflows"][0].id
    foreign_alternative = alternative(uuid4())
    missing_alternative_id = uuid4()
    missing = recommendation(request.id, workflow_id, alternative_id=missing_alternative_id)
    foreign = recommendation(request.id, workflow_id, alternative_id=foreign_alternative.id)
    graph.update(
        alternatives=graph["alternatives"] + (foreign_alternative,),
        recommendations=(missing, foreign),
        final_decisions=(),
    )
    report = run(**graph)

    assert relationships(report) == [RECOMMENDATION_ALTERNATIVE, RECOMMENDATION_ALTERNATIVE]
    first, second = report.issues
    assert first.source_entity_type == "DecisionRecommendation"
    assert first.source_entity_id == missing.id
    assert first.target_entity_type == "StrategicAlternative"
    assert first.target_entity_id == missing_alternative_id
    assert first.explanation == (
        "The decision recommendation references a strategic alternative absent from the supplied alternative collection."
    )
    assert second.target_entity_id == foreign_alternative.id
    assert second.explanation == (
        "The decision recommendation references a strategic alternative outside the supplied request's scope."
    )


def test_recommendation_references_missing_mcda_result() -> None:
    graph = complete_graph()
    missing_result_id = uuid4()
    record = recommendation(graph["request"].id, graph["workflows"][0].id, mcda_result_id=missing_result_id)
    graph.update(recommendations=(record,), final_decisions=())
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == RECOMMENDATION_MCDA_RESULT
    assert issue.source_entity_type == "DecisionRecommendation"
    assert issue.source_entity_id == record.id
    assert issue.target_entity_type == "MCDAResult"
    assert issue.target_entity_id == missing_result_id
    assert issue.explanation == (
        "The decision recommendation references an MCDA result absent from the supplied MCDA result collection."
    )


def test_recommendation_without_mcda_result_does_not_require_one() -> None:
    graph = complete_graph()
    record = recommendation(graph["request"].id, graph["workflows"][0].id, mcda_result_id=None)
    graph.update(recommendations=(record,), mcda_results=(), final_decisions=())
    assert run(**graph).is_valid is True


def test_duplicate_mcda_result_ids_are_not_reported_here() -> None:
    graph = complete_graph()
    existing = graph["mcda_results"][0]
    graph["mcda_results"] = (
        existing,
        mcda_result(result_id=existing.id, approved_mcda_id=existing.approved_mcda_id),
    )
    assert run(**graph).is_valid is True


def test_recommendation_risks_unresolved_and_outside_scope_keep_tuple_order() -> None:
    graph = complete_graph()
    request = graph["request"]
    valid_risk = graph["risks"][0]
    foreign_risk = risk(uuid4())
    missing_risk_id = uuid4()
    record = recommendation(
        request.id,
        graph["workflows"][0].id,
        risk_ids=(missing_risk_id, valid_risk.id, foreign_risk.id),
    )
    graph.update(
        risks=(valid_risk, foreign_risk),
        recommendations=(record,),
        final_decisions=(),
    )
    report = run(**graph)

    assert relationships(report) == [RECOMMENDATION_RISK, RECOMMENDATION_RISK]
    missing, foreign = report.issues
    assert missing.source_entity_type == "DecisionRecommendation"
    assert missing.source_entity_id == record.id
    assert missing.target_entity_type == "RiskRecord"
    assert missing.target_entity_id == missing_risk_id
    assert missing.explanation == (
        "The decision recommendation references a risk record absent from the supplied risk collection."
    )
    assert foreign.target_entity_id == foreign_risk.id
    assert foreign.explanation == (
        "The decision recommendation references a risk record outside the supplied request's scope."
    )


def test_recommendation_evidence_unresolved_keeps_tuple_order() -> None:
    graph = complete_graph()
    valid_evidence = graph["evidence_records"][0]
    first_missing, second_missing = uuid4(), uuid4()
    record = recommendation(
        graph["request"].id,
        graph["workflows"][0].id,
        evidence_ids=(first_missing, valid_evidence.id, second_missing),
    )
    graph.update(recommendations=(record,), final_decisions=())
    report = run(**graph)

    assert relationships(report) == [RECOMMENDATION_EVIDENCE, RECOMMENDATION_EVIDENCE]
    assert [issue.target_entity_id for issue in report.issues] == [first_missing, second_missing]
    assert report.issues[0].source_entity_type == "DecisionRecommendation"
    assert report.issues[0].target_entity_type == "EvidenceRecord"
    assert report.issues[0].explanation == (
        "The decision recommendation references evidence absent from the supplied evidence collection."
    )


def test_recommendation_evidence_from_other_request_is_not_restricted() -> None:
    graph = complete_graph()
    foreign_evidence = evidence(uuid4())
    record = recommendation(
        graph["request"].id, graph["workflows"][0].id, evidence_ids=(foreign_evidence.id,),
    )
    graph.update(
        evidence_records=(foreign_evidence,),
        recommendations=(record,),
        final_decisions=(),
    )
    assert run(**graph).is_valid is True


def test_recommendation_references_missing_approval() -> None:
    graph = complete_graph()
    missing_approval_id = uuid4()
    record = recommendation(graph["request"].id, graph["workflows"][0].id, approval_id=missing_approval_id)
    graph.update(recommendations=(record,), final_decisions=())
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == RECOMMENDATION_APPROVAL
    assert issue.source_entity_type == "DecisionRecommendation"
    assert issue.source_entity_id == record.id
    assert issue.target_entity_type == "ApprovalRecord"
    assert issue.target_entity_id == missing_approval_id
    assert issue.explanation == (
        "The decision recommendation references an approval record absent from the supplied approval collection."
    )


def test_recommendation_approval_outside_request_scope() -> None:
    graph = complete_graph()
    foreign_approval = approval(uuid4())
    record = recommendation(graph["request"].id, graph["workflows"][0].id, approval_id=foreign_approval.id)
    graph.update(
        approvals=graph["approvals"] + (foreign_approval,),
        recommendations=(record,),
        final_decisions=(),
    )
    report = run(**graph)

    assert len(report.issues) == 1
    assert report.issues[0].relationship == RECOMMENDATION_APPROVAL
    assert report.issues[0].explanation == (
        "The decision recommendation references an approval record outside the supplied request's scope."
    )


@pytest.mark.parametrize("status", ["ApprovedAsRecommendation", "AwaitingReview", "Draft"])
def test_recommendation_status_does_not_imply_approval_reference(status: str) -> None:
    graph = complete_graph()
    record = recommendation(graph["request"].id, graph["workflows"][0].id, status=status)
    graph.update(recommendations=(record,), final_decisions=())
    assert run(**graph).is_valid is True


def test_duplicate_workflow_lookup_uses_first_occurrence() -> None:
    graph = complete_graph()
    existing = graph["workflows"][0]
    foreign_duplicate = workflow(uuid4(), workflow_id=existing.id)
    record = graph["recommendations"][0]

    graph["workflows"] = (existing, foreign_duplicate)
    assert run(**graph).is_valid is True

    graph["workflows"] = (foreign_duplicate, existing)
    report = run(**graph)
    assert relationships(report) == [RECOMMENDATION_WORKFLOW]
    assert report.issues[0].source_entity_id == record.id


# --- Final human decision -------------------------------------------------------


def test_final_decision_ownership_mismatch() -> None:
    graph = complete_graph()
    foreign_approval = approval(uuid4())
    foreign = final_decision(uuid4(), graph["approvals"][1].id)
    graph["final_decisions"] = graph["final_decisions"] + (foreign,)
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == REQUEST_FINAL_DECISION
    assert issue.source_entity_type == "DecisionRequest"
    assert issue.source_entity_id == graph["request"].id
    assert issue.target_entity_type == "FinalHumanDecision"
    assert issue.target_entity_id == foreign.id
    assert issue.explanation == "The final human decision references a different decision request."
    assert foreign_approval.decision_request_id != graph["request"].id


def test_duplicate_final_decision_ids_are_reported_once_in_first_occurrence_order() -> None:
    graph = complete_graph()
    request = graph["request"]
    approval_id = graph["approvals"][1].id
    first_id, second_id = uuid4(), uuid4()
    records = tuple(
        final_decision(request.id, approval_id, decision_id=item_id)
        for item_id in (second_id, first_id, second_id, first_id)
    )
    graph["final_decisions"] = records
    report = run(**graph)

    assert [issue.target_entity_id for issue in report.issues] == [second_id, first_id]
    for issue in report.issues:
        assert issue.relationship == REQUEST_FINAL_DECISION
        assert issue.source_entity_id == request.id
        assert issue.explanation == "Multiple supplied final human decisions use the same decision ID."


def test_final_decision_references_missing_recommendation() -> None:
    graph = complete_graph()
    missing_recommendation_id = uuid4()
    decision = final_decision(
        graph["request"].id, graph["approvals"][1].id, recommendation_id=missing_recommendation_id,
    )
    graph["final_decisions"] = (decision,)
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == FINAL_RECOMMENDATION
    assert issue.source_entity_type == "FinalHumanDecision"
    assert issue.source_entity_id == decision.id
    assert issue.target_entity_type == "DecisionRecommendation"
    assert issue.target_entity_id == missing_recommendation_id
    assert issue.explanation == (
        "The final human decision references a recommendation absent from the supplied recommendation collection."
    )


def test_final_decision_recommendation_outside_request_scope() -> None:
    graph = complete_graph()
    foreign = recommendation(uuid4(), graph["workflows"][0].id)
    decision = final_decision(graph["request"].id, graph["approvals"][1].id, recommendation_id=foreign.id)
    graph.update(
        recommendations=graph["recommendations"] + (foreign,),
        final_decisions=(decision,),
    )
    report = run(**graph)

    assert relationships(report) == [REQUEST_RECOMMENDATION, FINAL_RECOMMENDATION]
    assert report.issues[1].target_entity_id == foreign.id
    assert report.issues[1].explanation == (
        "The final human decision references a recommendation outside the supplied request's scope."
    )


def test_final_decision_selected_alternative_unresolved_and_outside_scope() -> None:
    graph = complete_graph()
    request = graph["request"]
    approval_id = graph["approvals"][1].id
    foreign_alternative = alternative(uuid4())
    missing_alternative_id = uuid4()
    missing = final_decision(request.id, approval_id, alternative_id=missing_alternative_id)
    foreign = final_decision(request.id, approval_id, alternative_id=foreign_alternative.id)
    graph.update(
        alternatives=graph["alternatives"] + (foreign_alternative,),
        final_decisions=(missing, foreign),
    )
    report = run(**graph)

    assert relationships(report) == [FINAL_ALTERNATIVE, FINAL_ALTERNATIVE]
    first, second = report.issues
    assert first.source_entity_type == "FinalHumanDecision"
    assert first.source_entity_id == missing.id
    assert first.target_entity_type == "StrategicAlternative"
    assert first.target_entity_id == missing_alternative_id
    assert first.explanation == (
        "The final human decision references a strategic alternative absent from the supplied alternative collection."
    )
    assert second.target_entity_id == foreign_alternative.id
    assert second.explanation == (
        "The final human decision references a strategic alternative outside the supplied request's scope."
    )


def test_final_decision_references_missing_approval() -> None:
    graph = complete_graph()
    missing_approval_id = uuid4()
    decision = final_decision(graph["request"].id, missing_approval_id)
    graph["final_decisions"] = (decision,)
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == FINAL_APPROVAL
    assert issue.source_entity_type == "FinalHumanDecision"
    assert issue.source_entity_id == decision.id
    assert issue.target_entity_type == "ApprovalRecord"
    assert issue.target_entity_id == missing_approval_id
    assert issue.explanation == (
        "The final human decision references an approval record absent from the supplied approval collection."
    )


def test_final_decision_approval_outside_request_scope() -> None:
    graph = complete_graph()
    foreign_approval = approval(uuid4())
    decision = final_decision(graph["request"].id, foreign_approval.id)
    graph.update(
        approvals=graph["approvals"] + (foreign_approval,),
        final_decisions=(decision,),
    )
    report = run(**graph)

    assert len(report.issues) == 1
    assert report.issues[0].relationship == FINAL_APPROVAL
    assert report.issues[0].explanation == (
        "The final human decision references an approval record outside the supplied request's scope."
    )


def test_final_decision_may_share_approval_with_recommendation() -> None:
    graph = complete_graph()
    shared_approval = graph["approvals"][0]
    decision = final_decision(graph["request"].id, shared_approval.id)
    graph["final_decisions"] = (decision,)
    assert run(**graph).is_valid is True


def test_final_decision_issue_order_within_one_decision() -> None:
    graph = complete_graph()
    decision = final_decision(
        graph["request"].id,
        uuid4(),
        recommendation_id=uuid4(),
        alternative_id=uuid4(),
    )
    graph["final_decisions"] = (decision,)
    report = run(**graph)
    assert relationships(report) == [FINAL_RECOMMENDATION, FINAL_ALTERNATIVE, FINAL_APPROVAL]


# --- Combined behaviour ----------------------------------------------------------


def test_recommendation_issue_order_within_one_recommendation() -> None:
    graph = complete_graph()
    record = recommendation(
        graph["request"].id,
        uuid4(),
        alternative_id=uuid4(),
        mcda_result_id=uuid4(),
        risk_ids=(uuid4(),),
        evidence_ids=(uuid4(),),
        approval_id=uuid4(),
    )
    graph.update(recommendations=(record,), final_decisions=())
    report = run(**graph)
    assert relationships(report) == [
        RECOMMENDATION_WORKFLOW,
        RECOMMENDATION_ALTERNATIVE,
        RECOMMENDATION_MCDA_RESULT,
        RECOMMENDATION_RISK,
        RECOMMENDATION_EVIDENCE,
        RECOMMENDATION_APPROVAL,
    ]


def test_multiple_independent_issues_have_deterministic_section_order() -> None:
    graph = complete_graph()
    request = graph["request"]
    foreign_recommendation = recommendation(uuid4(), graph["workflows"][0].id)
    orphan_recommendation = recommendation(request.id, uuid4())
    foreign_decision = final_decision(uuid4(), graph["approvals"][1].id)
    orphan_decision = final_decision(request.id, uuid4())
    graph.update(
        recommendations=graph["recommendations"] + (foreign_recommendation, orphan_recommendation),
        final_decisions=graph["final_decisions"] + (foreign_decision, orphan_decision),
    )
    report = run(**graph)
    repeated = run(**graph)

    assert report == repeated
    assert relationships(report) == [
        REQUEST_RECOMMENDATION,
        RECOMMENDATION_WORKFLOW,
        REQUEST_FINAL_DECISION,
        FINAL_APPROVAL,
    ]


def test_validator_does_not_mutate_inputs() -> None:
    graph = complete_graph()
    request = graph.pop("request")
    request_snapshot = request.model_dump()
    snapshots = {
        key: (value, tuple(item.model_dump() for item in value))
        for key, value in graph.items()
    }

    run(request, **graph)

    assert request.model_dump() == request_snapshot
    for key, (original, dumped) in snapshots.items():
        assert graph[key] is original
        assert tuple(item.model_dump() for item in graph[key]) == dumped


def approved_mcda(request_id, alternative_ids, *, approved_id=None) -> ApprovedMCDA:
    return ApprovedMCDA.model_validate({
        "id": approved_id or uuid4(),
        "decision_request_id": request_id,
        "source_proposal_id": uuid4(),
        "revision_id": None,
        "approval_record_id": uuid4(),
        "calculation_method": "WeightedSum",
        "normalization_method": "ApprovedFixedScale0To1",
        "approved_at_utc": "2026-12-11T12:40:00Z",
        "reviewer_id": "reviewer-001",
        "reviewer_role": "DecisionReviewer",
        "input_hash": HASH_A,
        "status": "Approved",
        "alternative_ids": alternative_ids,
        "criteria": ({
            "criterion_key": "growth",
            "name": "Growth",
            "description": "Growth",
            "direction": "Maximize",
            "weight": "1.0",
            "fixed_minimum": "0",
            "fixed_maximum": "100",
            "scale_validity_status": "Valid",
        },),
    })


def test_recommendation_references_mcda_result_with_missing_approved_snapshot() -> None:
    graph = complete_graph()
    missing_approved_id = uuid4()
    result_record = mcda_result(approved_mcda_id=missing_approved_id)
    record = recommendation(
        graph["request"].id,
        graph["workflows"][0].id,
        mcda_result_id=result_record.id,
    )
    graph.update(mcda_results=(result_record,), approved_mcdas=(), recommendations=(record,), final_decisions=())
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == RESULT_APPROVED
    assert issue.source_entity_type == "MCDAResult"
    assert issue.source_entity_id == result_record.id
    assert issue.target_entity_type == "ApprovedMCDA"
    assert issue.target_entity_id == missing_approved_id
    assert issue.explanation == (
        "The MCDA result references an approved MCDA absent from the supplied approved MCDA collection."
    )


def test_recommendation_references_mcda_result_with_out_of_scope_approved_snapshot() -> None:
    graph = complete_graph()
    foreign_request_id = uuid4()
    foreign_approved = approved_mcda(foreign_request_id, (graph["alternatives"][0].id,),)
    result_record = mcda_result(approved_mcda_id=foreign_approved.id)
    record = recommendation(
        graph["request"].id,
        graph["workflows"][0].id,
        mcda_result_id=result_record.id,
    )
    graph.update(
        mcda_results=(result_record,),
        approved_mcdas=(foreign_approved,),
        recommendations=(record,),
        final_decisions=(),
    )
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == RESULT_APPROVED
    assert issue.source_entity_type == "MCDAResult"
    assert issue.source_entity_id == result_record.id
    assert issue.target_entity_type == "ApprovedMCDA"
    assert issue.target_entity_id == foreign_approved.id
    assert issue.explanation == (
        "The MCDA result references an approved MCDA outside the supplied request's scope."
    )


def test_multiple_recommendations_reference_different_valid_results() -> None:
    graph = complete_graph()
    request = graph["request"]
    first_alternative = graph["alternatives"][0]
    first_approved = graph["approved_mcdas"][0]
    second_approved = approved_mcda(request.id, (first_alternative.id,),)
    first_result = graph["mcda_results"][0]
    second_result = mcda_result(approved_mcda_id=second_approved.id)
    first_record = recommendation(
        request.id,
        graph["workflows"][0].id,
        mcda_result_id=first_result.id,
    )
    second_record = recommendation(
        request.id,
        graph["workflows"][0].id,
        mcda_result_id=second_result.id,
    )
    graph.update(
        mcda_results=(first_result, second_result),
        approved_mcdas=(first_approved, second_approved),
        recommendations=(first_record, second_record),
        final_decisions=(),
    )
    assert run(**graph).is_valid is True
