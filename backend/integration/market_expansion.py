from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from backend.domain.decision import DecisionRequest
from backend.domain.evidence import EvidenceRecord
from backend.domain.market_expansion import (
    CompetitorObservation,
    EstimatedEntryCost,
    MarketAssumption,
    MarketExpansionDetails,
    PartnershipInformation,
    TargetMarket,
)
from backend.integration._lookup import first_duplicate_occurrences, index_by_first_id
from backend.integration.validation import (
    IntegrationValidationIssue,
    IntegrationValidationReport,
)


MARKET_EXPANSION_CATEGORY = "market_expansion"

REQUEST_DETAILS = "DecisionRequest-to-MarketExpansionDetails"
DETAILS_TARGET_MARKET = "MarketExpansionDetails-to-TargetMarket"
DETAILS_ASSUMPTION = "MarketExpansionDetails-to-MarketAssumption"
ASSUMPTION_TARGET_MARKET = "MarketAssumption-to-TargetMarket"
TARGET_COMPETITOR = "TargetMarket-to-CompetitorObservation"
TARGET_PARTNERSHIP = "TargetMarket-to-PartnershipInformation"
TARGET_ENTRY_COST = "TargetMarket-to-EstimatedEntryCost"
TARGET_EVIDENCE = "TargetMarket-to-EvidenceRecord"
ASSUMPTION_EVIDENCE = "MarketAssumption-to-EvidenceRecord"
COMPETITOR_EVIDENCE = "CompetitorObservation-to-EvidenceRecord"
PARTNERSHIP_EVIDENCE = "PartnershipInformation-to-EvidenceRecord"
ENTRY_COST_EVIDENCE = "EstimatedEntryCost-to-EvidenceRecord"

_ENTITY_LABELS = {
    "TargetMarket": "target market",
    "MarketAssumption": "market assumption",
    "CompetitorObservation": "competitor observation",
    "PartnershipInformation": "partnership information",
    "EstimatedEntryCost": "estimated entry cost",
}


def validate_market_expansion(
    request: DecisionRequest,
    details: tuple[MarketExpansionDetails, ...],
    target_markets: tuple[TargetMarket, ...],
    assumptions: tuple[MarketAssumption, ...],
    competitor_observations: tuple[CompetitorObservation, ...],
    partnerships: tuple[PartnershipInformation, ...],
    entry_costs: tuple[EstimatedEntryCost, ...],
    evidence_records: tuple[EvidenceRecord, ...],
) -> IntegrationValidationReport:
    issues: list[IntegrationValidationIssue] = []

    details_by_id = index_by_first_id(details)
    target_by_id = index_by_first_id(target_markets)
    evidence_ids = frozenset(evidence.id for evidence in evidence_records)

    # 1. Request-to-details: ownership, duplicates, cardinality and category.
    for record in details:
        if record.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=REQUEST_DETAILS,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="MarketExpansionDetails",
                target_entity_id=record.id,
                explanation="The market-expansion details reference a different decision request.",
            ))

    for record in first_duplicate_occurrences(details):
        issues.append(IntegrationValidationIssue(
            relationship=REQUEST_DETAILS,
            source_entity_type="DecisionRequest",
            source_entity_id=request.id,
            target_entity_type="MarketExpansionDetails",
            target_entity_id=record.id,
            explanation="Multiple supplied market-expansion details use the same details ID.",
        ))

    matching_details = tuple(
        record for record in details
        if record.decision_request_id == request.id
    )

    if request.category_id == MARKET_EXPANSION_CATEGORY and not matching_details:
        issues.append(IntegrationValidationIssue(
            relationship=REQUEST_DETAILS,
            source_entity_type="DecisionRequest",
            source_entity_id=request.id,
            target_entity_type="MarketExpansionDetails",
            target_entity_id=None,
            explanation="A market-expansion decision request requires market-expansion details belonging to the supplied request.",
        ))

    if matching_details:
        first_matching_id = matching_details[0].id
        reported_extra_ids: set[object] = set()
        for record in matching_details[1:]:
            if record.id != first_matching_id and record.id not in reported_extra_ids:
                reported_extra_ids.add(record.id)
                issues.append(IntegrationValidationIssue(
                    relationship=REQUEST_DETAILS,
                    source_entity_type="DecisionRequest",
                    source_entity_id=request.id,
                    target_entity_type="MarketExpansionDetails",
                    target_entity_id=record.id,
                    explanation="Multiple market-expansion details belong to the supplied decision request.",
                ))

    for record in matching_details:
        if record.category_id != request.category_id:
            issues.append(IntegrationValidationIssue(
                relationship=REQUEST_DETAILS,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="MarketExpansionDetails",
                target_entity_id=record.id,
                explanation="The market-expansion details category differs from the decision request category.",
            ))

    # 2. Details-to-target-market references, duplicates and cardinality.
    for target in target_markets:
        parent = details_by_id.get(target.market_expansion_details_id)
        if parent is None:
            issues.append(IntegrationValidationIssue(
                relationship=DETAILS_TARGET_MARKET,
                source_entity_type="TargetMarket",
                source_entity_id=target.id,
                target_entity_type="MarketExpansionDetails",
                target_entity_id=target.market_expansion_details_id,
                explanation="The target market references market-expansion details absent from the supplied details collection.",
            ))
        elif parent.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=DETAILS_TARGET_MARKET,
                source_entity_type="TargetMarket",
                source_entity_id=target.id,
                target_entity_type="MarketExpansionDetails",
                target_entity_id=target.market_expansion_details_id,
                explanation="The target market references market-expansion details outside the supplied request's scope.",
            ))

    for target in first_duplicate_occurrences(target_markets):
        issues.append(IntegrationValidationIssue(
            relationship=DETAILS_TARGET_MARKET,
            source_entity_type="MarketExpansionDetails",
            source_entity_id=target.market_expansion_details_id,
            target_entity_type="TargetMarket",
            target_entity_id=target.id,
            explanation="Multiple supplied target markets use the same target-market ID.",
        ))

    referenced_details_ids = frozenset(
        target.market_expansion_details_id for target in target_markets
    )
    checked_details_ids: set[object] = set()
    for record in matching_details:
        if record.id in checked_details_ids:
            continue
        checked_details_ids.add(record.id)
        if record.id not in referenced_details_ids:
            issues.append(IntegrationValidationIssue(
                relationship=DETAILS_TARGET_MARKET,
                source_entity_type="MarketExpansionDetails",
                source_entity_id=record.id,
                target_entity_type="TargetMarket",
                target_entity_id=None,
                explanation="Market-expansion details require at least one supplied target market.",
            ))

    # 3. Details-to-assumption and assumption-to-target-market references.
    for assumption in assumptions:
        parent = details_by_id.get(assumption.market_expansion_details_id)
        if parent is None:
            issues.append(IntegrationValidationIssue(
                relationship=DETAILS_ASSUMPTION,
                source_entity_type="MarketAssumption",
                source_entity_id=assumption.id,
                target_entity_type="MarketExpansionDetails",
                target_entity_id=assumption.market_expansion_details_id,
                explanation="The market assumption references market-expansion details absent from the supplied details collection.",
            ))
        elif parent.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=DETAILS_ASSUMPTION,
                source_entity_type="MarketAssumption",
                source_entity_id=assumption.id,
                target_entity_type="MarketExpansionDetails",
                target_entity_id=assumption.market_expansion_details_id,
                explanation="The market assumption references market-expansion details outside the supplied request's scope.",
            ))

        if assumption.target_market_id is None:
            continue

        assumption_target = target_by_id.get(assumption.target_market_id)
        if assumption_target is None:
            issues.append(IntegrationValidationIssue(
                relationship=ASSUMPTION_TARGET_MARKET,
                source_entity_type="MarketAssumption",
                source_entity_id=assumption.id,
                target_entity_type="TargetMarket",
                target_entity_id=assumption.target_market_id,
                explanation="The market assumption references a target market absent from the supplied target-market collection.",
            ))
        elif assumption_target.market_expansion_details_id != assumption.market_expansion_details_id:
            issues.append(IntegrationValidationIssue(
                relationship=ASSUMPTION_TARGET_MARKET,
                source_entity_type="MarketAssumption",
                source_entity_id=assumption.id,
                target_entity_type="TargetMarket",
                target_entity_id=assumption.target_market_id,
                explanation="The market assumption and its target market reference different market-expansion details.",
            ))

    for assumption in first_duplicate_occurrences(assumptions):
        issues.append(IntegrationValidationIssue(
            relationship=DETAILS_ASSUMPTION,
            source_entity_type="MarketExpansionDetails",
            source_entity_id=assumption.market_expansion_details_id,
            target_entity_type="MarketAssumption",
            target_entity_id=assumption.id,
            explanation="Multiple supplied market assumptions use the same assumption ID.",
        ))

    # 4. Target-market children: competitor observations.
    for competitor in competitor_observations:
        if competitor.target_market_id not in target_by_id:
            issues.append(IntegrationValidationIssue(
                relationship=TARGET_COMPETITOR,
                source_entity_type="CompetitorObservation",
                source_entity_id=competitor.id,
                target_entity_type="TargetMarket",
                target_entity_id=competitor.target_market_id,
                explanation="The competitor observation references a target market absent from the supplied target-market collection.",
            ))

    for competitor in first_duplicate_occurrences(competitor_observations):
        issues.append(IntegrationValidationIssue(
            relationship=TARGET_COMPETITOR,
            source_entity_type="TargetMarket",
            source_entity_id=competitor.target_market_id,
            target_entity_type="CompetitorObservation",
            target_entity_id=competitor.id,
            explanation="Multiple supplied competitor observations use the same observation ID.",
        ))

    # 5. Target-market children: partnership information.
    for partnership in partnerships:
        if partnership.target_market_id not in target_by_id:
            issues.append(IntegrationValidationIssue(
                relationship=TARGET_PARTNERSHIP,
                source_entity_type="PartnershipInformation",
                source_entity_id=partnership.id,
                target_entity_type="TargetMarket",
                target_entity_id=partnership.target_market_id,
                explanation="The partnership information references a target market absent from the supplied target-market collection.",
            ))

    for partnership in first_duplicate_occurrences(partnerships):
        issues.append(IntegrationValidationIssue(
            relationship=TARGET_PARTNERSHIP,
            source_entity_type="TargetMarket",
            source_entity_id=partnership.target_market_id,
            target_entity_type="PartnershipInformation",
            target_entity_id=partnership.id,
            explanation="Multiple supplied partnership records use the same partnership ID.",
        ))

    # 6. Target-market children: estimated entry costs.
    for cost in entry_costs:
        if cost.target_market_id not in target_by_id:
            issues.append(IntegrationValidationIssue(
                relationship=TARGET_ENTRY_COST,
                source_entity_type="EstimatedEntryCost",
                source_entity_id=cost.id,
                target_entity_type="TargetMarket",
                target_entity_id=cost.target_market_id,
                explanation="The estimated entry cost references a target market absent from the supplied target-market collection.",
            ))

    for cost in first_duplicate_occurrences(entry_costs):
        issues.append(IntegrationValidationIssue(
            relationship=TARGET_ENTRY_COST,
            source_entity_type="TargetMarket",
            source_entity_id=cost.target_market_id,
            target_entity_type="EstimatedEntryCost",
            target_entity_id=cost.id,
            explanation="Multiple supplied estimated entry costs use the same cost ID.",
        ))

    # 7. Evidence references; resolution only, with no same-request restriction.
    def check_evidence(
        relationship: str,
        source_type: str,
        source_id: UUID,
        referenced_ids: Iterable[UUID] | None,
    ) -> None:
        if referenced_ids is None:
            return
        for evidence_id in referenced_ids:
            if evidence_id not in evidence_ids:
                issues.append(IntegrationValidationIssue(
                    relationship=relationship,
                    source_entity_type=source_type,
                    source_entity_id=source_id,
                    target_entity_type="EvidenceRecord",
                    target_entity_id=evidence_id,
                    explanation=f"The {_ENTITY_LABELS[source_type]} references evidence absent from the supplied evidence collection.",
                ))

    for target in target_markets:
        check_evidence(TARGET_EVIDENCE, "TargetMarket", target.id, target.source_evidence_ids)

    for assumption in assumptions:
        check_evidence(ASSUMPTION_EVIDENCE, "MarketAssumption", assumption.id, assumption.evidence_ids)

    for competitor in competitor_observations:
        check_evidence(COMPETITOR_EVIDENCE, "CompetitorObservation", competitor.id, competitor.evidence_ids)

    for partnership in partnerships:
        check_evidence(PARTNERSHIP_EVIDENCE, "PartnershipInformation", partnership.id, partnership.evidence_ids)

    for cost in entry_costs:
        check_evidence(ENTRY_COST_EVIDENCE, "EstimatedEntryCost", cost.id, cost.evidence_ids)
        if cost.calculated_from is not None:
            check_evidence(
                ENTRY_COST_EVIDENCE,
                "EstimatedEntryCost",
                cost.id,
                tuple(
                    reference.evidence_id
                    for reference in cost.calculated_from
                    if reference.evidence_id is not None
                ),
            )

    return IntegrationValidationReport(issues=tuple(issues))
