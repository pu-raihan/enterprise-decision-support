from __future__ import annotations

from backend.domain.decision import DecisionRequest, RiskRecord, StrategicAlternative
from backend.domain.evidence import EvidenceRecord
from backend.domain.human_decision import FinalHumanDecision
from backend.domain.mcda import ApprovedMCDA, MCDAResult
from backend.domain.recommendation import DecisionRecommendation
from backend.domain.workflow import ApprovalRecord, WorkflowExecution
from backend.integration._lookup import first_duplicate_occurrences, index_by_first_id
from backend.integration.validation import (
    IntegrationValidationIssue,
    IntegrationValidationReport,
)


REQUEST_RECOMMENDATION = "DecisionRequest-to-DecisionRecommendation"
RECOMMENDATION_WORKFLOW = "DecisionRecommendation-to-WorkflowExecution"
RECOMMENDATION_ALTERNATIVE = "DecisionRecommendation-to-StrategicAlternative"
RECOMMENDATION_MCDA_RESULT = "DecisionRecommendation-to-MCDAResult"
RECOMMENDATION_RISK = "DecisionRecommendation-to-RiskRecord"
RECOMMENDATION_EVIDENCE = "DecisionRecommendation-to-EvidenceRecord"
RECOMMENDATION_APPROVAL = "DecisionRecommendation-to-ApprovalRecord"
REQUEST_FINAL_DECISION = "DecisionRequest-to-FinalHumanDecision"
FINAL_RECOMMENDATION = "FinalHumanDecision-to-DecisionRecommendation"
FINAL_ALTERNATIVE = "FinalHumanDecision-to-StrategicAlternative"
FINAL_APPROVAL = "FinalHumanDecision-to-ApprovalRecord"
RESULT_APPROVED = "MCDAResult-to-ApprovedMCDA"


def validate_recommendation_decision(
    request: DecisionRequest,
    alternatives: tuple[StrategicAlternative, ...],
    workflows: tuple[WorkflowExecution, ...],
    evidence_records: tuple[EvidenceRecord, ...],
    risks: tuple[RiskRecord, ...],
    mcda_results: tuple[MCDAResult, ...],
    approved_mcdas: tuple[ApprovedMCDA, ...],
    approvals: tuple[ApprovalRecord, ...],
    recommendations: tuple[DecisionRecommendation, ...],
    final_decisions: tuple[FinalHumanDecision, ...],
) -> IntegrationValidationReport:
    issues: list[IntegrationValidationIssue] = []

    alternative_by_id = index_by_first_id(alternatives)
    workflow_by_id = index_by_first_id(workflows)
    risk_by_id = index_by_first_id(risks)
    approval_by_id = index_by_first_id(approvals)
    recommendation_by_id = index_by_first_id(recommendations)
    evidence_ids = frozenset(evidence.id for evidence in evidence_records)
    mcda_result_by_id = index_by_first_id(mcda_results)
    approved_by_id = index_by_first_id(approved_mcdas)

    # 1. Recommendation ownership and duplicates.
    for recommendation in recommendations:
        if recommendation.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=REQUEST_RECOMMENDATION,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="DecisionRecommendation",
                target_entity_id=recommendation.id,
                explanation="The decision recommendation references a different decision request.",
            ))

    for recommendation in first_duplicate_occurrences(recommendations):
        issues.append(IntegrationValidationIssue(
            relationship=REQUEST_RECOMMENDATION,
            source_entity_type="DecisionRequest",
            source_entity_id=request.id,
            target_entity_type="DecisionRecommendation",
            target_entity_id=recommendation.id,
            explanation="Multiple supplied decision recommendations use the same recommendation ID.",
        ))

    # 2. Recommendation references in recommendation input order.
    for recommendation in recommendations:
        workflow = workflow_by_id.get(recommendation.workflow_execution_id)
        if workflow is None:
            issues.append(IntegrationValidationIssue(
                relationship=RECOMMENDATION_WORKFLOW,
                source_entity_type="DecisionRecommendation",
                source_entity_id=recommendation.id,
                target_entity_type="WorkflowExecution",
                target_entity_id=recommendation.workflow_execution_id,
                explanation="The decision recommendation references a workflow execution absent from the supplied workflow collection.",
            ))
        elif workflow.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=RECOMMENDATION_WORKFLOW,
                source_entity_type="DecisionRecommendation",
                source_entity_id=recommendation.id,
                target_entity_type="WorkflowExecution",
                target_entity_id=recommendation.workflow_execution_id,
                explanation="The decision recommendation references a workflow execution outside the supplied request's workflow scope.",
            ))

        if recommendation.recommended_alternative_id is not None:
            recommended = alternative_by_id.get(recommendation.recommended_alternative_id)
            if recommended is None:
                issues.append(IntegrationValidationIssue(
                    relationship=RECOMMENDATION_ALTERNATIVE,
                    source_entity_type="DecisionRecommendation",
                    source_entity_id=recommendation.id,
                    target_entity_type="StrategicAlternative",
                    target_entity_id=recommendation.recommended_alternative_id,
                    explanation="The decision recommendation references a strategic alternative absent from the supplied alternative collection.",
                ))
            elif recommended.decision_request_id != request.id:
                issues.append(IntegrationValidationIssue(
                    relationship=RECOMMENDATION_ALTERNATIVE,
                    source_entity_type="DecisionRecommendation",
                    source_entity_id=recommendation.id,
                    target_entity_type="StrategicAlternative",
                    target_entity_id=recommendation.recommended_alternative_id,
                    explanation="The decision recommendation references a strategic alternative outside the supplied request's scope.",
                ))

        if recommendation.mcda_result_id is not None:
            mcda_result = mcda_result_by_id.get(recommendation.mcda_result_id)
            if mcda_result is None:
                issues.append(IntegrationValidationIssue(
                    relationship=RECOMMENDATION_MCDA_RESULT,
                    source_entity_type="DecisionRecommendation",
                    source_entity_id=recommendation.id,
                    target_entity_type="MCDAResult",
                    target_entity_id=recommendation.mcda_result_id,
                    explanation="The decision recommendation references an MCDA result absent from the supplied MCDA result collection.",
                ))
            else:
                approved = approved_by_id.get(mcda_result.approved_mcda_id)
                if approved is None:
                    issues.append(IntegrationValidationIssue(
                        relationship=RESULT_APPROVED,
                        source_entity_type="MCDAResult",
                        source_entity_id=mcda_result.id,
                        target_entity_type="ApprovedMCDA",
                        target_entity_id=mcda_result.approved_mcda_id,
                        explanation="The MCDA result references an approved MCDA absent from the supplied approved MCDA collection.",
                    ))
                elif approved.decision_request_id != request.id:
                    issues.append(IntegrationValidationIssue(
                        relationship=RESULT_APPROVED,
                        source_entity_type="MCDAResult",
                        source_entity_id=mcda_result.id,
                        target_entity_type="ApprovedMCDA",
                        target_entity_id=mcda_result.approved_mcda_id,
                        explanation="The MCDA result references an approved MCDA outside the supplied request's scope.",
                    ))

        for risk_id in recommendation.risk_ids or ():
            risk = risk_by_id.get(risk_id)
            if risk is None:
                issues.append(IntegrationValidationIssue(
                    relationship=RECOMMENDATION_RISK,
                    source_entity_type="DecisionRecommendation",
                    source_entity_id=recommendation.id,
                    target_entity_type="RiskRecord",
                    target_entity_id=risk_id,
                    explanation="The decision recommendation references a risk record absent from the supplied risk collection.",
                ))
            elif risk.decision_request_id != request.id:
                issues.append(IntegrationValidationIssue(
                    relationship=RECOMMENDATION_RISK,
                    source_entity_type="DecisionRecommendation",
                    source_entity_id=recommendation.id,
                    target_entity_type="RiskRecord",
                    target_entity_id=risk_id,
                    explanation="The decision recommendation references a risk record outside the supplied request's scope.",
                ))

        for evidence_id in recommendation.evidence_ids or ():
            if evidence_id not in evidence_ids:
                issues.append(IntegrationValidationIssue(
                    relationship=RECOMMENDATION_EVIDENCE,
                    source_entity_type="DecisionRecommendation",
                    source_entity_id=recommendation.id,
                    target_entity_type="EvidenceRecord",
                    target_entity_id=evidence_id,
                    explanation="The decision recommendation references evidence absent from the supplied evidence collection.",
                ))

        if recommendation.recommendation_approval_id is not None:
            approval = approval_by_id.get(recommendation.recommendation_approval_id)
            if approval is None:
                issues.append(IntegrationValidationIssue(
                    relationship=RECOMMENDATION_APPROVAL,
                    source_entity_type="DecisionRecommendation",
                    source_entity_id=recommendation.id,
                    target_entity_type="ApprovalRecord",
                    target_entity_id=recommendation.recommendation_approval_id,
                    explanation="The decision recommendation references an approval record absent from the supplied approval collection.",
                ))
            elif approval.decision_request_id != request.id:
                issues.append(IntegrationValidationIssue(
                    relationship=RECOMMENDATION_APPROVAL,
                    source_entity_type="DecisionRecommendation",
                    source_entity_id=recommendation.id,
                    target_entity_type="ApprovalRecord",
                    target_entity_id=recommendation.recommendation_approval_id,
                    explanation="The decision recommendation references an approval record outside the supplied request's scope.",
                ))

    # 3. Final human decision ownership and duplicates.
    for decision in final_decisions:
        if decision.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=REQUEST_FINAL_DECISION,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="FinalHumanDecision",
                target_entity_id=decision.id,
                explanation="The final human decision references a different decision request.",
            ))

    for decision in first_duplicate_occurrences(final_decisions):
        issues.append(IntegrationValidationIssue(
            relationship=REQUEST_FINAL_DECISION,
            source_entity_type="DecisionRequest",
            source_entity_id=request.id,
            target_entity_type="FinalHumanDecision",
            target_entity_id=decision.id,
            explanation="Multiple supplied final human decisions use the same decision ID.",
        ))

    # 4. Final human decision references in decision input order.
    for decision in final_decisions:
        if decision.recommendation_id is not None:
            reviewed = recommendation_by_id.get(decision.recommendation_id)
            if reviewed is None:
                issues.append(IntegrationValidationIssue(
                    relationship=FINAL_RECOMMENDATION,
                    source_entity_type="FinalHumanDecision",
                    source_entity_id=decision.id,
                    target_entity_type="DecisionRecommendation",
                    target_entity_id=decision.recommendation_id,
                    explanation="The final human decision references a recommendation absent from the supplied recommendation collection.",
                ))
            elif reviewed.decision_request_id != request.id:
                issues.append(IntegrationValidationIssue(
                    relationship=FINAL_RECOMMENDATION,
                    source_entity_type="FinalHumanDecision",
                    source_entity_id=decision.id,
                    target_entity_type="DecisionRecommendation",
                    target_entity_id=decision.recommendation_id,
                    explanation="The final human decision references a recommendation outside the supplied request's scope.",
                ))

        if decision.selected_alternative_id is not None:
            selected = alternative_by_id.get(decision.selected_alternative_id)
            if selected is None:
                issues.append(IntegrationValidationIssue(
                    relationship=FINAL_ALTERNATIVE,
                    source_entity_type="FinalHumanDecision",
                    source_entity_id=decision.id,
                    target_entity_type="StrategicAlternative",
                    target_entity_id=decision.selected_alternative_id,
                    explanation="The final human decision references a strategic alternative absent from the supplied alternative collection.",
                ))
            elif selected.decision_request_id != request.id:
                issues.append(IntegrationValidationIssue(
                    relationship=FINAL_ALTERNATIVE,
                    source_entity_type="FinalHumanDecision",
                    source_entity_id=decision.id,
                    target_entity_type="StrategicAlternative",
                    target_entity_id=decision.selected_alternative_id,
                    explanation="The final human decision references a strategic alternative outside the supplied request's scope.",
                ))

        decision_approval = approval_by_id.get(decision.approval_record_id)
        if decision_approval is None:
            issues.append(IntegrationValidationIssue(
                relationship=FINAL_APPROVAL,
                source_entity_type="FinalHumanDecision",
                source_entity_id=decision.id,
                target_entity_type="ApprovalRecord",
                target_entity_id=decision.approval_record_id,
                explanation="The final human decision references an approval record absent from the supplied approval collection.",
            ))
        elif decision_approval.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=FINAL_APPROVAL,
                source_entity_type="FinalHumanDecision",
                source_entity_id=decision.id,
                target_entity_type="ApprovalRecord",
                target_entity_id=decision.approval_record_id,
                explanation="The final human decision references an approval record outside the supplied request's scope.",
            ))

    return IntegrationValidationReport(issues=tuple(issues))
