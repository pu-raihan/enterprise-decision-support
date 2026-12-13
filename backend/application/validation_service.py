from __future__ import annotations

from backend.domain.common import FrozenBaseModel
from backend.domain.decision import (
    DecisionContext,
    DecisionRequest,
    RiskRecord,
    StrategicAlternative,
)
from backend.domain.evidence import EvidenceRecord
from backend.domain.human_decision import FinalHumanDecision
from backend.domain.market_expansion import (
    CompetitorObservation,
    EstimatedEntryCost,
    MarketAssumption,
    MarketExpansionDetails,
    PartnershipInformation,
    TargetMarket,
)
from backend.domain.mcda import (
    ApprovedMCDA,
    HumanMCDARevision,
    MCDAProposal,
    MCDAResult,
)
from backend.domain.recommendation import DecisionRecommendation
from backend.domain.workflow import (
    AgentExecution,
    ApprovalRecord,
    ToolCallEvent,
    WorkflowExecution,
)
from backend.integration.alternative_provenance import validate_alternative_source_executions
from backend.integration.approval_graph import validate_approval_graph
from backend.integration.decision_core import validate_decision_core
from backend.integration.evidence_risk import validate_evidence_and_risks
from backend.integration.market_expansion import validate_market_expansion
from backend.integration.mcda_provenance import validate_mcda_provenance
from backend.integration.recommendation_decision import validate_recommendation_decision
from backend.integration.validation import (
    IntegrationValidationIssue,
    IntegrationValidationReport,
)
from backend.integration.workflow_graph import validate_workflow_graph


class DecisionRequestAggregateInput(FrozenBaseModel):
    """Immutable, in-memory collections composing one DecisionRequest aggregate."""

    request: DecisionRequest
    contexts: tuple[DecisionContext, ...] = ()
    alternatives: tuple[StrategicAlternative, ...] = ()
    evidence_records: tuple[EvidenceRecord, ...] = ()
    risks: tuple[RiskRecord, ...] = ()
    workflows: tuple[WorkflowExecution, ...] = ()
    agents: tuple[AgentExecution, ...] = ()
    tool_calls: tuple[ToolCallEvent, ...] = ()
    approvals: tuple[ApprovalRecord, ...] = ()
    market_expansion_details: tuple[MarketExpansionDetails, ...] = ()
    target_markets: tuple[TargetMarket, ...] = ()
    market_assumptions: tuple[MarketAssumption, ...] = ()
    competitor_observations: tuple[CompetitorObservation, ...] = ()
    partnerships: tuple[PartnershipInformation, ...] = ()
    entry_costs: tuple[EstimatedEntryCost, ...] = ()
    mcda_proposals: tuple[MCDAProposal, ...] = ()
    mcda_revisions: tuple[HumanMCDARevision, ...] = ()
    approved_mcdas: tuple[ApprovedMCDA, ...] = ()
    mcda_results: tuple[MCDAResult, ...] = ()
    recommendations: tuple[DecisionRecommendation, ...] = ()
    final_decisions: tuple[FinalHumanDecision, ...] = ()


class AggregateValidationService:
    """Coordinates existing integration validators for one aggregate input."""

    def validate(self, aggregate: DecisionRequestAggregateInput) -> IntegrationValidationReport:
        issues: list[IntegrationValidationIssue] = []

        issues.extend(validate_decision_core(
            aggregate.request,
            aggregate.contexts,
            aggregate.alternatives,
        ).issues)

        issues.extend(validate_evidence_and_risks(
            aggregate.request,
            aggregate.evidence_records,
            aggregate.risks,
        ).issues)

        issues.extend(validate_workflow_graph(
            aggregate.request,
            aggregate.workflows,
            aggregate.agents,
            aggregate.tool_calls,
        ).issues)

        issues.extend(validate_approval_graph(
            aggregate.request,
            aggregate.workflows,
            aggregate.approvals,
        ).issues)

        issues.extend(validate_alternative_source_executions(
            aggregate.request,
            aggregate.alternatives,
            aggregate.workflows,
            aggregate.agents,
        ).issues)

        issues.extend(validate_market_expansion(
            aggregate.request,
            aggregate.market_expansion_details,
            aggregate.target_markets,
            aggregate.market_assumptions,
            aggregate.competitor_observations,
            aggregate.partnerships,
            aggregate.entry_costs,
            aggregate.evidence_records,
        ).issues)

        issues.extend(validate_mcda_provenance(
            aggregate.request,
            aggregate.alternatives,
            aggregate.workflows,
            aggregate.agents,
            aggregate.approvals,
            aggregate.mcda_proposals,
            aggregate.mcda_revisions,
            aggregate.approved_mcdas,
            aggregate.mcda_results,
        ).issues)

        issues.extend(validate_recommendation_decision(
            aggregate.request,
            aggregate.alternatives,
            aggregate.workflows,
            aggregate.evidence_records,
            aggregate.risks,
            aggregate.mcda_results,
            aggregate.approved_mcdas,
            aggregate.approvals,
            aggregate.recommendations,
            aggregate.final_decisions,
        ).issues)

        return IntegrationValidationReport(issues=tuple(issues))
