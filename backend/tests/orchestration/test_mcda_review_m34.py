from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.application.decision_request_service import (
    AggregateValidationFailure,
    DecisionRequestService,
)
from backend.domain.mcda import ApprovedMCDA, HumanMCDARevision, MCDAProposal, MCDAProposalStatus
from backend.domain.workflow import ApprovalRecord
from backend.orchestration.mcda_review import (
    GovernedMCDAReview,
    MCDAApprovalBindingUnsupportedError,
    MCDAReviewError,
)
from backend.orchestration.mcda_binding import (
    approved_input_hash,
    approval_snapshot_hash,
    bound_approved_values,
)
from backend.tests.application.test_m2_application_integration import aggregate as initial_aggregate
from backend.tests.domain.test_mcda_provenance_integration import agent, proposal, workflow
from backend.tests.orchestration.test_m32_analysis import evidence


NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)
HASH = "a" * 64


@pytest.fixture
def case():
    requests = DecisionRequestService()
    initial = initial_aggregate()
    evidence_record = evidence(initial.request.id)
    initial = initial.model_copy(update={"evidence_records": (evidence_record,)})
    requests.create(initial)
    workflow_record = workflow(initial.request.id)
    agent_record = agent(workflow_record.id)
    proposal_record = proposal(initial.request.id, agent_record.id, workflow_record.id,
                               alternative_ids=(initial.alternatives[0].id,))
    proposal_record = proposal_record.model_copy(update={
        "alternative_scores": tuple(score.model_copy(update={
            "evidence_ids": (evidence_record.id,),
        }) for score in proposal_record.alternative_scores),
    })
    proposal_record = MCDAProposal.model_validate(proposal_record.model_dump())
    boundary = GovernedMCDAReview(requests)
    return requests, initial, workflow_record, agent_record, proposal_record, boundary


def submit(case):
    _, initial, workflow_record, agent_record, proposal_record, boundary = case
    boundary.submit_proposal(initial.request.id, proposal_record, workflow=workflow_record,
                             agent=agent_record)


def review_material(case, *, with_revision=True, missing=False):
    _, initial, workflow_record, _, proposal_record, _ = case
    approval_id, snapshot_id, revision_id = uuid4(), uuid4(), uuid4()
    alternative_ids = tuple(sorted(
        {item.alternative_id for item in proposal_record.alternative_scores}, key=str
    ))
    criterion_keys = {criterion.id: str(criterion.id) for criterion in proposal_record.criteria}
    approved_criteria = tuple({
        "criterion_key": criterion_keys[item.id],
        "name": item.name,
        "description": item.description,
        "direction": item.direction,
        "weight": item.weight,
        "fixed_minimum": item.fixed_minimum,
        "fixed_maximum": item.fixed_maximum,
        "scale_validity_status": "Valid",
    } for item in proposal_record.criteria)
    approved_scores = tuple({
        "alternative_id": score.alternative_id,
        "criterion_key": criterion_keys[score.criterion_id],
        "approved_score": None if missing else score.proposed_score,
        "score_status": "Missing" if missing else score.score_status,
        "evidence_ids": score.evidence_ids or (),
        "rationale": score.rationale,
    } for score in proposal_record.alternative_scores)
    revision = None
    if with_revision:
        revision_criteria = tuple({
            "id": uuid4(),
            "revision_id": revision_id,
            **item,
        } for item in approved_criteria)
        revision_scores = tuple({
            "id": uuid4(),
            "revision_id": revision_id,
            "alternative_id": score["alternative_id"],
            "criterion_key": score["criterion_key"],
            "revised_score": score["approved_score"],
            "missing_score": score["score_status"] == "Missing",
            "evidence_ids": score["evidence_ids"],
            "rationale": score["rationale"],
        } for score in approved_scores)
        revision = HumanMCDARevision.model_validate({
            "id": revision_id, "source_proposal_id": proposal_record.id,
            "approval_record_id": approval_id, "calculation_method": "WeightedSum",
            "normalization_method": "ApprovedFixedScale0To1", "reviewer_id": "human",
            "reviewer_role": "reviewer", "created_at_utc": NOW, "status": "Active",
            "criteria": revision_criteria,
            "alternative_scores": revision_scores,
        })

    snapshot_data = {
        "id": snapshot_id, "decision_request_id": initial.request.id,
        "source_proposal_id": proposal_record.id, "revision_id": revision_id if revision else None,
        "approval_record_id": approval_id, "calculation_method": "WeightedSum",
        "normalization_method": "ApprovedFixedScale0To1", "approved_at_utc": NOW,
        "reviewer_id": "human", "reviewer_role": "reviewer", "input_hash": HASH,
        "status": "Approved", "alternative_ids": alternative_ids,
        "criteria": approved_criteria, "alternative_scores": approved_scores,
    }
    snapshot = ApprovedMCDA.model_validate(snapshot_data)
    snapshot_data["input_hash"] = approved_input_hash(snapshot)
    snapshot = ApprovedMCDA.model_validate(snapshot_data)
    approval_data = {
        "id": approval_id, "decision_request_id": initial.request.id,
        "workflow_execution_id": workflow_record.id, "action": "Approve",
        "checkpoint": "MCDAApproval", "reviewer_id": "human", "reviewer_role": "reviewer",
        "timestamp_utc": NOW, "approved_values": bound_approved_values(snapshot),
        "target_entity_type": "ApprovedMCDA", "target_entity_id": snapshot_id,
        "status": "Active", "snapshot_hash": HASH,
    }
    approval = ApprovalRecord.model_validate(approval_data)
    approval_data["snapshot_hash"] = approval_snapshot_hash(snapshot, approval)
    approval = ApprovalRecord.model_validate(approval_data)
    return approval, revision, snapshot


def test_proposal_provenance_is_explicit_and_duplicate_submission_rejected(case):
    requests, initial, wf, ag, prop, boundary = case
    with pytest.raises(AggregateValidationFailure):
        boundary.submit_proposal(initial.request.id, prop)
    assert not requests.get_by_id(initial.request.id).mcda_proposals
    submit(case)
    stored = requests.get_by_id(initial.request.id)
    assert stored.mcda_proposals == (prop,)
    assert stored.workflows == (wf,) and stored.agents == (ag,)
    with pytest.raises(MCDAReviewError, match="Duplicate proposal"):
        submit(case)
    assert requests.get_by_id(initial.request.id) == stored


def test_reuses_matching_provenance_but_rejects_conflict(case):
    requests, initial, wf, ag, prop, boundary = case
    submit(case)
    other = proposal(initial.request.id, ag.id, wf.id)
    conflicting = wf.model_copy(update={"workflow_version": "2"})
    before = requests.get_by_id(initial.request.id)
    with pytest.raises(MCDAReviewError, match="Conflicting workflow"):
        boundary.submit_proposal(initial.request.id, other, workflow=conflicting)
    assert requests.get_by_id(initial.request.id) == before
    boundary.submit_proposal(initial.request.id, other, workflow=wf, agent=ag)
    assert len(requests.get_by_id(initial.request.id).workflows) == 1


def test_individual_proposal_weights_must_be_within_zero_and_one(case):
    requests, initial, wf, ag, prop, boundary = case
    criteria = list(prop.criteria)
    assert len(criteria) >= 2
    criteria[0] = criteria[0].model_copy(update={"weight": Decimal("-0.1")})
    criteria[1] = criteria[1].model_copy(update={"weight": Decimal("1.1")})
    invalid = prop.model_copy(update={"criteria": tuple(criteria)})
    before = requests.get_by_id(initial.request.id)
    with pytest.raises(MCDAReviewError, match=r"within \[0, 1\]"):
        boundary.submit_proposal(initial.request.id, invalid, workflow=wf, agent=ag)
    assert requests.get_by_id(initial.request.id) == before


@pytest.mark.parametrize("with_revision", [True, False])
def test_snapshot_is_accepted_only_with_canonical_human_approval_binding(case, with_revision):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, revision, snapshot = review_material(case, with_revision=with_revision)
    stored_approval = boundary.record_review(initial.request.id, prop.id, approval, revision=revision, snapshot=snapshot)
    stored = requests.get_by_id(initial.request.id)
    assert stored_approval == approval
    assert stored.approved_mcdas == (snapshot,)
    assert stored.mcda_revisions == ((revision,) if revision else ())
    assert stored_approval.approved_values == bound_approved_values(snapshot)
    assert stored_approval.snapshot_hash == approval_snapshot_hash(snapshot, stored_approval)
    assert snapshot.input_hash == approved_input_hash(snapshot)


def test_human_approved_missing_scores_produce_deterministic_blocked_result(case):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, revision, snapshot = review_material(case, missing=True)
    boundary.record_review(initial.request.id, prop.id, approval, revision=revision, snapshot=snapshot)
    result = boundary.calculate(initial.request.id, snapshot.id, result_id=uuid4(), calculated_at_utc=NOW)
    assert result.ranking_status.value == "NoFormalRanking"
    assert all(item.status.value == "BlockedOrInvalid" for item in result.alternative_ranking)


@pytest.mark.parametrize("action", ["Reject", "Defer", "Escalate", "Modify"])
def test_nonapproval_cannot_create_snapshot(case, action):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, revision, snapshot = review_material(case)
    data = approval.model_dump()
    data.update(action=action, approved_values=None,
                modified_values={"entries": ()} if action == "Modify" else None)
    approval = ApprovalRecord.model_validate(data)
    before = requests.get_by_id(initial.request.id)
    with pytest.raises(MCDAReviewError, match="Approve action"):
        boundary.record_review(initial.request.id, prop.id, approval, revision=revision, snapshot=snapshot)
    assert requests.get_by_id(initial.request.id) == before


def test_record_rejection_without_snapshot_cannot_calculate(case):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, _, snapshot = review_material(case)
    rejection = ApprovalRecord.model_validate({**approval.model_dump(), "action": "Reject",
        "approved_values": None, "target_entity_type": "MCDAProposal", "target_entity_id": prop.id})
    boundary.record_review(initial.request.id, prop.id, rejection)
    with pytest.raises(MCDAReviewError, match="Expected exactly one snapshot"):
        boundary.calculate(initial.request.id, snapshot.id, result_id=uuid4(), calculated_at_utc=NOW)
    stored = requests.get_by_id(initial.request.id)
    assert stored.approvals == (rejection,) and not stored.approved_mcdas and not stored.mcda_results


@pytest.mark.parametrize("part,field,value", [
    ("approval", "checkpoint", "RiskReview"),
    ("approval", "status", "Superseded"),
    ("approval", "decision_request_id", "uuid"),
    ("approval", "workflow_execution_id", "uuid"),
    ("approval", "target_entity_type", "MCDAProposal"),
    ("approval", "target_entity_id", "uuid"),
    ("snapshot", "decision_request_id", "uuid"),
    ("snapshot", "source_proposal_id", "uuid"),
    ("snapshot", "approval_record_id", "uuid"),
    ("snapshot", "revision_id", "uuid"),
    ("snapshot", "reviewer_id", "other"),
    ("snapshot", "status", "Invalidated"),
    ("revision", "status", "Superseded"),
    ("revision", "source_proposal_id", "uuid"),
    ("revision", "approval_record_id", "uuid"),
    ("revision", "normalization_method", "different"),
])
def test_inconsistent_review_linkage_fails_without_persistence(case, part, field, value):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, revision, snapshot = review_material(case)
    records = {"approval": approval, "revision": revision, "snapshot": snapshot}
    item = records[part]
    data = item.model_dump()
    data[field] = uuid4() if value == "uuid" else value
    records[part] = type(item).model_validate(data)
    before = requests.get_by_id(initial.request.id)
    with pytest.raises(MCDAReviewError):
        boundary.record_review(initial.request.id, prop.id, records["approval"],
                               revision=records["revision"], snapshot=records["snapshot"])
    assert requests.get_by_id(initial.request.id) == before


@pytest.mark.parametrize("field,value", [
    ("name", "Other"), ("description", "Other"), ("direction", "Minimize"),
    ("fixed_minimum", "1"), ("fixed_maximum", "99"), ("scale_validity_status", "Unknown"),
])
def test_exact_revision_criteria_comparison(case, field, value):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, revision, snapshot = review_material(case)
    data = snapshot.model_dump()
    data["criteria"][0][field] = value
    changed = ApprovedMCDA.model_validate(data)
    before = requests.get_by_id(initial.request.id)
    with pytest.raises(MCDAReviewError, match="criteria differ"):
        boundary.record_review(initial.request.id, prop.id, approval, revision=revision, snapshot=changed)
    assert requests.get_by_id(initial.request.id) == before


@pytest.mark.parametrize("change", ["value", "missing", "evidence", "rationale", "removed"])
def test_exact_revision_score_comparison(case, change):
    _, initial, _, _, prop, boundary = case
    submit(case)
    approval, revision, snapshot = review_material(case)
    data = snapshot.model_dump()
    score = data["alternative_scores"][0]
    if change == "value":
        score["approved_score"] = "70"
    elif change == "missing":
        score.update(approved_score=None, score_status="Missing")
    elif change == "evidence":
        score["evidence_ids"] = (uuid4(),)
    elif change == "rationale":
        score["rationale"] = "different"
    else:
        data["alternative_scores"] = ()
    with pytest.raises(MCDAReviewError, match="scores differ"):
        boundary.record_review(initial.request.id, prop.id, approval, revision=revision,
                               snapshot=ApprovedMCDA.model_validate(data))


def test_calculate_rechecks_governance_for_preexisting_records(case):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, revision, snapshot = review_material(case)
    before = requests.get_by_id(initial.request.id)
    # Pre-existing records are revalidated and recalculated from the approved snapshot.
    requests.repository.replace(before.model_copy(update={
        "approved_mcdas": (snapshot,), "mcda_revisions": (revision,), "approvals": (approval,),
    }))
    before = requests.get_by_id(initial.request.id)
    result = boundary.calculate(initial.request.id, snapshot.id, result_id=uuid4(), calculated_at_utc=NOW)
    assert result.approved_mcda_id == snapshot.id
    stored = requests.get_by_id(initial.request.id)
    assert stored.mcda_results == (result,)
    assert stored.approvals == before.approvals


def test_model_copy_cannot_bypass_validation(case):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, revision, snapshot = review_material(case)
    broken = approval.model_copy(update={"approved_values": None})
    before = requests.get_by_id(initial.request.id)
    with pytest.raises(ValidationError):
        boundary.record_review(initial.request.id, prop.id, broken, revision=revision, snapshot=snapshot)
    assert requests.get_by_id(initial.request.id) == before


def test_failed_engine_timestamp_does_not_persist(case):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, revision, snapshot = review_material(case)
    boundary.record_review(initial.request.id, prop.id, approval, revision=revision, snapshot=snapshot)
    before = requests.get_by_id(initial.request.id)
    with pytest.raises((MCDAReviewError, ValidationError, ValueError)):
        boundary.calculate(initial.request.id, snapshot.id, result_id=uuid4(),
                           calculated_at_utc=datetime(2026, 12, 17))
    assert requests.get_by_id(initial.request.id) == before


@pytest.mark.parametrize("status", ["Rejected", "Withdrawn", "Superseded"])
def test_nonproposed_source_cannot_be_approved(case, status):
    requests, initial, wf, ag, prop, boundary = case
    prop.status = MCDAProposalStatus(status)
    boundary.submit_proposal(initial.request.id, prop, workflow=wf, agent=ag)
    approval, revision, snapshot = review_material(case)
    before = requests.get_by_id(initial.request.id)
    with pytest.raises(MCDAReviewError, match="Proposal is not Proposed"):
        boundary.record_review(initial.request.id, prop.id, approval, revision=revision, snapshot=snapshot)
    assert requests.get_by_id(initial.request.id) == before


def test_duplicate_approval_and_snapshot_rejected_without_partial_write(case):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, _, _ = review_material(case)
    rejection = ApprovalRecord.model_validate({**approval.model_dump(), "action": "Reject",
        "approved_values": None, "target_entity_type": "MCDAProposal", "target_entity_id": prop.id})
    boundary.record_review(initial.request.id, prop.id, rejection)
    before = requests.get_by_id(initial.request.id)
    with pytest.raises(MCDAReviewError, match="Duplicate approval"):
        boundary.record_review(initial.request.id, prop.id, rejection)
    assert requests.get_by_id(initial.request.id) == before


def test_out_of_scope_snapshot_alternative_fails_aggregate_validation(case):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, _, snapshot = review_material(case, with_revision=False)
    data = snapshot.model_dump()
    data["alternative_ids"] = (uuid4(),)
    data["alternative_scores"] = ()
    before = requests.get_by_id(initial.request.id)
    with pytest.raises(MCDAReviewError, match="alternative universe differs"):
        boundary.record_review(initial.request.id, prop.id, approval,
                               snapshot=ApprovedMCDA.model_validate(data))
    assert requests.get_by_id(initial.request.id) == before


def test_snapshot_is_calculated_once_and_duplicate_calculation_is_rejected(case):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, revision, snapshot = review_material(case)
    before = requests.get_by_id(initial.request.id)
    boundary.record_review(initial.request.id, prop.id, approval, revision=revision, snapshot=snapshot)
    result = boundary.calculate(initial.request.id, snapshot.id, result_id=uuid4(), calculated_at_utc=NOW)
    after = requests.get_by_id(initial.request.id)
    assert after.mcda_results == (result,)
    with pytest.raises(MCDAReviewError, match="Duplicate result ID or snapshot calculation"):
        boundary.calculate(initial.request.id, snapshot.id, result_id=uuid4(), calculated_at_utc=NOW)
    assert requests.get_by_id(initial.request.id) == after


@pytest.mark.parametrize("evidence_case", ["missing", "unresolved"])
def test_provided_snapshot_score_requires_resolvable_evidence(case, evidence_case):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, revision, snapshot = review_material(case)
    evidence_ids = () if evidence_case == "missing" else (uuid4(),)
    data = snapshot.model_dump()
    data["alternative_scores"][0]["evidence_ids"] = evidence_ids
    snapshot = ApprovedMCDA.model_validate(data)
    data["input_hash"] = approved_input_hash(snapshot)
    snapshot = ApprovedMCDA.model_validate(data)
    revision_data = revision.model_dump()
    revision_data["alternative_scores"][0]["evidence_ids"] = evidence_ids
    revision = HumanMCDARevision.model_validate(revision_data)
    approval_data = {
        **approval.model_dump(),
        "approved_values": bound_approved_values(snapshot),
    }
    approval = ApprovalRecord.model_validate(approval_data)
    approval_data["snapshot_hash"] = approval_snapshot_hash(snapshot, approval)
    approval = ApprovalRecord.model_validate(approval_data)
    before = requests.get_by_id(initial.request.id)
    message = "requires resolvable evidence" if evidence_case == "missing" else "resolve exactly once"
    with pytest.raises(MCDAReviewError, match=message):
        boundary.record_review(initial.request.id, prop.id, approval, revision=revision, snapshot=snapshot)
    assert requests.get_by_id(initial.request.id) == before


def test_out_of_bound_snapshot_weight_is_rejected_before_binding_error(case):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, revision, snapshot = review_material(case)
    data = snapshot.model_dump()
    data["criteria"] = (
        {**data["criteria"][0], "weight": "-0.1"},
        {**data["criteria"][1], "weight": "1.1"},
    )
    before = requests.get_by_id(initial.request.id)
    with pytest.raises(MCDAReviewError, match=r"within \[0, 1\]"):
        boundary.record_review(initial.request.id, prop.id, approval, revision=revision,
                       snapshot=ApprovedMCDA.model_validate(data))
    assert requests.get_by_id(initial.request.id) == before


def test_arbitrary_approval_values_and_hash_are_not_treated_as_binding(case):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, revision, snapshot = review_material(case)
    altered = ApprovalRecord.model_validate({**approval.model_dump(),
        "approved_values": {"entries": ({"key": "totally_unrelated", "value": "approved"},)},
        "snapshot_hash": "b" * 64})
    before = requests.get_by_id(initial.request.id)
    with pytest.raises(MCDAApprovalBindingUnsupportedError, match="approved_values"):
        boundary.record_review(initial.request.id, prop.id, altered, revision=revision, snapshot=snapshot)
    assert requests.get_by_id(initial.request.id) == before


def test_active_rejection_conflict_is_refused_without_partial_write(case):
    requests, initial, _, _, prop, boundary = case
    submit(case)
    approval, _, _ = review_material(case)
    rejection = ApprovalRecord.model_validate({**approval.model_dump(), "action": "Reject",
        "approved_values": None, "target_entity_type": "MCDAProposal", "target_entity_id": prop.id})
    boundary.record_review(initial.request.id, prop.id, rejection)
    before = requests.get_by_id(initial.request.id)
    competing = ApprovalRecord.model_validate({**rejection.model_dump(), "id": uuid4(),
        "reviewer_id": "another-reviewer"})
    with pytest.raises(MCDAReviewError, match="Conflicting active MCDA reviews"):
        boundary.record_review(initial.request.id, prop.id, competing)
    assert requests.get_by_id(initial.request.id) == before