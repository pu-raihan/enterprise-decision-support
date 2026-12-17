from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.application.decision_request_service import AggregateValidationFailure, DecisionRequestService
from backend.application.validation_service import DecisionRequestAggregateInput
from backend.domain.common import DecisionContextStatus, RiskStatus, StrategicAlternativeStatus
from backend.domain.decision import RiskRecord
from backend.domain.evidence import EvidenceStatus
from backend.domain.mcda import AlternativeScoreStatus, ApprovedMCDA, MCDAResult
from backend.domain.workflow import AgentExecution, ApprovalRecord, WorkflowStatus, AgentExecutionStatus
from backend.orchestration.contracts import ExecutionContext
from backend.orchestration.mcda_review import GovernedMCDAReview, MCDAReviewError
from backend.orchestration.mcda_binding import approved_input_hash, approval_snapshot_hash, bound_approved_values
from backend.orchestration.recommendation_analysis import (
    TASK_SCOPE, ConstraintAssessment, ConstraintOutcome, GovernedRecommendationAnalysis,
    RecommendationAnalysisError, RecommendationAnalysisInput, RiskReviewOutcome,
)
from backend.tests.application.test_m2_application_integration import aggregate, alternative
from backend.tests.domain.test_mcda_provenance_integration import agent, proposal, workflow
from backend.tests.orchestration.test_m32_analysis import evidence


NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)
HASH = "a" * 64


def build_case(*, scores=("80", "40"), with_risk=True, synthetic=False):
    initial = aggregate()
    req = initial.request.id
    ctx = initial.contexts[0]
    ctx.constraints = ["Budget cap"]
    others = tuple(alternative(req) for _ in scores[1:])
    ev = evidence(req, authorised=not synthetic)
    risk = RiskRecord.model_validate({
        "id": uuid4(), "decision_request_id": req, "title": "Supply risk",
        "description": "Potential delay", "category": "supply",
        "probability_state": "Assessed", "impact_state": "Assessed",
        "probability_assessment": "Medium", "impact_assessment": "High",
        "assessment_basis": "Reported", "status": "Accepted", "evidence_ids": [ev.id],
        "created_by": "analyst", "created_at_utc": NOW,
    })
    wf = workflow(req)
    mcda_agent = agent(wf.id)
    boundary = GovernedRecommendationAnalysis(DecisionRequestService())
    rec_agent = AgentExecution.model_validate({
        "id": uuid4(), "workflow_execution_id": wf.id, "agent_role": boundary.contract.role,
        "task_scope": TASK_SCOPE, "status": "Running", "tool_permissions": {"allowed_tools": ()},
        "started_at_utc": NOW,
    })
    initial = DecisionRequestAggregateInput.model_validate({
        **initial.model_dump(), "alternatives": (initial.alternatives[0], *others),
        "evidence_records": (ev,), "risks": (risk,) if with_risk else (),
        "workflows": (wf,), "agents": (mcda_agent, rec_agent),
    })
    requests = boundary._requests
    requests.create(initial)
    prop = proposal(req, mcda_agent.id, wf.id, alternative_ids=tuple(x.id for x in initial.alternatives))
    criterion = prop.criteria[0].model_copy(update={"weight": Decimal("1")})
    proposed_scores = tuple(score.model_copy(update={
        "proposed_score": Decimal(score_value) if score_value is not None else None,
        "score_status": AlternativeScoreStatus.PROVIDED if score_value is not None else AlternativeScoreStatus.MISSING,
        "evidence_ids": (ev.id,),
    }) for score, score_value in zip(prop.alternative_scores[::len(prop.criteria)], scores, strict=True))
    prop = prop.model_copy(update={
        "criteria": (criterion,),
        "proposed_weight_sum": Decimal("1"),
        "alternative_scores": proposed_scores,
    })
    prop = type(prop).model_validate(prop.model_dump())
    mcda = GovernedMCDAReview(requests)
    mcda.submit_proposal(req, prop)
    approval_id, snapshot_id = uuid4(), uuid4()
    approval = ApprovalRecord.model_validate({
        "id": approval_id, "decision_request_id": req, "workflow_execution_id": wf.id,
        "action": "Approve", "checkpoint": "MCDAApproval", "reviewer_id": "human",
        "reviewer_role": "reviewer", "timestamp_utc": NOW, "approved_values": {"entries": ()},
        "target_entity_type": "ApprovedMCDA", "target_entity_id": snapshot_id,
        "status": "Active", "snapshot_hash": HASH,
    })
    snapshot_data = {
        "id": snapshot_id, "decision_request_id": req, "source_proposal_id": prop.id,
        "approval_record_id": approval.id, "calculation_method": "WeightedSum",
        "normalization_method": "ApprovedFixedScale0To1", "approved_at_utc": NOW,
        "reviewer_id": "human", "reviewer_role": "reviewer", "input_hash": HASH,
        "status": "Approved", "alternative_ids": tuple(x.id for x in initial.alternatives),
        "criteria": ({"criterion_key": "growth", "name": criterion.name, "description": criterion.description,
            "direction": criterion.direction, "weight": criterion.weight, "fixed_minimum": criterion.fixed_minimum,
            "fixed_maximum": criterion.fixed_maximum, "scale_validity_status": "Valid"},),
        "alternative_scores": tuple({
            "alternative_id": alt.id, "criterion_key": "growth", "approved_score": score,
            "score_status": "Provided" if score is not None else "Missing", "evidence_ids": (ev.id,),
        } for alt, score in zip(initial.alternatives, scores)),
    }
    snapshot = ApprovedMCDA.model_validate(snapshot_data)
    snapshot_data["input_hash"] = approved_input_hash(snapshot)
    snapshot = ApprovedMCDA.model_validate(snapshot_data)
    approval_data = {
        **approval.model_dump(),
        "approved_values": bound_approved_values(snapshot),
    }
    approval = ApprovalRecord.model_validate(approval_data)
    approval_data["snapshot_hash"] = approval_snapshot_hash(snapshot, approval)
    approval = ApprovalRecord.model_validate(approval_data)
    snapshot_data["approval_record_id"] = approval.id
    snapshot_data["input_hash"] = approved_input_hash(ApprovedMCDA.model_validate(snapshot_data))
    snapshot = ApprovedMCDA.model_validate(snapshot_data)
    # The canonical envelope binds the snapshot identity and content, not a mutable placeholder.
    approval_data["snapshot_hash"] = approval_snapshot_hash(snapshot, approval)
    approval = ApprovalRecord.model_validate(approval_data)
    mcda.record_review(req, prop.id, approval, snapshot=snapshot)
    result = mcda.calculate(req, snapshot.id, result_id=uuid4(), calculated_at_utc=NOW)
    execution = ExecutionContext(
        decision_request_id=req, workflow_execution_id=wf.id, agent_execution_id=rec_agent.id,
        agent_id=boundary.contract.agent_id, agent_role=boundary.contract.role, task_scope=TASK_SCOPE,
        allowed_capabilities=boundary.contract.permitted_capabilities,
        context_ids=(ctx.id,), evidence_ids=(ev.id,),
    )
    data = RecommendationAnalysisInput(
        approved_mcda_id=snapshot.id, mcda_result_id=result.id, recommendation_id=uuid4(),
        created_at_utc=NOW, context_ids=(ctx.id,), evidence_ids=(ev.id,),
        risk_ids=(risk.id,) if with_risk else (), constraint_review_complete=True,
        constraint_assessments=(ConstraintAssessment(
            context_id=ctx.id, constraint_index=0, alternative_id=initial.alternatives[0].id,
            outcome="Satisfied", rationale="Reviewed against cap",
        ),), risk_review="Reviewed" if with_risk else "NoIdentifiedRisks",
        risk_review_rationale="Reviewed known risks" if with_risk else "Explicit risk review found none",
    )
    return boundary, requests, execution, data


@pytest.fixture
def case():
    return build_case()


def replace_stored(requests, execution, **changes):
    current = requests.get_by_id(execution.decision_request_id)
    requests.repository.replace(current.model_copy(update=changes))


def test_grounded_recommendation_is_scoped_deterministic_and_attached(case):
    boundary, requests, context, data = case
    before = requests.get_by_id(context.decision_request_id)
    first = boundary.analyze(context, data)
    assert first == boundary.analyze(context, data)
    assert requests.get_by_id(context.decision_request_id) == before
    rec = first.recommendation
    assert rec is not None and first.preferred_alternative_id == before.alternatives[0].id
    assert rec.mcda_result_id == data.mcda_result_id
    assert rec.risk_ids == data.risk_ids and rec.evidence_ids == data.evidence_ids
    assert str(data.context_ids[0]) in rec.rationale and str(data.context_ids[0]) in rec.limitations
    assert "caller" in rec.rationale.lower() and "not independently" in rec.limitations
    assert rec.status == "AwaitingReview" and rec.recommendation_approval_id is None
    assert first.requires_human_review and not first.blockers
    assert boundary.attach(context, data) == first
    after = requests.get_by_id(context.decision_request_id)
    assert after.recommendations == (rec,)
    assert after.approvals == before.approvals and after.final_decisions == before.final_decisions
    assert after.mcda_results == before.mcda_results
    with pytest.raises(RecommendationAnalysisError, match="Duplicate recommendation"):
        boundary.attach(context, data)
    assert requests.get_by_id(context.decision_request_id) == after


@pytest.mark.parametrize("scores", [("80", "80"), ("90", "50", "50"), ("80", None), (None, None)])
def test_ties_and_partial_rankings_never_select_or_attach(scores):
    boundary, requests, context, data = build_case(scores=scores)
    before = requests.get_by_id(context.decision_request_id)
    result = boundary.attach(context, data)
    assert result.preferred_alternative_id is None and result.recommendation is None
    assert any("ranking" in reason for reason in result.blockers)
    assert requests.get_by_id(context.decision_request_id) == before


@pytest.mark.parametrize("change,reason", [
    ({"constraint_review_complete": False}, "Constraint"),
    ({"constraint_assessments": ()}, "Constraint"),
    ({"risk_review": RiskReviewOutcome.UNRESOLVED}, "Risk"),
    ({"risk_review_rationale": None}, "Risk"),
    ({"risk_ids": ()}, "Risk"),
    ({"context_ids": ()}, "context"),
    ({"evidence_ids": ()}, "evidence"),
])
def test_missing_or_unresolved_information_fails_closed(case, change, reason):
    boundary, requests, context, data = case
    before = requests.get_by_id(context.decision_request_id)
    result = boundary.attach(context, data.model_copy(update=change))
    assert result.recommendation is None and result.preferred_alternative_id is None
    assert any(reason.lower() in item.lower() for item in result.blockers)
    assert requests.get_by_id(context.decision_request_id) == before


@pytest.mark.parametrize("outcome", ["Violated", "Unresolved"])
def test_unresolved_or_violated_constraint_blocks(case, outcome):
    boundary, _, context, data = case
    assessment = data.constraint_assessments[0].model_copy(update={"outcome": ConstraintOutcome(outcome)})
    result = boundary.analyze(context, data.model_copy(update={"constraint_assessments": (assessment,)}))
    assert result.preferred_alternative_id is None
    assert any("Constraint" in x for x in result.blockers)


@pytest.mark.parametrize("field,value", [
    ("constraint_index", 1), ("context_id", "uuid"), ("alternative_id", "uuid"),
])
def test_constraint_assessments_are_bound_to_actual_winner_and_context(case, field, value):
    boundary, _, context, data = case
    assessment = data.constraint_assessments[0].model_copy(update={field: uuid4() if value == "uuid" else value})
    result = boundary.analyze(context, data.model_copy(update={"constraint_assessments": (assessment,)}))
    assert result.recommendation is None


@pytest.mark.parametrize("status", ["Identified", "UnderReview", "Assessed"])
def test_unresolved_risk_status_blocks_even_with_review_claim(case, status):
    boundary, requests, context, data = case
    stored = requests.get_by_id(context.decision_request_id)
    risk = stored.risks[0].model_copy(update={"status": RiskStatus(status)})
    replace_stored(requests, context, risks=(risk,))
    assert boundary.analyze(context, data).preferred_alternative_id is None


def test_absence_of_risks_is_not_inferred_without_explicit_review():
    boundary, _, context, data = build_case(with_risk=False)
    blocked = boundary.analyze(context, data.model_copy(update={"risk_review": RiskReviewOutcome.UNRESOLVED, "risk_review_rationale": None}))
    assert blocked.recommendation is None
    grounded = boundary.analyze(context, data)
    assert grounded.recommendation is not None
    assert "Caller risk review: NoIdentifiedRisks" in grounded.recommendation.rationale


def test_synthetic_evidence_not_misrepresented_as_fact():
    boundary, _, context, data = build_case(synthetic=True)
    rec = boundary.analyze(context, data).recommendation
    assert rec is not None and "not an authorised retrieved fact" in rec.limitations


@pytest.mark.parametrize("field,value", [
    ("agent_id", "other"), ("agent_role", "other"), ("task_scope", "other"),
    ("allowed_capabilities", ()), ("context_ids", ()), ("evidence_ids", ()),
])
def test_execution_scope_rejects_unauthorised_input(case, field, value):
    boundary, requests, context, data = case
    before = requests.get_by_id(context.decision_request_id)
    with pytest.raises(PermissionError):
        boundary.attach(context.model_copy(update={field: value}), data)
    assert requests.get_by_id(context.decision_request_id) == before


@pytest.mark.parametrize("field", ["agent_execution_id", "workflow_execution_id"])
def test_execution_chain_must_exist(case, field):
    boundary, _, context, data = case
    with pytest.raises(MCDAReviewError):
        boundary.analyze(context.model_copy(update={field: uuid4()}), data)


@pytest.mark.parametrize("field", ["context_ids", "evidence_ids", "risk_ids"])
def test_duplicate_explicit_references_revalidated(case, field):
    boundary, _, context, data = case
    values = getattr(data, field)
    with pytest.raises(ValidationError):
        boundary.analyze(context, data.model_copy(update={field: values + values}))


def test_duplicate_constraint_assessment_rejected(case):
    boundary, _, context, data = case
    with pytest.raises(ValidationError):
        boundary.analyze(context, data.model_copy(update={"constraint_assessments": data.constraint_assessments * 2}))


@pytest.mark.parametrize("status", ["Superseded", "Rejected", "Invalidated"])
def test_stale_evidence_is_ineligible(case, status):
    boundary, requests, context, data = case
    stored = requests.get_by_id(context.decision_request_id)
    ev = stored.evidence_records[0].model_copy(update={"status": EvidenceStatus(status)})
    replace_stored(requests, context, evidence_records=(ev,))
    with pytest.raises(RecommendationAnalysisError, match="current evidence"):
        boundary.analyze(context, data)


@pytest.mark.parametrize("mutation", ["hash", "score", "rank", "version", "status"])
def test_result_tampering_is_rejected_without_write(case, mutation):
    boundary, requests, context, data = case
    stored = requests.get_by_id(context.decision_request_id)
    result = stored.mcda_results[0].model_dump()
    if mutation == "hash":
        result["input_hash"] = "b" * 64
    elif mutation == "score":
        result["alternative_ranking"][0]["weighted_score"] = "0.99"
    elif mutation == "rank":
        result["alternative_ranking"][0]["rank"] = 2
    elif mutation == "version":
        result["engine_version"] = "other"
    else:
        result["status"] = "Invalidated"
    replace_stored(requests, context, mcda_results=(MCDAResult.model_validate(result),))
    before = requests.get_by_id(context.decision_request_id)
    with pytest.raises((RecommendationAnalysisError, AggregateValidationFailure)):
        boundary.attach(context, data)
    assert requests.get_by_id(context.decision_request_id) == before


def test_snapshot_mutation_with_unchanged_hash_is_detected_by_recalculation(case):
    boundary, requests, context, data = case
    stored = requests.get_by_id(context.decision_request_id)
    snapshot = stored.approved_mcdas[0].model_dump()
    snapshot["alternative_scores"][0]["approved_score"] = "10"
    replace_stored(requests, context, approved_mcdas=(ApprovedMCDA.model_validate(snapshot),))
    with pytest.raises(RecommendationAnalysisError, match="(?i)canonical"):
        boundary.analyze(context, data)


def test_approval_is_rechecked_before_recommendation(case):
    boundary, requests, context, data = case
    stored = requests.get_by_id(context.decision_request_id)
    approval = stored.approvals[0].model_dump()
    approval.update(action="Reject", approved_values=None)
    replace_stored(requests, context, approvals=(ApprovalRecord.model_validate(approval),))
    with pytest.raises(MCDAReviewError, match="Approve action"):
        boundary.analyze(context, data)


@pytest.mark.parametrize("mutation", ["approved_values", "snapshot_hash"])
def test_canonical_approval_binding_is_rechecked_before_recommendation(case, mutation):
    boundary, requests, context, data = case
    stored = requests.get_by_id(context.decision_request_id)
    approval = stored.approvals[0].model_dump()
    if mutation == "approved_values":
        approval["approved_values"] = {"entries": ({"key": "unrelated", "value": "tampered"},)}
    else:
        approval["snapshot_hash"] = "b" * 64
    replace_stored(requests, context, approvals=(ApprovalRecord.model_validate(approval),))
    with pytest.raises(RecommendationAnalysisError, match="(?i)canonical"):
        boundary.analyze(context, data)


def test_invalid_aggregate_is_not_used(case):
    boundary, requests, context, data = case
    stored = requests.get_by_id(context.decision_request_id)
    replace_stored(requests, context, alternatives=())
    with pytest.raises(AggregateValidationFailure):
        boundary.analyze(context, data)


def test_revalidation_of_invalid_nested_input(case):
    boundary, _, context, data = case
    bad = data.constraint_assessments[0].model_copy(update={"rationale": "   "})
    with pytest.raises(ValidationError):
        boundary.analyze(context, data.model_copy(update={"constraint_assessments": (bad,)}))


def test_wrong_existing_snapshot_result_pair_rejected(case):
    boundary, requests, context, data = case
    stored = requests.get_by_id(context.decision_request_id)
    new_snapshot_id, new_approval_id = uuid4(), uuid4()
    snapshot_data = {**stored.approved_mcdas[0].model_dump(),
        "id": new_snapshot_id, "approval_record_id": new_approval_id}
    snapshot = ApprovedMCDA.model_validate(snapshot_data)
    approval_data = {**stored.approvals[0].model_dump(),
        "id": new_approval_id, "target_entity_id": new_snapshot_id,
        "approved_values": bound_approved_values(snapshot)}
    approval = ApprovalRecord.model_validate(approval_data)
    approval_data["snapshot_hash"] = approval_snapshot_hash(snapshot, approval)
    approval = ApprovalRecord.model_validate(approval_data)
    GovernedMCDAReview(requests).record_review(context.decision_request_id,
        snapshot.source_proposal_id, approval, snapshot=snapshot)
    before = requests.get_by_id(context.decision_request_id)
    with pytest.raises(RecommendationAnalysisError, match="source or input hash"):
        boundary.attach(context, data.model_copy(update={"approved_mcda_id": snapshot.id}))
    assert requests.get_by_id(context.decision_request_id) == before


@pytest.mark.parametrize("field", ["approved_mcda_id", "mcda_result_id"])
def test_unknown_snapshot_or_result_rejected(case, field):
    boundary, _, context, data = case
    with pytest.raises(MCDAReviewError):
        boundary.analyze(context, data.model_copy(update={field: uuid4()}))


def test_score_or_risk_evidence_cannot_be_implicitly_included(case):
    boundary, requests, context, data = case
    stored = requests.get_by_id(context.decision_request_id)
    extra = evidence(context.decision_request_id)
    replace_stored(requests, context, evidence_records=stored.evidence_records + (extra,))
    scoped = context.model_copy(update={"evidence_ids": (extra.id,)})
    result = boundary.analyze(scoped, data.model_copy(update={"evidence_ids": (extra.id,)}))
    assert result.recommendation is None
    assert any("Score or risk evidence" in reason for reason in result.blockers)
    assert result.evidence_ids == (extra.id,)


def test_invalid_multiple_active_contexts_rejected(case):
    boundary, requests, context, data = case
    stored = requests.get_by_id(context.decision_request_id)
    extra = stored.contexts[0].model_copy(deep=True, update={"id": uuid4(), "version": 2})
    replace_stored(requests, context, contexts=stored.contexts + (extra,))
    with pytest.raises(AggregateValidationFailure):
        boundary.analyze(context, data)


def test_inactive_context_and_superseded_risk_are_not_eligible(case):
    boundary, requests, context, data = case
    stored = requests.get_by_id(context.decision_request_id)
    inactive = stored.contexts[0].model_copy(update={"status": DecisionContextStatus.SUPERSEDED})
    replace_stored(requests, context, contexts=(inactive,))
    with pytest.raises(RecommendationAnalysisError, match="active contexts"):
        boundary.analyze(context, data)
    replace_stored(requests, context, contexts=stored.contexts,
                   risks=(stored.risks[0].model_copy(update={"status": RiskStatus.SUPERSEDED}),))
    with pytest.raises(RecommendationAnalysisError, match="Superseded risks"):
        boundary.analyze(context, data)


@pytest.mark.parametrize("status", [StrategicAlternativeStatus.REJECTED, StrategicAlternativeStatus.SUPERSEDED])
def test_ineligible_snapshot_alternative_blocks(case, status):
    boundary, requests, context, data = case
    stored = requests.get_by_id(context.decision_request_id)
    alternative_record = stored.alternatives[1].model_copy(update={"status": status})
    replace_stored(requests, context, alternatives=(stored.alternatives[0], alternative_record))
    result = boundary.analyze(context, data)
    assert result.preferred_alternative_id is None
    assert any("no longer eligible" in reason for reason in result.blockers)


def test_replace_failure_does_not_store_recommendation(case, monkeypatch):
    boundary, requests, context, data = case
    before = requests.get_by_id(context.decision_request_id)
    calls = []

    def reject(request_id, updated):
        calls.append((request_id, updated))
        raise RuntimeError("write rejected")

    monkeypatch.setattr(requests, "replace_aggregate", reject)
    with pytest.raises(RuntimeError, match="write rejected"):
        boundary.attach(context, data)
    assert len(calls) == 1 and calls[0][1].recommendations
    assert requests.get_by_id(context.decision_request_id) == before


@pytest.mark.parametrize("dimension", ["probability", "impact"])
def test_unknown_risk_dimension_blocks_even_when_accepted(case, dimension):
    boundary, requests, context, data = case
    stored = requests.get_by_id(context.decision_request_id)
    risk_data = stored.risks[0].model_dump()
    risk_data[f"{dimension}_state"] = "Unknown"
    risk_data[f"{dimension}_assessment"] = None
    replace_stored(requests, context, risks=(RiskRecord.model_validate(risk_data),))
    result = boundary.analyze(context, data)
    assert result.recommendation is None
    assert any("Risk review" in reason for reason in result.blockers)


@pytest.mark.parametrize("component", ["workflow", "agent"])
def test_terminal_execution_cannot_prepare_recommendation(case, component):
    boundary, requests, context, data = case
    stored = requests.get_by_id(context.decision_request_id)
    if component == "workflow":
        wf = stored.workflows[0].model_copy(update={"status": WorkflowStatus.COMPLETED, "completed_at_utc": NOW})
        replace_stored(requests, context, workflows=(wf,))
    else:
        ag = stored.agents[1].model_copy(update={"status": AgentExecutionStatus.COMPLETED, "completed_at_utc": NOW})
        replace_stored(requests, context, agents=(stored.agents[0], ag))
    with pytest.raises(RecommendationAnalysisError, match="must be running"):
        boundary.analyze(context, data)