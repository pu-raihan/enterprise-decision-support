"""End-to-end tests for the in-process, human-gated M3.5 graph."""

from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from backend.application.application_facade import ApplicationFacade
from backend.application.decision_request_service import AggregateValidationFailure
from backend.application.validation_service import DecisionRequestAggregateInput
from backend.domain.mcda import ApprovedMCDA, HumanMCDARevision
from backend.domain.workflow import AgentExecution, ApprovalRecord
from backend.orchestration.agents import ContextInterpretationAgent, EvidenceProcessingAgent, RiskAnalysisAgent
from backend.orchestration.alternative_analysis import AlternativeAnalysisAgent, AlternativeCandidate, CandidateAssessment, TASK_SCOPE as ALT_SCOPE
from backend.orchestration.contracts import ExecutionContext
from backend.orchestration.m35_graph import CheckpointResponse, IntegratedDecisionWorkflow, IntegratedWorkflowError, IntegratedWorkflowInput, RecommendationBlockedError
from backend.orchestration.mcda_binding import approved_input_hash, approval_snapshot_hash, bound_approved_values
from backend.orchestration.mcda_proposal import MCDAProposalAgent, MCDAProposalInput, TASK_SCOPE as PROPOSAL_SCOPE
from backend.orchestration.mcda_review import MCDAReviewError
from backend.orchestration.recommendation_analysis import ConstraintAssessment, GovernedRecommendationAnalysis, RecommendationAnalysisError, RecommendationAnalysisInput, TASK_SCOPE as REC_SCOPE
from backend.tests.application.test_m2_application_integration import aggregate, approval as base_approval, final_decision
from backend.tests.domain.test_mcda_provenance_integration import proposal as make_proposal, workflow as make_workflow
from backend.tests.orchestration.test_m32_analysis import evidence
from backend.tests.orchestration.test_mcda_review_m34 import NOW, review_material


def build_case(*, adverse=False, scores=("80", "40")):
    initial = aggregate()
    request_id = initial.request.id
    ctx = initial.contexts[0]
    ctx.constraints = ["Budget cap"]
    ev = evidence(request_id, payload={"regulatory_status": "restricted", "currency": "EUR"} if adverse else None)
    wf = make_workflow(request_id)
    contexts, executions = [], []
    for contract, scope in ((AlternativeAnalysisAgent.contract, ALT_SCOPE),
                            (MCDAProposalAgent.contract, PROPOSAL_SCOPE),
                            (GovernedRecommendationAnalysis.contract, REC_SCOPE)):
        execution = AgentExecution(id=uuid4(), workflow_execution_id=wf.id, agent_role=contract.role,
            task_scope=scope, status="Running", tool_permissions={"allowed_tools": contract.permitted_tool_ids},
            started_at_utc=NOW)
        executions.append(execution)
        contexts.append(ExecutionContext(decision_request_id=request_id, workflow_execution_id=wf.id,
            agent_execution_id=execution.id, agent_id=contract.agent_id, agent_role=contract.role,
            task_scope=scope, allowed_capabilities=contract.permitted_capabilities,
            allowed_tool_ids=contract.permitted_tool_ids, context_ids=(ctx.id,), evidence_ids=(ev.id,)))
    candidates = tuple(AlternativeCandidate(id=uuid4(), name=f"Option {i}", description="Synthetic option",
        assessments=(CandidateAssessment(aspect="Feasibility", assessment="Potentially feasible",
            basis="Hypothesis", evidence_ids=(ev.id,), uncertainties=("Unverified",)),)) for i in (1, 2))
    proposal = make_proposal(request_id, executions[1].id, wf.id,
                             alternative_ids=tuple(c.id for c in candidates))
    criterion = proposal.criteria[0].model_copy(update={"weight": Decimal("1")})
    score_records = tuple(score.model_copy(update={"proposed_score": Decimal(value), "evidence_ids": (ev.id,),
        "rationale": "Synthetic score"}) for score, value in zip(proposal.alternative_scores[::2], scores, strict=True))
    proposal_input = MCDAProposalInput(proposal_id=proposal.id, alternative_ids=tuple(c.id for c in candidates),
        criteria=(criterion,), scores=score_records, calculation_method=proposal.calculation_method,
        normalization_method=proposal.normalization_method, created_at_utc=NOW)
    initial = DecisionRequestAggregateInput.model_validate({**initial.model_dump(),
        "evidence_records": (ev,), "workflows": (wf,), "agents": tuple(executions)})
    facade = ApplicationFacade()
    facade.create_request(initial)
    data = IntegratedWorkflowInput(request_id=request_id, workflow_id=wf.id, assessment_timestamp_utc=NOW,
        alternative_context=contexts[0], candidates=candidates, alternative_created_at_utc=NOW,
        proposal_context=contexts[1], proposal_input=proposal_input, result_id=uuid4(),
        calculated_at_utc=NOW, recommendation_context=contexts[2])
    return facade, data


@pytest.fixture
def case():
    facade, data = build_case()
    return IntegratedDecisionWorkflow(facade), facade, data


def pending(workflow, snapshot, kind):
    value = workflow._interrupt(snapshot)
    assert value["kind"] == kind
    return UUID(value["checkpoint_id"])


def respond(workflow, data, state, kind, **kwargs):
    return workflow.resume(data.workflow_id, CheckpointResponse(checkpoint_id=pending(workflow, state, kind), **kwargs))


def to_alternatives(workflow, data):
    state = workflow.start(data)
    if workflow._interrupt(state)["kind"] == "uncertainty":
        state = respond(workflow, data, state, "uncertainty", status="Approve")
    pending(workflow, state, "alternatives")
    return state


def to_mcda(workflow, data):
    snapshot = to_alternatives(workflow, data)
    return respond(workflow, data, snapshot, "alternatives", status="Approve")


def mcda_material(facade, data, *, revision=False):
    stored = facade.get_request(data.request_id)
    proposal = stored.mcda_proposals[0]
    approval, rev, snapshot = review_material((None, stored, stored.workflows[0], None, proposal, None),
                                              with_revision=revision)
    if revision:
        # A genuine human edit, reflected in both the revision and the bound snapshot.
        rev_data, snap_data = rev.model_dump(), snapshot.model_dump()
        rev_data["alternative_scores"][0]["revised_score"] = Decimal("90")
        snap_data["alternative_scores"][0]["approved_score"] = Decimal("90")
        rev = HumanMCDARevision.model_validate(rev_data)
        snapshot = ApprovedMCDA.model_validate(snap_data)
        snap_data["input_hash"] = approved_input_hash(snapshot)
        snapshot = ApprovedMCDA.model_validate(snap_data)
        approval_data = {**approval.model_dump(), "approved_values": bound_approved_values(snapshot)}
        approval = ApprovalRecord.model_validate(approval_data)
        approval_data["snapshot_hash"] = approval_snapshot_hash(snapshot, approval)
        approval = ApprovalRecord.model_validate(approval_data)
    return approval, rev, snapshot


def to_recommendation_inputs(workflow, facade, data, *, revision=False):
    state = to_mcda(workflow, data)
    approval, rev, snapshot = mcda_material(facade, data, revision=revision)
    state = respond(workflow, data, state, "mcda", approval=approval, revision=rev, snapshot=snapshot)
    pending(workflow, state, "recommendation_inputs")
    return state, approval, rev, snapshot


def recommendation_input(facade, data, snapshot):
    stored = facade.get_request(data.request_id)
    return RecommendationAnalysisInput(approved_mcda_id=snapshot.id, mcda_result_id=data.result_id,
        recommendation_id=uuid4(), created_at_utc=NOW, context_ids=(stored.contexts[0].id,),
        evidence_ids=(stored.evidence_records[0].id,), risk_ids=tuple(r.id for r in stored.risks),
        constraint_review_complete=True, constraint_assessments=(ConstraintAssessment(
            context_id=stored.contexts[0].id, constraint_index=0,
            alternative_id=data.candidates[0].id, outcome="Satisfied", rationale="Human reviewed cap"),),
        risk_review="Reviewed" if stored.risks else "NoIdentifiedRisks", risk_review_rationale="Reviewed explicitly")


def to_recommendation(workflow, facade, data, *, revision=False):
    state, approval, rev, snapshot = to_recommendation_inputs(workflow, facade, data, revision=revision)
    supplied = recommendation_input(facade, data, snapshot)
    state = respond(workflow, data, state, "recommendation_inputs", recommendation_input=supplied)
    pending(workflow, state, "recommendation")
    return state, approval, rev, snapshot, supplied


def review_approval(data, target_id, *, action="Approve", checkpoint="FinalRecommendationReview", target_type="DecisionRecommendation", approval_id=None):
    record = base_approval(data.request_id, workflow_id=data.workflow_id, approval_id=approval_id)
    return ApprovalRecord.model_validate({**record.model_dump(), "checkpoint": checkpoint, "action": action,
        "target_entity_type": target_type, "target_entity_id": target_id,
        "approved_values": record.approved_values if action == "Approve" else None})


@pytest.mark.parametrize("revision", [False, True])
def test_full_workflow_through_human_final_decision(case, revision):
    workflow, facade, data = case
    state, mcda_approval, rev, snapshot, supplied = to_recommendation(workflow, facade, data, revision=revision)
    approval = review_approval(data, supplied.recommendation_id)
    state = respond(workflow, data, state, "recommendation", approval=approval)
    decision = final_decision(data.request_id, approval.id, recommendation_id=supplied.recommendation_id,
                              alternative_id=data.candidates[0].id)
    state = respond(workflow, data, state, "final_decision", final_decision=decision)
    stored = facade.get_request(data.request_id)
    assert state.values["status"] == "completed" and not state.next
    assert {c.id for c in data.candidates}.issubset({a.id for a in stored.alternatives})
    assert len(stored.alternatives) == 3
    assert stored.mcda_revisions == ((rev,) if rev else ())
    assert stored.approved_mcdas == (snapshot,) and stored.mcda_results[0].id == data.result_id
    assert stored.recommendations[0].recommended_alternative_id == data.candidates[0].id
    assert stored.approvals == (mcda_approval, approval) and stored.final_decisions == (decision,)
    assert workflow.get_state(data.workflow_id).values == state.values
    with pytest.raises(IntegratedWorkflowError):
        workflow.resume(data.workflow_id, CheckpointResponse(checkpoint_id=uuid4(), final_decision=decision))
    assert facade.get_request(data.request_id) == stored


@pytest.mark.parametrize("kind", ["uncertainty", "alternatives"])
@pytest.mark.parametrize("status", ["Approve", "Reject"])
def test_generic_checkpoint_pause_and_response(kind, status):
    facade, data = build_case(adverse=kind == "uncertainty")
    workflow = IntegratedDecisionWorkflow(facade)
    state = workflow.start(data) if kind == "uncertainty" else to_alternatives(workflow, data)
    checkpoint = pending(workflow, state, kind)
    assert checkpoint == pending(workflow, workflow.get_state(data.workflow_id), kind)
    state = respond(workflow, data, state, kind, status=status)
    if status == "Reject":
        assert state.values["status"] == "stopped" and not state.next
        assert not facade.get_request(data.request_id).mcda_proposals
    else:
        pending(workflow, state, "alternatives" if kind == "uncertainty" else "mcda")


def test_uncertainty_resume_does_not_rerun_analysis_and_risks_are_idempotent(monkeypatch):
    counts = {}
    for cls, method in ((ContextInterpretationAgent, "interpret"), (EvidenceProcessingAgent, "assess"), (RiskAnalysisAgent, "assess")):
        original = getattr(cls, method)
        counts[cls.__name__] = 0
        def wrapped(self, *args, _original=original, _name=cls.__name__, **kwargs):
            counts[_name] += 1
            return _original(self, *args, **kwargs)
        monkeypatch.setattr(cls, method, wrapped)
    facade, data = build_case(adverse=True)
    workflow = IntegratedDecisionWorkflow(facade)
    state = workflow.start(data)
    risks = facade.get_request(data.request_id).risks
    assert len(risks) == 1 and set(counts.values()) == {1}
    state = respond(workflow, data, state, "uncertainty", status="Approve")
    pending(workflow, state, "alternatives")
    assert set(counts.values()) == {1} and facade.get_request(data.request_id).risks == risks
    second = IntegratedDecisionWorkflow(facade)
    with pytest.raises(IntegratedWorkflowError, match="already started"):
        second.start(data)
    assert facade.get_request(data.request_id).risks == risks


def test_bad_generic_responses_are_rejected_without_write_or_losing_checkpoint(case):
    workflow, facade, data = case
    state = to_alternatives(workflow, data)
    checkpoint = pending(workflow, state, "alternatives")
    before = facade.get_request(data.request_id)
    for response in (CheckpointResponse(checkpoint_id=checkpoint),
                     CheckpointResponse(checkpoint_id=uuid4(), status="Approve")):
        with pytest.raises(IntegratedWorkflowError):
            workflow.resume(data.workflow_id, response)
        assert facade.get_request(data.request_id) == before
        assert pending(workflow, workflow.get_state(data.workflow_id), "alternatives") == checkpoint
    respond(workflow, data, state, "alternatives", status="Approve")


def test_start_replay_is_rejected_without_duplicate_writes(case):
    workflow, facade, data = case
    state = workflow.start(data)
    before = facade.get_request(data.request_id)
    with pytest.raises(IntegratedWorkflowError, match="already started"):
        workflow.start(data)
    assert facade.get_request(data.request_id) == before
    assert workflow.get_state(data.workflow_id).values == state.values


def test_mcda_rejection_stops_without_calculation(case):
    workflow, facade, data = case
    state = to_mcda(workflow, data)
    approval = review_approval(data, data.proposal_input.proposal_id, action="Reject", checkpoint="MCDAApproval", target_type="MCDAProposal")
    state = respond(workflow, data, state, "mcda", approval=approval)
    stored = facade.get_request(data.request_id)
    assert state.values["status"] == "stopped" and not state.next
    assert stored.approvals == (approval,) and not stored.approved_mcdas and not stored.mcda_results


def test_mcda_deferral_has_new_checkpoint_cannot_replay_id_and_can_approve(case):
    workflow, facade, data = case
    state = to_mcda(workflow, data)
    old = pending(workflow, state, "mcda")
    defer = review_approval(data, data.proposal_input.proposal_id, action="Defer", checkpoint="MCDAApproval", target_type="MCDAProposal")
    state = respond(workflow, data, state, "mcda", approval=defer)
    new = pending(workflow, state, "mcda")
    assert new != old and len(state.values["mcda_deferrals"]) == 1
    assert not facade.get_request(data.request_id).approvals
    with pytest.raises(IntegratedWorkflowError, match="already used"):
        workflow.resume(data.workflow_id, CheckpointResponse(checkpoint_id=new, approval=defer))
    with pytest.raises(IntegratedWorkflowError, match="current checkpoint"):
        workflow.resume(data.workflow_id, CheckpointResponse(checkpoint_id=old, approval=defer))
    approval, rev, snapshot = mcda_material(facade, data)
    state = respond(workflow, data, state, "mcda", approval=approval, revision=rev, snapshot=snapshot)
    pending(workflow, state, "recommendation_inputs")


@pytest.mark.parametrize("mutation", ["missing", "hash", "values", "wrong_target"])
def test_invalid_mcda_binding_or_missing_response_does_not_write(case, mutation):
    workflow, facade, data = case
    state = to_mcda(workflow, data)
    approval, rev, snapshot = mcda_material(facade, data)
    if mutation == "missing":
        response = CheckpointResponse(checkpoint_id=pending(workflow, state, "mcda"), approval=approval)
    else:
        changes = {"hash": {"snapshot_hash": "b" * 64},
                   "values": {"approved_values": {"entries": ()}},
                   "wrong_target": {"target_entity_id": uuid4()}}[mutation]
        approval = ApprovalRecord.model_validate({**approval.model_dump(), **changes})
        response = CheckpointResponse(checkpoint_id=pending(workflow, state, "mcda"), approval=approval, snapshot=snapshot)
    before = facade.get_request(data.request_id)
    with pytest.raises((IntegratedWorkflowError, MCDAReviewError)):
        workflow.resume(data.workflow_id, response)
    assert facade.get_request(data.request_id) == before
    assert pending(workflow, workflow.get_state(data.workflow_id), "mcda") == response.checkpoint_id


@pytest.mark.parametrize("field", ["approved_mcda_id", "mcda_result_id"])
def test_recommendation_input_mismatched_mcda_binding_is_rejected(case, field):
    workflow, facade, data = case
    state, _, _, snapshot = to_recommendation_inputs(workflow, facade, data)
    supplied = recommendation_input(facade, data, snapshot).model_copy(update={field: uuid4()})
    before = facade.get_request(data.request_id)
    with pytest.raises(IntegratedWorkflowError, match="reference this approved"):
        respond(workflow, data, state, "recommendation_inputs", recommendation_input=supplied)
    assert facade.get_request(data.request_id) == before


def test_recommendation_blockers_fail_without_attaching(case):
    workflow, facade, data = case
    state, _, _, snapshot = to_recommendation_inputs(workflow, facade, data)
    supplied = recommendation_input(facade, data, snapshot).model_copy(update={"constraint_review_complete": False})
    before = facade.get_request(data.request_id)
    with pytest.raises(RecommendationBlockedError) as error:
        respond(workflow, data, state, "recommendation_inputs", recommendation_input=supplied)
    assert any("constraint" in x.lower() for x in error.value.blockers)
    assert facade.get_request(data.request_id) == before
    pending(workflow, workflow.get_state(data.workflow_id), "recommendation_inputs")


def test_tied_ranking_is_blocked_without_recommendation():
    facade, data = build_case(scores=("80", "80"))
    workflow = IntegratedDecisionWorkflow(facade)
    state, _, _, snapshot = to_recommendation_inputs(workflow, facade, data)
    supplied = recommendation_input(facade, data, snapshot)
    before = facade.get_request(data.request_id)
    with pytest.raises(RecommendationBlockedError) as error:
        respond(workflow, data, state, "recommendation_inputs", recommendation_input=supplied)
    assert any("ranking" in reason.lower() for reason in error.value.blockers)
    assert facade.get_request(data.request_id) == before
    pending(workflow, workflow.get_state(data.workflow_id), "recommendation_inputs")


@pytest.mark.parametrize("kind", ["mcda", "recommendation_inputs", "recommendation", "final_decision"])
def test_missing_response_at_each_governed_checkpoint_is_rejected(case, kind):
    workflow, facade, data = case
    if kind == "mcda":
        state = to_mcda(workflow, data)
    elif kind == "recommendation_inputs":
        state, _, _, _ = to_recommendation_inputs(workflow, facade, data)
    else:
        state, _, _, _, supplied = to_recommendation(workflow, facade, data)
        if kind == "final_decision":
            approval = review_approval(data, supplied.recommendation_id)
            state = respond(workflow, data, state, "recommendation", approval=approval)
    checkpoint = pending(workflow, state, kind)
    before = facade.get_request(data.request_id)
    with pytest.raises(IntegratedWorkflowError):
        workflow.resume(data.workflow_id, CheckpointResponse(checkpoint_id=checkpoint))
    assert facade.get_request(data.request_id) == before
    assert pending(workflow, workflow.get_state(data.workflow_id), kind) == checkpoint


@pytest.mark.parametrize("action", ["Reject", "Defer"])
def test_recommendation_rejection_or_deferral(case, action):
    workflow, facade, data = case
    state, _, _, _, supplied = to_recommendation(workflow, facade, data)
    old = pending(workflow, state, "recommendation")
    approval = review_approval(data, supplied.recommendation_id, action=action)
    state = respond(workflow, data, state, "recommendation", approval=approval)
    assert approval in facade.get_request(data.request_id).approvals
    assert not facade.get_request(data.request_id).final_decisions
    if action == "Reject":
        assert state.values["status"] == "stopped" and not state.next
    else:
        assert pending(workflow, state, "recommendation") != old
        assert len(state.values["recommendation_deferrals"]) == 1
        approval = review_approval(data, supplied.recommendation_id)
        state = respond(workflow, data, state, "recommendation", approval=approval)
        pending(workflow, state, "final_decision")


def test_final_decision_linkage_mismatch_preserves_pending_state(case):
    workflow, facade, data = case
    state, _, _, _, supplied = to_recommendation(workflow, facade, data)
    approval = review_approval(data, supplied.recommendation_id)
    state = respond(workflow, data, state, "recommendation", approval=approval)
    decision = final_decision(data.request_id, approval.id, recommendation_id=uuid4(), alternative_id=data.candidates[0].id)
    before = facade.get_request(data.request_id)
    with pytest.raises(IntegratedWorkflowError, match="linkage differs"):
        respond(workflow, data, state, "final_decision", final_decision=decision)
    assert facade.get_request(data.request_id) == before
    pending(workflow, workflow.get_state(data.workflow_id), "final_decision")


@pytest.mark.parametrize("outcome", ["Rejected", "Deferred", "Escalated"])
def test_final_human_may_choose_nonapproval_outcome(case, outcome):
    workflow, facade, data = case
    state, _, _, _, supplied = to_recommendation(workflow, facade, data)
    approval = review_approval(data, supplied.recommendation_id)
    state = respond(workflow, data, state, "recommendation", approval=approval)
    decision = final_decision(data.request_id, approval.id, recommendation_id=supplied.recommendation_id)
    decision = type(decision).model_validate({**decision.model_dump(), "decision_outcome": outcome})
    state = respond(workflow, data, state, "final_decision", final_decision=decision)
    assert state.values["status"] == "completed" and not state.next
    assert facade.get_request(data.request_id).final_decisions == (decision,)


@pytest.mark.parametrize("field,change,error", [
    ("alternative_context", {"task_scope": "wrong"}, IntegratedWorkflowError),
    ("proposal_context", {"allowed_capabilities": ()}, PermissionError),
    ("recommendation_context", {"evidence_ids": (uuid4(),)}, IntegratedWorkflowError),
    ("alternative_context", {"context_ids": ()}, IntegratedWorkflowError),
    ("proposal_context", {"workflow_execution_id": uuid4()}, IntegratedWorkflowError),
])
def test_execution_scope_rejected_before_graph_writes(case, field, change, error):
    workflow, facade, data = case
    altered = data.model_copy(update={field: getattr(data, field).model_copy(update=change)})
    before = facade.get_request(data.request_id)
    with pytest.raises(error):
        workflow.start(altered)
    assert facade.get_request(data.request_id) == before


def test_proposal_alternative_mismatch_fails_after_alternatives_without_proposal(case):
    workflow, facade, data = case
    altered = data.model_copy(update={"proposal_input": data.proposal_input.model_copy(update={"alternative_ids": (data.candidates[0].id,)})})
    state = to_alternatives(workflow, altered)
    with pytest.raises(IntegratedWorkflowError, match="exactly match"):
        respond(workflow, altered, state, "alternatives", status="Approve")
    stored = facade.get_request(data.request_id)
    assert len(stored.alternatives) == 3 and not stored.mcda_proposals and not stored.approvals
    # The graph state is the documented lifecycle record: an execution error
    # must not leave the workflow advertised as running indefinitely.
    failed = workflow.get_state(data.workflow_id)
    assert failed.values["status"] == "failed"
    assert not failed.next


def tamper_repository(facade, data, **changes):
    """Simulate an out-of-band write, deliberately bypassing service validation."""
    stored = facade.get_request(data.request_id)
    facade.decision_requests.repository.replace(stored.model_copy(update=changes))
    return facade.get_request(data.request_id)


def test_changed_presented_proposal_cannot_be_approved(case):
    workflow, facade, data = case
    state = to_mcda(workflow, data)
    checkpoint = pending(workflow, state, "mcda")
    approval, revision, snapshot = mcda_material(facade, data)
    stored = facade.get_request(data.request_id)
    proposal = stored.mcda_proposals[0]
    score = proposal.alternative_scores[0].model_copy(update={"proposed_score": Decimal("79")})
    altered = proposal.model_copy(update={"alternative_scores": (score, *proposal.alternative_scores[1:])})
    before = tamper_repository(facade, data, mcda_proposals=(altered,))

    with pytest.raises(IntegratedWorkflowError, match="proposal changed"):
        workflow.resume(data.workflow_id, CheckpointResponse(checkpoint_id=checkpoint,
                        approval=approval, revision=revision, snapshot=snapshot))
    assert facade.get_request(data.request_id) == before
    assert not before.approvals and not before.approved_mcdas and not before.mcda_results
    assert pending(workflow, workflow.get_state(data.workflow_id), "mcda") == checkpoint


@pytest.mark.parametrize("mutation", ["snapshot_score", "approval_hash", "unrelated_result", "result_score"])
def test_post_calculation_tampering_is_rejected_before_recommendation(case, mutation):
    workflow, facade, data = case
    state, _, _, snapshot = to_recommendation_inputs(workflow, facade, data)
    checkpoint = pending(workflow, state, "recommendation_inputs")
    supplied = recommendation_input(facade, data, snapshot)
    stored = facade.get_request(data.request_id)
    if mutation == "snapshot_score":
        score = snapshot.alternative_scores[0].model_copy(update={"approved_score": Decimal("79")})
        changed = snapshot.model_copy(update={"alternative_scores": (score, *snapshot.alternative_scores[1:])})
        changes = {"approved_mcdas": (changed,)}
    elif mutation == "approval_hash":
        changed = stored.approvals[0].model_copy(update={"snapshot_hash": "b" * 64})
        changes = {"approvals": (changed,)}
    elif mutation == "unrelated_result":
        changed = stored.mcda_results[0].model_copy(update={"approved_mcda_id": uuid4()})
        changes = {"mcda_results": (changed,)}
    else:
        result = stored.mcda_results[0]
        item = result.alternative_ranking[0].model_copy(update={"weighted_score": Decimal("0.01")})
        changed = result.model_copy(update={"alternative_ranking": (item, *result.alternative_ranking[1:])})
        changes = {"mcda_results": (changed,)}
    before = tamper_repository(facade, data, **changes)

    error, message = {
        "snapshot_score": (RecommendationAnalysisError, "input hash"),
        "approval_hash": (RecommendationAnalysisError, "envelope hash"),
        "unrelated_result": (AggregateValidationFailure, "aggregate failed integration validation"),
        "result_score": (RecommendationAnalysisError, "deterministic snapshot calculation"),
    }[mutation]
    with pytest.raises(error, match=message):
        workflow.resume(data.workflow_id, CheckpointResponse(checkpoint_id=checkpoint,
                        recommendation_input=supplied))
    assert facade.get_request(data.request_id) == before
    assert not before.recommendations and not before.final_decisions
    assert pending(workflow, workflow.get_state(data.workflow_id), "recommendation_inputs") == checkpoint


@pytest.mark.parametrize("mutation", ["recommendation_before_review", "recommendation_before_decision", "approval_before_decision"])
def test_final_review_rejects_changed_recommendation_or_approval(case, mutation):
    workflow, facade, data = case
    state, _, _, _, supplied = to_recommendation(workflow, facade, data)
    approval = review_approval(data, supplied.recommendation_id)
    if mutation != "recommendation_before_review":
        state = respond(workflow, data, state, "recommendation", approval=approval)
        kind = "final_decision"
        decision = final_decision(data.request_id, approval.id, recommendation_id=supplied.recommendation_id,
                                  alternative_id=data.candidates[0].id)
    else:
        kind = "recommendation"
        decision = None
    checkpoint = pending(workflow, state, kind)
    stored = facade.get_request(data.request_id)
    if mutation.startswith("recommendation"):
        changed = stored.recommendations[0].model_copy(update={"summary": "Changed after presentation"})
        changes = {"recommendations": (changed,)}
    else:
        changed = stored.approvals[-1].model_copy(update={"comment": "Changed after approval"})
        changes = {"approvals": (*stored.approvals[:-1], changed)}
    before = tamper_repository(facade, data, **changes)
    response = CheckpointResponse(checkpoint_id=checkpoint, approval=approval if decision is None else None,
                                  final_decision=decision)

    message = "Recommendation approval changed" if mutation == "approval_before_decision" else "Recommendation changed"
    with pytest.raises(IntegratedWorkflowError, match=message):
        workflow.resume(data.workflow_id, response)
    assert facade.get_request(data.request_id) == before
    assert not before.final_decisions
    if kind == "recommendation":
        assert approval not in before.approvals
    assert pending(workflow, workflow.get_state(data.workflow_id), kind) == checkpoint


def test_invalid_revision_then_corrected_review_reuses_checkpoint(case):
    workflow, facade, data = case
    state = to_mcda(workflow, data)
    checkpoint = pending(workflow, state, "mcda")
    approval, revision, snapshot = mcda_material(facade, data, revision=True)
    score = revision.alternative_scores[0].model_copy(update={"revised_score": Decimal("91")})
    invalid = revision.model_copy(update={"alternative_scores": (score, *revision.alternative_scores[1:])})
    before = facade.get_request(data.request_id)
    with pytest.raises(MCDAReviewError, match="scores differ"):
        workflow.resume(data.workflow_id, CheckpointResponse(checkpoint_id=checkpoint,
                        approval=approval, revision=invalid, snapshot=snapshot))
    assert facade.get_request(data.request_id) == before
    assert not before.approvals and not before.mcda_revisions and not before.approved_mcdas
    assert pending(workflow, workflow.get_state(data.workflow_id), "mcda") == checkpoint
    state = workflow.resume(data.workflow_id, CheckpointResponse(checkpoint_id=checkpoint,
                            approval=approval, revision=revision, snapshot=snapshot))
    pending(workflow, state, "recommendation_inputs")
    stored = facade.get_request(data.request_id)
    assert stored.approvals == (approval,) and stored.mcda_revisions == (revision,)
    assert stored.approved_mcdas == (snapshot,) and len(stored.mcda_results) == 1


@pytest.mark.parametrize("boundary", ["agent", "application"])
def test_execution_failure_after_checkpoint_is_terminal(case, monkeypatch, boundary):
    workflow, facade, data = case
    if boundary == "agent":
        state = to_alternatives(workflow, data)
        checkpoint = pending(workflow, state, "alternatives")
        response = CheckpointResponse(checkpoint_id=checkpoint, status="Approve")
        target, method = workflow._proposal, "generate"
    else:
        state = to_mcda(workflow, data)
        checkpoint = pending(workflow, state, "mcda")
        approval, revision, snapshot = mcda_material(facade, data)
        response = CheckpointResponse(checkpoint_id=checkpoint, approval=approval, revision=revision, snapshot=snapshot)
        target, method = workflow._review, "calculate"

    def fail(*args, **kwargs):
        raise RuntimeError("injected execution failure")

    monkeypatch.setattr(target, method, fail)
    with pytest.raises(RuntimeError, match="injected execution failure"):
        workflow.resume(data.workflow_id, response)
    state = workflow.get_state(data.workflow_id)
    stored = facade.get_request(data.request_id)
    execution = next(item for item in stored.workflows if item.id == data.workflow_id)
    assert state.values["status"] == "failed" and "injected execution failure" in state.values["error"]
    assert not state.next
    assert execution.status == "Failed" and execution.current_stage == "m3.5:failed"
    assert execution.completed_at_utc is not None and execution.error_summary
    assert not stored.recommendations and not stored.final_decisions
    with pytest.raises(IntegratedWorkflowError):
        workflow.resume(data.workflow_id, response)
    assert facade.get_request(data.request_id) == stored


@pytest.mark.parametrize("invalid", ["empty_candidates", "duplicate_candidates", "foreign_evidence", "missing_context"])
def test_invalid_analysis_inputs_fail_without_downstream_records(case, invalid):
    workflow, facade, data = case
    if invalid == "empty_candidates":
        data = data.model_copy(update={"candidates": ()})
        message = "candidate"
    elif invalid == "duplicate_candidates":
        data = data.model_copy(update={"candidates": (data.candidates[0], data.candidates[0])})
        message = "Duplicate candidate"
    elif invalid == "foreign_evidence":
        candidate = data.candidates[0]
        assessment = candidate.assessments[0].model_copy(update={"evidence_ids": (uuid4(),)})
        candidate = candidate.model_copy(update={"assessments": (assessment,)})
        data = data.model_copy(update={"candidates": (candidate, *data.candidates[1:])})
        message = "evidence"
    else:
        tamper_repository(facade, data, contexts=())
        data = data.model_copy(update={name: getattr(data, name).model_copy(update={"context_ids": ()})
                                      for name in ("alternative_context", "proposal_context", "recommendation_context")})
    before = facade.get_request(data.request_id)
    if invalid == "missing_context":
        with pytest.raises(AggregateValidationFailure) as error:
            workflow.start(data)
        assert any("context" in issue.explanation.lower() for issue in error.value.report.issues)
        assert facade.get_request(data.request_id) == before
        with pytest.raises(IntegratedWorkflowError, match="not been started"):
            workflow.get_state(data.workflow_id)
        return
    with pytest.raises(ValueError, match=message):
        state = workflow.start(data)
        if workflow._interrupt(state)["kind"] == "uncertainty":
            respond(workflow, data, state, "uncertainty", status="Approve")
    stored = facade.get_request(data.request_id)
    assert stored.alternatives == before.alternatives
    assert not stored.mcda_proposals and not stored.approvals and not stored.recommendations and not stored.final_decisions
    failed = workflow.get_state(data.workflow_id)
    assert failed.values["status"] == "failed" and not failed.next


def test_cross_instance_start_and_completed_workflow_record(case):
    workflow, facade, data = case
    state = to_alternatives(workflow, data)
    checkpoint = pending(workflow, state, "alternatives")
    before = facade.get_request(data.request_id)
    other = IntegratedDecisionWorkflow(facade)
    with pytest.raises(IntegratedWorkflowError, match="already started"):
        other.start(data)
    assert facade.get_request(data.request_id) == before
    assert pending(workflow, workflow.get_state(data.workflow_id), "alternatives") == checkpoint

    state = respond(workflow, data, state, "alternatives", status="Approve")
    approval, revision, snapshot = mcda_material(facade, data)
    state = respond(workflow, data, state, "mcda", approval=approval, revision=revision, snapshot=snapshot)
    supplied = recommendation_input(facade, data, snapshot)
    state = respond(workflow, data, state, "recommendation_inputs", recommendation_input=supplied)
    final_approval = review_approval(data, supplied.recommendation_id)
    state = respond(workflow, data, state, "recommendation", approval=final_approval)
    decision = final_decision(data.request_id, final_approval.id, recommendation_id=supplied.recommendation_id,
                              alternative_id=data.candidates[0].id)
    state = respond(workflow, data, state, "final_decision", final_decision=decision)
    stored = facade.get_request(data.request_id)
    execution = next(item for item in stored.workflows if item.id == data.workflow_id)
    assert state.values["status"] == "completed" and not state.next
    assert execution.status == "Completed" and execution.current_stage == "m3.5:completed"
    assert execution.completed_at_utc is not None and execution.completed_at_utc >= execution.started_at_utc
    assert stored.final_decisions == (decision,)
    with pytest.raises(IntegratedWorkflowError):
        other.start(data)
    assert facade.get_request(data.request_id) == stored