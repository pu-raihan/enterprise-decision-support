from __future__ import annotations

from collections import Counter

from backend.domain.decision import DecisionRequest, RiskRecord
from backend.domain.evidence import EvidenceRecord
from backend.integration.validation import (
    IntegrationValidationIssue,
    IntegrationValidationReport,
)


EVIDENCE_RELATIONSHIP = "DecisionRequest-to-EvidenceRecord"
SUPERSESSION_RELATIONSHIP = "EvidenceRecord-Supersedes-EvidenceRecord"
RISK_RELATIONSHIP = "DecisionRequest-to-RiskRecord"
RISK_EVIDENCE_RELATIONSHIP = "RiskRecord-to-EvidenceRecord"


def validate_evidence_and_risks(
    request: DecisionRequest,
    evidence_records: tuple[EvidenceRecord, ...],
    risks: tuple[RiskRecord, ...],
) -> IntegrationValidationReport:
    issues: list[IntegrationValidationIssue] = []

    for evidence in evidence_records:
        if evidence.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=EVIDENCE_RELATIONSHIP,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="EvidenceRecord",
                target_entity_id=evidence.id,
                explanation="The evidence record references a different decision request.",
            ))

    evidence_id_counts = Counter(evidence.id for evidence in evidence_records)
    duplicated_evidence_ids = (
        evidence_id
        for evidence_id, count in evidence_id_counts.items()
        if count > 1
    )
    for duplicated_id in sorted(duplicated_evidence_ids, key=str):
        issues.append(IntegrationValidationIssue(
            relationship=EVIDENCE_RELATIONSHIP,
            source_entity_type="DecisionRequest",
            source_entity_id=request.id,
            target_entity_type="EvidenceRecord",
            target_entity_id=duplicated_id,
            explanation="Multiple supplied evidence records use the same evidence ID.",
        ))

    evidence_ids = frozenset(evidence_id_counts)
    for evidence in evidence_records:
        if evidence.supersedes_id is not None and evidence.supersedes_id not in evidence_ids:
            issues.append(IntegrationValidationIssue(
                relationship=SUPERSESSION_RELATIONSHIP,
                source_entity_type="EvidenceRecord",
                source_entity_id=evidence.id,
                target_entity_type="EvidenceRecord",
                target_entity_id=evidence.supersedes_id,
                explanation="The evidence supersession target is absent from the supplied evidence collection.",
            ))

    for risk in risks:
        if risk.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=RISK_RELATIONSHIP,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="RiskRecord",
                target_entity_id=risk.id,
                explanation="The risk record references a different decision request.",
            ))

    risk_id_counts = Counter(risk.id for risk in risks)
    duplicated_risk_ids = (
        risk_id
        for risk_id, count in risk_id_counts.items()
        if count > 1
    )
    for duplicated_id in sorted(duplicated_risk_ids, key=str):
        issues.append(IntegrationValidationIssue(
            relationship=RISK_RELATIONSHIP,
            source_entity_type="DecisionRequest",
            source_entity_id=request.id,
            target_entity_type="RiskRecord",
            target_entity_id=duplicated_id,
            explanation="Multiple supplied risk records use the same risk ID.",
        ))

    for risk in risks:
        if risk.evidence_ids is None:
            continue
        for evidence_id in risk.evidence_ids:
            if evidence_id not in evidence_ids:
                issues.append(IntegrationValidationIssue(
                    relationship=RISK_EVIDENCE_RELATIONSHIP,
                    source_entity_type="RiskRecord",
                    source_entity_id=risk.id,
                    target_entity_type="EvidenceRecord",
                    target_entity_id=evidence_id,
                    explanation="The risk references evidence absent from the supplied evidence collection.",
                ))

    return IntegrationValidationReport(issues=tuple(issues))
