from __future__ import annotations

from collections import Counter

from backend.domain.common import DecisionContextStatus
from backend.domain.decision import (
    DecisionContext,
    DecisionRequest,
    StrategicAlternative,
)
from backend.integration.validation import (
    IntegrationValidationIssue,
    IntegrationValidationReport,
)


CONTEXT_RELATIONSHIP = "DecisionRequest-to-DecisionContext"
ALTERNATIVE_RELATIONSHIP = "DecisionRequest-to-StrategicAlternative"


def validate_decision_core(
    request: DecisionRequest,
    contexts: tuple[DecisionContext, ...],
    alternatives: tuple[StrategicAlternative, ...],
) -> IntegrationValidationReport:
    issues: list[IntegrationValidationIssue] = []

    matching_contexts = tuple(
        context for context in contexts
        if context.decision_request_id == request.id
    )

    for context in contexts:
        if context.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=CONTEXT_RELATIONSHIP,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="DecisionContext",
                target_entity_id=context.id,
                explanation="The decision context references a different decision request.",
            ))

    if not matching_contexts:
        issues.append(IntegrationValidationIssue(
            relationship=CONTEXT_RELATIONSHIP,
            source_entity_type="DecisionRequest",
            source_entity_id=request.id,
            target_entity_type="DecisionContext",
            target_entity_id=None,
            explanation="At least one decision context must belong to the supplied decision request.",
        ))

    context_id_counts = Counter(context.id for context in contexts)
    for duplicated_id in sorted(
        (context_id for context_id, count in context_id_counts.items() if count > 1),
        key=str,
    ):
        issues.append(IntegrationValidationIssue(
            relationship=CONTEXT_RELATIONSHIP,
            source_entity_type="DecisionRequest",
            source_entity_id=request.id,
            target_entity_type="DecisionContext",
            target_entity_id=duplicated_id,
            explanation="Multiple supplied decision contexts use the same context ID.",
        ))

    active_matching_contexts = tuple(
        context for context in matching_contexts
        if context.status == DecisionContextStatus.ACTIVE
    )
    if len(active_matching_contexts) > 1:
        for additional_active in active_matching_contexts[1:]:
            issues.append(IntegrationValidationIssue(
                relationship=CONTEXT_RELATIONSHIP,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="DecisionContext",
                target_entity_id=additional_active.id,
                explanation="Multiple active decision contexts belong to the supplied decision request.",
            ))

    matching_alternatives = tuple(
        alternative for alternative in alternatives
        if alternative.decision_request_id == request.id
    )

    for alternative in alternatives:
        if alternative.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=ALTERNATIVE_RELATIONSHIP,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="StrategicAlternative",
                target_entity_id=alternative.id,
                explanation="The strategic alternative references a different decision request.",
            ))

    if not matching_alternatives:
        issues.append(IntegrationValidationIssue(
            relationship=ALTERNATIVE_RELATIONSHIP,
            source_entity_type="DecisionRequest",
            source_entity_id=request.id,
            target_entity_type="StrategicAlternative",
            target_entity_id=None,
            explanation="At least one strategic alternative must belong to the supplied decision request.",
        ))

    alternative_id_counts = Counter(alternative.id for alternative in alternatives)
    for duplicated_id in sorted(
        (alternative_id for alternative_id, count in alternative_id_counts.items() if count > 1),
        key=str,
    ):
        issues.append(IntegrationValidationIssue(
            relationship=ALTERNATIVE_RELATIONSHIP,
            source_entity_type="DecisionRequest",
            source_entity_id=request.id,
            target_entity_type="StrategicAlternative",
            target_entity_id=duplicated_id,
            explanation="Multiple supplied strategic alternatives use the same alternative ID.",
        ))

    return IntegrationValidationReport(issues=tuple(issues))
