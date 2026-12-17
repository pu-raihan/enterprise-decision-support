"""Prepare caller-supplied MCDA inputs, without approval or calculation.

References establish scope, not the truth or suitability of evidence. The
aggregate and review service do not provide authorization or concurrency control.
"""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum

from pydantic import Field

from backend.application.decision_request_service import (
    AggregateValidationFailure,
    DecisionRequestService,
)
from backend.application.validation_service import DecisionRequestAggregateInput
from backend.domain.common import FrozenBaseModel, UTCDateTime, UUIDValue
from backend.domain.mcda import (
    AlternativeScore,
    AlternativeScoreStatus,
    MCDACalculationMethod,
    MCDACriterion,
    MCDACriterionStatus,
    MCDAProposal,
    MCDAProposalStatus,
)
from backend.orchestration.contracts import AgentContract, ExecutionContext
from backend.orchestration.mcda_review import GovernedMCDAReview


TASK_SCOPE = "Prepare a supplied MCDA proposal"


class MCDAProposalInput(FrozenBaseModel):
    proposal_id: UUIDValue
    alternative_ids: tuple[UUIDValue, ...] = ()
    criteria: tuple[MCDACriterion, ...] = ()
    scores: tuple[AlternativeScore, ...] = ()
    calculation_method: MCDACalculationMethod
    normalization_method: str = Field(min_length=1)
    created_at_utc: UTCDateTime


class ClarificationCode(StrEnum):
    MISSING_ALTERNATIVES = "MissingAlternatives"
    MISSING_CRITERIA = "MissingCriteria"
    MISSING_SCORE_RECORD = "MissingScoreRecord"
    MISSING_SCORE = "MissingScore"


class MCDAClarification(FrozenBaseModel):
    code: ClarificationCode
    alternative_id: UUIDValue | None = None
    criterion_id: UUIDValue | None = None


class ProposalStatus(StrEnum):
    READY = "Ready"
    CLARIFICATION_REQUIRED = "ClarificationRequired"


class MCDAProposalResult(FrozenBaseModel):
    status: ProposalStatus
    proposal: MCDAProposal | None = None
    clarifications: tuple[MCDAClarification, ...] = ()
    requires_human_review: bool = True


class MCDAProposalInputError(ValueError):
    """Invalid or out-of-scope supplied proposal data, not missing data."""


class MCDAProposalAgent:
    contract = AgentContract(
        agent_id="enterprise-mcda-proposer",
        role="MCDAProposer",
        responsibility="Prepare an MCDA proposal from supplied criteria and scores",
        permitted_capabilities=("prepare_mcda_proposal",),
        permitted_tool_ids=(),
    )

    def __init__(self, decision_requests: DecisionRequestService) -> None:
        self._requests = decision_requests
        self._review = GovernedMCDAReview(decision_requests)

    def generate(self, context: ExecutionContext, input: MCDAProposalInput) -> MCDAProposalResult:
        context = ExecutionContext.model_validate(context.model_dump())
        input = MCDAProposalInput.model_validate(input.model_dump())
        if (context.agent_id != self.contract.agent_id
                or context.agent_role != self.contract.role
                or context.task_scope != TASK_SCOPE
                or not set(self.contract.permitted_capabilities).issubset(context.allowed_capabilities)):
            raise PermissionError("MCDA proposal execution is outside the agent contract")

        aggregate = DecisionRequestAggregateInput.model_validate(
            self._requests.get_by_id(context.decision_request_id).model_dump()
        )
        report = self._requests.validation_service.validate(aggregate)
        if not report.is_valid:
            raise AggregateValidationFailure(report)
        if aggregate.request.id != context.decision_request_id:
            raise MCDAProposalInputError("Aggregate request does not match execution context")
        workflows = [w for w in aggregate.workflows if w.id == context.workflow_execution_id]
        agents = [a for a in aggregate.agents if a.id == context.agent_execution_id]
        if len(workflows) != 1 or workflows[0].decision_request_id != aggregate.request.id:
            raise MCDAProposalInputError("Workflow is absent or outside the request")
        if (len(agents) != 1 or agents[0].workflow_execution_id != workflows[0].id
                or agents[0].agent_role != context.agent_role
                or agents[0].task_scope != context.task_scope):
            raise MCDAProposalInputError("Agent execution does not match the workflow and contract")

        alternative_ids = set(input.alternative_ids)
        if len(alternative_ids) != len(input.alternative_ids):
            raise MCDAProposalInputError("Duplicate alternative IDs")
        available = {a.id for a in aggregate.alternatives if a.decision_request_id == aggregate.request.id}
        if not alternative_ids.issubset(available):
            raise MCDAProposalInputError("Alternative is absent or outside the request")
        criteria = {c.id: c for c in input.criteria}
        if len(criteria) != len(input.criteria):
            raise MCDAProposalInputError("Duplicate criterion IDs")
        if any(c.proposal_id != input.proposal_id or c.status != MCDACriterionStatus.PROPOSED
               for c in input.criteria):
            raise MCDAProposalInputError("Criterion proposal linkage or status is invalid")
        if any(not Decimal(0) <= c.weight <= Decimal(1) for c in input.criteria):
            raise MCDAProposalInputError("Criterion weights must be between zero and one")
        if input.criteria and sum((c.weight for c in input.criteria), Decimal(0)) != Decimal(1):
            raise MCDAProposalInputError("Criterion weights must sum to exactly one")

        evidence_ids = {e.id for e in aggregate.evidence_records if e.decision_request_id == aggregate.request.id}
        score_ids = set()
        scores = {}
        for score in input.scores:
            key = (score.alternative_id, score.criterion_id)
            if score.id in score_ids or key in scores:
                raise MCDAProposalInputError("Duplicate score ID or alternative/criterion pair")
            score_ids.add(score.id)
            if score.proposal_id != input.proposal_id or score.alternative_id not in alternative_ids:
                raise MCDAProposalInputError("Score proposal or alternative is outside the supplied scope")
            criterion = criteria.get(score.criterion_id)
            if criterion is None:
                raise MCDAProposalInputError("Score references an absent criterion")
            refs = score.evidence_ids or ()
            if (len(set(refs)) != len(refs) or not set(refs).issubset(evidence_ids)
                    or not set(refs).issubset(context.evidence_ids)):
                raise MCDAProposalInputError("Score evidence is duplicate, absent, or outside execution scope")
            if (score.proposed_score is not None
                    and not criterion.fixed_minimum <= score.proposed_score <= criterion.fixed_maximum):
                raise MCDAProposalInputError("Score is outside its criterion's fixed scale")
            scores[key] = score

        clarifications = []
        if not input.alternative_ids:
            clarifications.append(MCDAClarification(code=ClarificationCode.MISSING_ALTERNATIVES))
        if not input.criteria:
            clarifications.append(MCDAClarification(code=ClarificationCode.MISSING_CRITERIA))
        for alternative_id in input.alternative_ids:
            for criterion in input.criteria:
                score = scores.get((alternative_id, criterion.id))
                if score is None or score.score_status == AlternativeScoreStatus.MISSING:
                    clarifications.append(MCDAClarification(
                        code=ClarificationCode.MISSING_SCORE_RECORD if score is None else ClarificationCode.MISSING_SCORE,
                        alternative_id=alternative_id, criterion_id=criterion.id,
                    ))
        if clarifications:
            return MCDAProposalResult(status=ProposalStatus.CLARIFICATION_REQUIRED, clarifications=tuple(clarifications))

        proposal = MCDAProposal(
            id=input.proposal_id, decision_request_id=aggregate.request.id,
            agent_execution_id=context.agent_execution_id, workflow_execution_id=context.workflow_execution_id,
            status=MCDAProposalStatus.PROPOSED, calculation_method=input.calculation_method,
            normalization_method=input.normalization_method, proposed_weight_sum=Decimal(1),
            created_at_utc=input.created_at_utc, criteria=input.criteria, alternative_scores=input.scores,
        )
        candidate = DecisionRequestAggregateInput.model_validate({
            **aggregate.model_dump(), "mcda_proposals": (*aggregate.mcda_proposals, proposal),
        })
        report = self._requests.validation_service.validate(candidate)
        if not report.is_valid:
            raise AggregateValidationFailure(report)
        return MCDAProposalResult(status=ProposalStatus.READY, proposal=proposal)

    def submit(self, context: ExecutionContext, input: MCDAProposalInput) -> MCDAProposalResult:
        result = self.generate(context, input)
        if result.proposal is None:
            return result
        proposal = self._review.submit_proposal(context.decision_request_id, result.proposal)
        return MCDAProposalResult(status=ProposalStatus.READY, proposal=proposal)