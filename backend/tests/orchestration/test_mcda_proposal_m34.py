from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.application.decision_request_service import AggregateValidationFailure, DecisionRequestService
from backend.domain.mcda import AlternativeScore, MCDACriterion, MCDACriterionStatus
from backend.orchestration.contracts import ExecutionContext
from backend.orchestration.mcda_proposal import (
    TASK_SCOPE,
    ClarificationCode,
    MCDAProposalAgent,
    MCDAProposalInput,
    MCDAProposalInputError,
    ProposalStatus,
)
from backend.orchestration.mcda_review import MCDAReviewError
from backend.tests.application.test_m2_application_integration import aggregate as initial_aggregate
from backend.tests.domain.test_mcda_provenance_integration import agent as make_execution
from backend.tests.domain.test_mcda_provenance_integration import proposal as make_proposal
from backend.tests.domain.test_mcda_provenance_integration import workflow as make_workflow
from backend.tests.orchestration.test_m32_analysis import evidence


@pytest.fixture
def case():
    initial = initial_aggregate()
    wf = make_workflow(initial.request.id)
    execution = make_execution(wf.id).model_copy(update={
        "agent_role": MCDAProposalAgent.contract.role, "task_scope": TASK_SCOPE,
    })
    record = evidence(initial.request.id)
    initial = initial.model_copy(update={"workflows": (wf,), "agents": (execution,),
                                         "evidence_records": (record,)})
    requests = DecisionRequestService()
    requests.create(initial)
    agent = MCDAProposalAgent(requests)
    context = ExecutionContext(
        decision_request_id=initial.request.id, workflow_execution_id=wf.id,
        agent_execution_id=execution.id, agent_id=agent.contract.agent_id,
        agent_role=agent.contract.role, task_scope=TASK_SCOPE,
        allowed_capabilities=agent.contract.permitted_capabilities, evidence_ids=(record.id,),
    )
    source = make_proposal(initial.request.id, execution.id, wf.id,
                           alternative_ids=(initial.alternatives[0].id,))
    scores = tuple(AlternativeScore.model_validate({**s.model_dump(),
        "evidence_ids": (record.id,), "rationale": "Supplied assessment"})
        for s in source.alternative_scores)
    supplied = MCDAProposalInput(
        proposal_id=source.id, alternative_ids=(initial.alternatives[0].id,),
        criteria=source.criteria, scores=scores, calculation_method=source.calculation_method,
        normalization_method=source.normalization_method, created_at_utc=source.created_at_utc,
    )
    return requests, initial, agent, context, supplied


def test_deterministic_generation_preserves_inputs_and_does_not_write(case):
    requests, initial, agent, context, supplied = case
    original = supplied.model_dump()
    first = agent.generate(context, supplied)
    assert first == agent.generate(context, supplied)
    assert first.status == ProposalStatus.READY and first.requires_human_review
    assert first.proposal.criteria == supplied.criteria
    assert first.proposal.alternative_scores == supplied.scores
    assert first.proposal.proposed_weight_sum == Decimal("1")
    assert first.proposal.status == "Proposed"
    assert supplied.model_dump() == original
    assert requests.get_by_id(initial.request.id) == initial


def test_submit_goes_through_review_and_does_not_create_snapshot_or_result(case):
    requests, initial, agent, context, supplied = case
    result = agent.submit(context, supplied)
    stored = requests.get_by_id(initial.request.id)
    assert stored.mcda_proposals == (result.proposal,)
    assert not stored.approvals and not stored.approved_mcdas and not stored.mcda_results
    with pytest.raises(MCDAReviewError, match="exactly one snapshot"):
        agent._review.calculate(initial.request.id, uuid4(), result_id=uuid4(),
                                calculated_at_utc=supplied.created_at_utc)
    with pytest.raises(AggregateValidationFailure):
        agent.submit(context, supplied)
    assert requests.get_by_id(initial.request.id) == stored


def test_missing_inputs_are_typed_and_submission_has_no_side_effect(case):
    requests, initial, agent, context, supplied = case
    empty = supplied.model_copy(update={"alternative_ids": (), "criteria": (), "scores": ()})
    result = agent.submit(context, empty)
    assert result.status == ProposalStatus.CLARIFICATION_REQUIRED and result.proposal is None
    assert [c.code for c in result.clarifications] == [ClarificationCode.MISSING_ALTERNATIVES,
                                                        ClarificationCode.MISSING_CRITERIA]
    assert requests.get_by_id(initial.request.id) == initial


def test_missing_score_and_absent_record_are_distinct_and_ordered(case):
    requests, initial, agent, context, supplied = case
    missing = AlternativeScore.model_validate({**supplied.scores[0].model_dump(),
        "proposed_score": None, "score_status": "Missing"})
    result = agent.submit(context, supplied.model_copy(update={"scores": (missing,)}))
    assert [(c.code, c.alternative_id, c.criterion_id) for c in result.clarifications] == [
        (ClarificationCode.MISSING_SCORE, supplied.alternative_ids[0], supplied.criteria[0].id),
        (ClarificationCode.MISSING_SCORE_RECORD, supplied.alternative_ids[0], supplied.criteria[1].id),
    ]
    assert not requests.get_by_id(initial.request.id).mcda_proposals


@pytest.mark.parametrize("field,value", [
    ("agent_id", "wrong"), ("agent_role", "wrong"), ("task_scope", "wrong"),
    ("allowed_capabilities", ()),
])
def test_contract_fail_closed(case, field, value):
    _, _, agent, context, supplied = case
    with pytest.raises(PermissionError):
        agent.generate(context.model_copy(update={field: value}), supplied)


@pytest.mark.parametrize("field", ["workflow_execution_id", "agent_execution_id"])
def test_unknown_execution_chain_rejected(case, field):
    _, _, agent, context, supplied = case
    with pytest.raises(MCDAProposalInputError):
        agent.generate(context.model_copy(update={field: uuid4()}), supplied)


def test_foreign_request_aggregate_and_execution_rejected(case):
    requests, _, agent, context, supplied = case
    foreign = initial_aggregate()
    requests.create(foreign)
    with pytest.raises(MCDAProposalInputError, match="Workflow"):
        agent.generate(context.model_copy(update={"decision_request_id": foreign.request.id}), supplied)


@pytest.mark.parametrize("change", ["bad_total", "negative_weight", "wrong_proposal", "inactive", "duplicate"])
def test_invalid_criteria_rejected(case, change):
    _, _, agent, context, supplied = case
    c0, c1 = supplied.criteria
    if change == "bad_total":
        c0 = c0.model_copy(update={"weight": Decimal("0.3")})
    elif change == "negative_weight":
        c0, c1 = c0.model_copy(update={"weight": Decimal("-0.1")}), c1.model_copy(update={"weight": Decimal("1.1")})
    elif change == "wrong_proposal":
        c0 = c0.model_copy(update={"proposal_id": uuid4()})
    elif change == "inactive":
        c0 = c0.model_copy(update={"status": MCDACriterionStatus.REJECTED})
    else:
        c1 = c1.model_copy(update={"id": c0.id})
    with pytest.raises(MCDAProposalInputError):
        agent.generate(context, supplied.model_copy(update={"criteria": (c0, c1)}))


@pytest.mark.parametrize("change", ["score_id", "pair", "proposal", "alternative", "criterion", "range", "evidence", "duplicate_evidence"])
def test_invalid_scores_and_references_rejected(case, change):
    requests, initial, agent, context, supplied = case
    first, second = supplied.scores
    if change == "score_id":
        second = second.model_copy(update={"id": first.id})
    elif change == "pair":
        second = second.model_copy(update={"criterion_id": first.criterion_id})
    elif change == "proposal":
        second = second.model_copy(update={"proposal_id": uuid4()})
    elif change == "alternative":
        second = second.model_copy(update={"alternative_id": uuid4()})
    elif change == "criterion":
        second = second.model_copy(update={"criterion_id": uuid4()})
    elif change == "range":
        second = second.model_copy(update={"proposed_score": Decimal("101")})
    elif change == "evidence":
        second = second.model_copy(update={"evidence_ids": (uuid4(),)})
    else:
        second = second.model_copy(update={"evidence_ids": (context.evidence_ids[0],) * 2})
    with pytest.raises(MCDAProposalInputError):
        agent.submit(context, supplied.model_copy(update={"scores": (first, second)}))
    assert requests.get_by_id(initial.request.id) == initial


def test_evidence_must_be_authorised_for_execution_even_if_in_aggregate(case):
    _, _, agent, context, supplied = case
    with pytest.raises(MCDAProposalInputError, match="evidence"):
        agent.generate(context.model_copy(update={"evidence_ids": ()}), supplied)


def test_foreign_and_duplicate_alternatives_rejected(case):
    _, _, agent, context, supplied = case
    for ids in ((uuid4(),), supplied.alternative_ids * 2):
        with pytest.raises(MCDAProposalInputError):
            agent.generate(context, supplied.model_copy(update={"alternative_ids": ids}))


def test_bypassed_domain_validation_is_rechecked(case):
    _, _, agent, context, supplied = case
    bad = supplied.criteria[0].model_copy(update={"fixed_maximum": Decimal("-1")})
    assert isinstance(bad, MCDACriterion)
    with pytest.raises(ValidationError):
        agent.generate(context, supplied.model_copy(update={"criteria": (bad, supplied.criteria[1])}))


def test_invalid_existing_aggregate_is_not_used(case):
    requests, initial, agent, context, supplied = case
    wrong = initial.agents[0].model_copy(update={"workflow_execution_id": uuid4()})
    requests.repository.replace(initial.model_copy(update={"agents": (wrong,)}))
    with pytest.raises(AggregateValidationFailure):
        agent.generate(context, supplied)


def test_missing_matrix_cells_cover_all_explicitly_selected_alternatives(case):
    requests, initial, agent, context, supplied = case
    alternative = initial.alternatives[0].model_copy(update={"id": uuid4()})
    expanded = initial.model_copy(update={"alternatives": (*initial.alternatives, alternative)})
    requests.replace_aggregate(initial.request.id, expanded)
    supplied = supplied.model_copy(update={"alternative_ids": (*supplied.alternative_ids, alternative.id)})
    result = agent.generate(context, supplied)
    assert [(c.alternative_id, c.criterion_id) for c in result.clarifications] == [
        (alternative.id, c.id) for c in supplied.criteria
    ]
    assert all(c.code == ClarificationCode.MISSING_SCORE_RECORD for c in result.clarifications)


def test_unreferenced_or_synthetic_evidence_is_not_treated_as_support(case):
    requests, initial, agent, context, supplied = case
    synthetic = evidence(initial.request.id, authorised=False)
    requests.replace_aggregate(initial.request.id, initial.model_copy(update={
        "evidence_records": (*initial.evidence_records, synthetic),
    }))
    score = supplied.scores[0].model_copy(update={"evidence_ids": (synthetic.id,)})
    other = supplied.scores[1].model_copy(update={"evidence_ids": None})
    result = agent.generate(context.model_copy(update={"evidence_ids": (synthetic.id,)}),
                            supplied.model_copy(update={"scores": (score, other)}))
    assert result.proposal.alternative_scores == (score, other)
    assert result.requires_human_review


@pytest.mark.parametrize("field,value", [("agent_role", "other"), ("task_scope", "other")])
def test_stored_execution_must_match_contract(case, field, value):
    requests, initial, agent, context, supplied = case
    changed = initial.agents[0].model_copy(update={field: value})
    requests.replace_aggregate(initial.request.id, initial.model_copy(update={"agents": (changed,)}))
    with pytest.raises(MCDAProposalInputError, match="Agent execution"):
        agent.generate(context, supplied)


def test_foreign_evidence_in_corrupt_aggregate_rejected(case):
    requests, initial, agent, context, supplied = case
    foreign = initial.evidence_records[0].model_copy(update={"decision_request_id": uuid4()})
    requests.repository.replace(initial.model_copy(update={"evidence_records": (foreign,)}))
    with pytest.raises(AggregateValidationFailure):
        agent.generate(context, supplied)