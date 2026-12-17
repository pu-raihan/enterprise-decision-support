"""Governed MCDA review boundary with canonical snapshot binding.

Approval records are explicitly supplied domain data, not authenticated
reviewer identities. Canonical hashes detect mismatches and post-review value
changes; they do not provide authorization or concurrency control.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID

from backend.application.decision_request_service import (
    AggregateValidationFailure,
    DecisionRequestService,
)
from backend.application.validation_service import DecisionRequestAggregateInput
from backend.calculations.mcda_engine import (
    DeterministicMCDAEngine,
    InMemoryApprovedMCDAResolver,
)
from backend.domain.mcda import (
    AlternativeScoreStatus,
    ApprovedMCDA,
    ApprovedMCDAStatus,
    MCDACalculationMethod,
    ApprovedNormalizationMethod,
    HumanMCDARevision,
    HumanMCDARevisionStatus,
    MCDAProposal,
    MCDAProposalStatus,
    MCDAResult,
)
from backend.domain.workflow import (
    AgentExecution,
    ApprovalAction,
    ApprovalCheckpoint,
    ApprovalRecord,
    ApprovalRecordStatus,
    WorkflowExecution,
    ApprovalSnapshotEntry,
    ApprovedSnapshot,
)
from backend.orchestration.mcda_binding import (
    SNAPSHOT_VALUE_KEY,
    approved_input_hash,
    approval_snapshot_hash,
    bound_approved_values,
)


class MCDAReviewError(ValueError):
    """The supplied records do not satisfy this review boundary."""


class MCDAApprovalBindingUnsupportedError(MCDAReviewError):
    """The schema cannot verify an approval-to-snapshot value binding."""


def _validated(record):
    # Nested mutable records and model_copy(update=...) can bypass validation.
    return type(record).model_validate(record.model_dump())


def _one(records, record_id, label):
    matches = [item for item in records if item.id == record_id]
    if len(matches) != 1:
        raise MCDAReviewError(f"Expected exactly one {label} for {record_id}")
    return matches[0]


def _append_new(records, record, label):
    if any(item.id == record.id for item in records):
        raise MCDAReviewError(f"Duplicate {label} ID")
    return records + (record,)


def _validate_weights(criteria, label: str) -> None:
    for criterion in criteria:
        if criterion.weight < 0 or criterion.weight > 1:
            raise MCDAReviewError(f"{label} criterion weights must each be within [0, 1]")


def _validate_score_evidence(aggregate, request_id: UUID, revision, snapshot) -> None:
    evidence_by_id = {}
    for record in aggregate.evidence_records:
        evidence_by_id.setdefault(record.id, []).append(record)

    provided_scores = []
    if revision is not None:
        provided_scores.extend(
            (score.missing_score, score.evidence_ids) for score in revision.alternative_scores
        )
    if snapshot is not None:
        provided_scores.extend(
            (score.score_status == AlternativeScoreStatus.MISSING, score.evidence_ids)
            for score in snapshot.alternative_scores
        )

    for missing, evidence_ids in provided_scores:
        if missing and not evidence_ids:
            continue
        if not missing and not evidence_ids:
            raise MCDAReviewError("Provided score requires resolvable evidence")
        for evidence_id in evidence_ids or ():
            matches = evidence_by_id.get(evidence_id, ())
            if len(matches) != 1 or matches[0].decision_request_id != request_id:
                raise MCDAReviewError("Score evidence must resolve exactly once in this request")


def _include_provenance(records, record, label):
    if record is None:
        return records
    record = _validated(record)
    matches = [item for item in records if item.id == record.id]
    if matches:
        if len(matches) != 1 or matches[0] != record:
            raise MCDAReviewError(f"Conflicting {label} ID")
        return records
    return records + (record,)


def _revision_matches(revision: HumanMCDARevision, snapshot: ApprovedMCDA) -> None:
    if (revision.calculation_method != snapshot.calculation_method
            or revision.normalization_method != snapshot.normalization_method):
        raise MCDAReviewError("Revision and approved calculation methods differ")
    revision_criteria = {
        item.criterion_key: item.model_dump(exclude={"id", "revision_id"})
        for item in revision.criteria
    }
    approved_criteria = {item.criterion_key: item.model_dump() for item in snapshot.criteria}
    if revision_criteria != approved_criteria:
        raise MCDAReviewError("Revision and approved criteria differ")
    revision_scores = {
        (item.alternative_id, item.criterion_key): (
            item.revised_score,
            AlternativeScoreStatus.MISSING if item.missing_score else AlternativeScoreStatus.PROVIDED,
            item.evidence_ids, item.rationale,
        )
        for item in revision.alternative_scores
    }
    approved_scores = {
        (item.alternative_id, item.criterion_key): (
            item.approved_score, item.score_status, item.evidence_ids, item.rationale,
        )
        for item in snapshot.alternative_scores
    }
    if revision_scores != approved_scores:
        raise MCDAReviewError("Revision and approved scores differ")


def _proposal_matches_snapshot(proposal: MCDAProposal, snapshot: ApprovedMCDA) -> None:
    """Direct approval may freeze a proposal only when every supplied value maps exactly."""
    if proposal.calculation_method != snapshot.calculation_method:
        raise MCDAReviewError("Proposal and approved calculation methods differ")
    if proposal.normalization_method not in {"FixedScale0To1", "ApprovedFixedScale0To1"}:
        raise MCDAReviewError("Proposal normalization method cannot be mapped to approved normalization")
    if len(proposal.criteria) != len(snapshot.criteria):
        raise MCDAReviewError("Direct approval criteria differ from proposal")

    criterion_key_by_id: dict[UUID, str] = {}
    for proposed, approved in zip(proposal.criteria, snapshot.criteria, strict=True):
        if (
            proposed.name != approved.name
            or proposed.description != approved.description
            or proposed.direction != approved.direction
            or proposed.weight != approved.weight
            or proposed.fixed_minimum != approved.fixed_minimum
            or proposed.fixed_maximum != approved.fixed_maximum
            or proposed.status.value != "Proposed"
            or proposed.scale.strip().lower() not in {"fixed", "fixedscale0to1", "approvedfixedscale0to1"}
            or approved.scale_validity_status != "Valid"
        ):
            raise MCDAReviewError("Direct approval criteria differ from proposal")
        criterion_key_by_id[proposed.id] = approved.criterion_key

    proposed_alternatives = {score.alternative_id for score in proposal.alternative_scores}
    if not proposed_alternatives or proposed_alternatives != set(snapshot.alternative_ids):
        raise MCDAReviewError("Direct approval alternative universe differs from proposal")
    proposed_scores = {
        (score.alternative_id, criterion_key_by_id[score.criterion_id]): (
            score.proposed_score,
            score.score_status,
            score.evidence_ids or (),
            score.rationale,
        )
        for score in proposal.alternative_scores
    }
    approved_scores = {
        (score.alternative_id, score.criterion_key): (
            score.approved_score,
            score.score_status,
            score.evidence_ids,
            score.rationale,
        )
        for score in snapshot.alternative_scores
    }
    if proposed_scores != approved_scores:
        raise MCDAReviewError("Direct approval scores differ from proposal")


def _check_review(request_id: UUID, proposal: MCDAProposal, approval: ApprovalRecord,
                  revision: HumanMCDARevision | None, snapshot: ApprovedMCDA | None) -> None:
    if proposal.decision_request_id != request_id or approval.decision_request_id != request_id:
        raise MCDAReviewError("Request linkage differs")
    if approval.checkpoint != ApprovalCheckpoint.MCDA_APPROVAL or approval.status != ApprovalRecordStatus.ACTIVE:
        raise MCDAReviewError("Review requires an active MCDA approval checkpoint")
    if approval.workflow_execution_id is not None and approval.workflow_execution_id != proposal.workflow_execution_id:
        raise MCDAReviewError("Approval and proposal workflows differ")
    target_type, target_id = ("ApprovedMCDA", snapshot.id) if snapshot else ("MCDAProposal", proposal.id)
    if approval.target_entity_type != target_type or approval.target_entity_id != target_id:
        raise MCDAReviewError("Approval target does not match the reviewed record")
    if snapshot is None:
        if revision is not None:
            raise MCDAReviewError("A revision requires an approved snapshot")
        return
    if approval.action != ApprovalAction.APPROVE:
        raise MCDAReviewError("A snapshot requires an Approve action")
    if proposal.status != MCDAProposalStatus.PROPOSED:
        raise MCDAReviewError("Proposal is not Proposed")
    if snapshot.status != ApprovedMCDAStatus.APPROVED:
        raise MCDAReviewError("Snapshot is not Approved")
    if (snapshot.decision_request_id != request_id or snapshot.source_proposal_id != proposal.id
            or snapshot.approval_record_id != approval.id):
        raise MCDAReviewError("Approved snapshot linkage differs")
    if (snapshot.reviewer_id, snapshot.reviewer_role) != (approval.reviewer_id, approval.reviewer_role):
        raise MCDAReviewError("Approved snapshot reviewer differs from approval")
    if snapshot.revision_id != (revision.id if revision is not None else None):
        raise MCDAReviewError("Approved snapshot revision linkage differs")
    if revision is not None:
        if (revision.status != HumanMCDARevisionStatus.ACTIVE
                or revision.source_proposal_id != proposal.id
                or revision.approval_record_id != approval.id):
            raise MCDAReviewError("Revision status or linkage differs")
        _revision_matches(revision, snapshot)


class GovernedMCDAReview:
    """Store caller-supplied material and calculate only from accepted snapshots."""

    def __init__(self, decision_requests: DecisionRequestService) -> None:
        self._requests = decision_requests

    def _load(self, request_id: UUID) -> DecisionRequestAggregateInput:
        aggregate = DecisionRequestAggregateInput.model_validate(
            self._requests.get_by_id(request_id).model_dump()
        )
        report = self._requests.validation_service.validate(aggregate)
        if not report.is_valid:
            raise AggregateValidationFailure(report)
        return aggregate

    def _replace(self, request_id: UUID, aggregate: DecisionRequestAggregateInput, **changes):
        data = aggregate.model_dump()
        data.update(changes)
        updated = DecisionRequestAggregateInput.model_validate(data)
        return self._requests.replace_aggregate(request_id, updated)

    def submit_proposal(
        self, request_id: UUID, proposal: MCDAProposal, *,
        workflow: WorkflowExecution | None = None, agent: AgentExecution | None = None,
    ) -> MCDAProposal:
        aggregate = self._load(request_id)
        proposal = _validated(proposal)
        if proposal.decision_request_id != request_id:
            raise MCDAReviewError("Proposal belongs to another request")
        _validate_weights(proposal.criteria, "Proposal")
        workflows = _include_provenance(aggregate.workflows, workflow, "workflow")
        agents = _include_provenance(aggregate.agents, agent, "agent")
        proposals = _append_new(aggregate.mcda_proposals, proposal, "proposal")
        stored = self._replace(request_id, aggregate, workflows=workflows, agents=agents,
                               mcda_proposals=proposals)
        return _one(stored.mcda_proposals, proposal.id, "proposal").model_copy(deep=True)

    def record_review(
        self, request_id: UUID, proposal_id: UUID, approval: ApprovalRecord, *,
        revision: HumanMCDARevision | None = None, snapshot: ApprovedMCDA | None = None,
    ) -> ApprovalRecord:
        aggregate = self._load(request_id)
        proposal = _one(aggregate.mcda_proposals, proposal_id, "proposal")
        approval = _validated(approval)
        revision = _validated(revision) if revision is not None else None
        snapshot = _validated(snapshot) if snapshot is not None else None
        if snapshot is not None:
            _validate_weights(snapshot.criteria, "Approved snapshot")
        if revision is not None:
            _validate_weights(revision.criteria, "Human revision")
        _check_review(request_id, proposal, approval, revision, snapshot)
        _validate_score_evidence(aggregate, request_id, revision, snapshot)
        if approval.action == ApprovalAction.REJECT:
            if revision is not None or snapshot is not None:
                raise MCDAReviewError("Rejected reviews cannot include revisions or approved snapshots")
        elif snapshot is None:
            raise MCDAApprovalBindingUnsupportedError(
                "Only rejection can be recorded without an approved snapshot"
            )
        else:
            if approval.action != ApprovalAction.APPROVE:
                raise MCDAReviewError("An approved snapshot requires an Approve action")
            if revision is None:
                _proposal_matches_snapshot(proposal, snapshot)
            else:
                _revision_matches(revision, snapshot)
            if snapshot.input_hash != approved_input_hash(snapshot):
                raise MCDAApprovalBindingUnsupportedError(
                    "ApprovedMCDA input_hash does not match canonical approved inputs"
                )
            if approval.approved_values != bound_approved_values(snapshot):
                raise MCDAApprovalBindingUnsupportedError(
                    "ApprovalRecord.approved_values does not bind canonical approved inputs"
                )
            if approval.snapshot_hash != approval_snapshot_hash(snapshot, approval):
                raise MCDAApprovalBindingUnsupportedError(
                    "ApprovalRecord.snapshot_hash does not match the canonical approval envelope"
                )
        approvals = _append_new(aggregate.approvals, approval, "approval")
        conflicting_reviews = [
            item for item in aggregate.approvals
            if item.status == ApprovalRecordStatus.ACTIVE
            and item.checkpoint == ApprovalCheckpoint.MCDA_APPROVAL
            and item.target_entity_type == "MCDAProposal"
            and item.target_entity_id == proposal.id
        ]
        if conflicting_reviews:
            raise MCDAReviewError("Conflicting active MCDA reviews already exist for this proposal")
        revisions = aggregate.mcda_revisions
        snapshots = aggregate.approved_mcdas
        if revision is not None:
            revisions = _append_new(revisions, revision, "revision")
        if snapshot is not None:
            snapshots = _append_new(snapshots, snapshot, "snapshot")
        stored = self._replace(request_id, aggregate, approvals=approvals,
                               mcda_revisions=revisions, approved_mcdas=snapshots)
        return _one(stored.approvals, approval.id, "approval").model_copy(deep=True)

    def calculate(
        self, request_id: UUID, approved_mcda_id: UUID, *, result_id: UUID,
        calculated_at_utc: datetime,
    ) -> MCDAResult:
        aggregate = self._load(request_id)
        snapshot = _one(aggregate.approved_mcdas, approved_mcda_id, "snapshot")
        proposal = _one(aggregate.mcda_proposals, snapshot.source_proposal_id, "proposal")
        approval = _one(aggregate.approvals, snapshot.approval_record_id, "approval")
        revision = (
            _one(aggregate.mcda_revisions, snapshot.revision_id, "revision")
            if snapshot.revision_id is not None else None
        )
        _check_review(request_id, proposal, approval, revision, snapshot)
        _validate_score_evidence(aggregate, request_id, revision, snapshot)
        if snapshot.input_hash != approved_input_hash(snapshot):
            raise MCDAApprovalBindingUnsupportedError("ApprovedMCDA input hash is not canonical")
        if approval.approved_values != bound_approved_values(snapshot):
            raise MCDAApprovalBindingUnsupportedError("Approval values do not bind this snapshot")
        if approval.snapshot_hash != approval_snapshot_hash(snapshot, approval):
            raise MCDAApprovalBindingUnsupportedError("Approval envelope hash is not canonical")
        if revision is None:
            _proposal_matches_snapshot(proposal, snapshot)
        else:
            _revision_matches(revision, snapshot)
        if any(
            item.id == result_id or item.approved_mcda_id == snapshot.id
            for item in aggregate.mcda_results
        ):
            raise MCDAReviewError("Duplicate result ID or snapshot calculation")
        engine = DeterministicMCDAEngine(
            InMemoryApprovedMCDAResolver({snapshot.id: snapshot}),
            id_factory=lambda: result_id,
            timestamp_factory=lambda: calculated_at_utc,
        )
        result = engine.calculate(snapshot.id)
        stored = self._replace(
            request_id,
            aggregate,
            mcda_results=aggregate.mcda_results + (result,),
        )
        return _one(stored.mcda_results, result.id, "result").model_copy(deep=True)