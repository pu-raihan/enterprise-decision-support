from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from decimal import Decimal, InvalidOperation
from uuid import NAMESPACE_URL, uuid5

from backend.domain.common import AssessmentState, QualitativeLevel
from backend.domain.decision import RiskRecord
from backend.domain.evidence import EvidenceRecord
from backend.orchestration.analysis import (
    ContextInterpretation,
    ContextInterpretationInput,
    EvidenceAssessment,
    EvidenceAssessmentResult,
    EvidenceCompleteness,
    EvidenceProcessingInput,
    EvidenceRelevance,
    RiskAnalysisInput,
    RiskAssessmentItem,
)
from backend.orchestration.contracts import (
    AgentContract,
    AgentExecutionResult,
    AgentOutput,
    ExecutionContext,
    ExecutionStatus,
)
from backend.orchestration.analysis import EvidenceReliability, EvidenceIntegrity, EvidenceRiskSignal, RiskBasis


# The domain checks currency-code shape but has no ISO currency registry.  This
# deliberately limited set is recognised for comparisons; all others are skipped.
_BUDGET_CURRENCIES = frozenset({"EUR", "USD", "GBP", "CHF", "JPY", "CAD", "AUD", "INR"})
_AMOUNT_PATTERN = r"(?:0|[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d*)(?:\.\d+)?"
_BUDGET_CONSTRAINT = re.compile(
    rf"\s*(?:(?:the\s+)?entry\s+)?budget\s+"
    rf"(?:must\s+not\s+exceed|shall\s+not\s+exceed|not\s+exceed|"
    rf"maximum(?:\s+of)?|at\s+most|<=)\s+"
    rf"(?P<currency>[A-Z]{{3}})\s+(?P<amount>{_AMOUNT_PATTERN})\s*\.?\s*",
    re.IGNORECASE,
)
_COST_FIELDS = frozenset({"entry_cost", "estimated_entry_cost", "estimated_cost", "cost_amount"})


def _budget_exceeded(evidence: EvidenceRecord, constraints: tuple[str, ...]) -> bool:
    """Fail closed when labels, amounts, currencies or constraint text are ambiguous."""
    currency = evidence.payload.get("currency")
    if not isinstance(currency, str) or currency not in _BUDGET_CURRENCIES:
        return False
    # Count every cost-like field, even malformed ones, instead of selecting the
    # first amount when the payload contains competing estimates.
    candidates = [
        (key.lower(), value) for key, value in evidence.payload.items()
        if any(token in key.lower() for token in ("entry_cost", "estimated_cost", "cost_amount"))
    ]
    if len(candidates) != 1 or candidates[0][0] not in _COST_FIELDS:
        return False
    value = candidates[0][1]
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return False
    text = str(value).strip()
    if re.fullmatch(_AMOUNT_PATTERN, text) is None:
        return False

    budget_constraints = [item for item in constraints if re.search(r"\bbudget\b", item, re.IGNORECASE)]
    if len(budget_constraints) != 1:
        return False
    match = _BUDGET_CONSTRAINT.fullmatch(budget_constraints[0])
    if match is None or match.group("currency").upper() != currency:
        return False
    try:
        cost = Decimal(text.replace(",", ""))
        budget = Decimal(match.group("amount").replace(",", ""))
    except InvalidOperation:
        return False
    return cost.is_finite() and budget.is_finite() and cost > budget


def _text_values(value: object) -> Iterator[str]:
    """Yield source text values separately so negation never leaks across fields."""
    if isinstance(value, str):
        yield value.lower()
    elif isinstance(value, dict):
        for item in value.values():
            yield from _text_values(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _text_values(item)


def _has_unnegated_marker(texts: tuple[str, ...], term: str) -> bool:
    marker = re.compile(rf"(?<![a-z0-9_]){re.escape(term)}(?![a-z0-9_])")
    negation = re.compile(
        r"(?<![a-z0-9_])(?:not|never|no|without)\s+"
        r"(?:(?:currently|longer|any|a|an|explicitly|reported|experiencing|"
        r"evidence\s+of|indication\s+of)\s+){0,4}$"
    )
    return any(
        not negation.search(text[:match.start()])
        for text in texts
        for match in marker.finditer(text)
    )


class ContextInterpretationAgent:
    contract = AgentContract(
        agent_id="enterprise-context-interpreter",
        role="EnterpriseContextInterpreter",
        responsibility="Interpret the supplied decision request and structured context without inventing facts",
        permitted_capabilities=("interpret_enterprise_context",),
        permitted_tool_ids=(),
    )

    def execute(
        self,
        context: ExecutionContext,
        input: ContextInterpretationInput,
    ) -> AgentExecutionResult:
        permission_error = self._permission_error(context)
        if permission_error is not None:
            return permission_error
        try:
            interpretation = self._interpret(input)
        except ValueError as exc:
            return AgentExecutionResult(
                status=ExecutionStatus.FAILED,
                error=str(exc),
                error_code="INVALID_CONTEXT_REFERENCE",
            )
        return AgentExecutionResult(
            status=ExecutionStatus.SUCCEEDED,
            output=AgentOutput(
                summary="Enterprise context interpreted from supplied request and context",
                reference_ids=interpretation.context_reference_ids,
            ),
        )

    def interpret(
        self,
        context: ExecutionContext,
        input: ContextInterpretationInput,
    ) -> ContextInterpretation:
        permission_error = self._permission_error(context)
        if permission_error is not None:
            raise PermissionError(permission_error.error or "Context interpretation permission denied")
        return self._interpret(input)

    def _interpret(self, input: ContextInterpretationInput) -> ContextInterpretation:
        foreign = tuple(item.id for item in input.contexts if item.decision_request_id != input.request.id)
        if foreign:
            raise ValueError("Decision context belongs outside the supplied decision request")

        matching = tuple(item for item in input.contexts if item.decision_request_id == input.request.id)
        if not matching:
            raise ValueError("No decision context belongs to the supplied decision request")

        primary = max(matching, key=lambda item: (item.version, str(item.id)))
        latest_version_contexts = tuple(item for item in matching if item.version == primary.version)
        constraints = tuple(dict.fromkeys(primary.constraints))
        assumptions = ((primary.assumption_summary,) if primary.assumption_summary is not None else ())
        missing: list[str] = []
        clarifications: list[str] = []
        ambiguities: list[str] = []

        if primary.stakeholders is None:
            missing.append("stakeholders")
            clarifications.append("Identify the stakeholders affected by the decision")
        if primary.decision_horizon_start is None or primary.decision_horizon_end is None:
            missing.append("decision horizon")
            clarifications.append("Clarify the decision horizon")
        if primary.data_cutoff_at_utc is None:
            missing.append("data cutoff")
        if primary.assumption_summary is None:
            missing.append("explicit assumption summary")

        objectives = tuple(dict.fromkeys(item.objective for item in latest_version_contexts))
        scopes = tuple(dict.fromkeys(item.scope for item in latest_version_contexts))
        if len(objectives) > 1:
            ambiguities.append("Multiple matching contexts provide conflicting decision objectives")
            ambiguities.append("Decision objectives: " + "; ".join(
                f"{item.id}: {item.objective!r}"
                for item in sorted(latest_version_contexts, key=lambda item: str(item.id))
            ))
            clarifications.append("Confirm the authoritative decision objective")
        if len(scopes) > 1:
            ambiguities.append("Multiple matching contexts provide conflicting scopes")
            ambiguities.append("Decision scopes: " + "; ".join(
                f"{item.id}: {item.scope!r}"
                for item in sorted(latest_version_contexts, key=lambda item: str(item.id))
            ))
            clarifications.append("Confirm the authoritative decision scope")

        # Compare equally authoritative versions only. Preserve each supplied
        # value with its source ID, while keeping the existing primary selection.
        fields = (
            ("constraints", "constraints"),
            ("stakeholders", "stakeholders"),
            ("assumption_summary", "assumption summary"),
            ("decision_horizon_start", "decision horizon start"),
            ("decision_horizon_end", "decision horizon end"),
            ("data_cutoff_at_utc", "data cutoff"),
            ("status", "status"),
        )
        ordered_contexts = sorted(latest_version_contexts, key=lambda item: str(item.id))
        for field, label in fields:
            values = [getattr(item, field) for item in ordered_contexts]
            if any(value != values[0] for value in values[1:]):
                details = "; ".join(
                    f"{item.id}: {getattr(item, field)!r}" for item in ordered_contexts
                )
                ambiguities.append(f"Multiple matching contexts provide conflicting {label}: {details}")
                clarifications.append(f"Confirm the authoritative {label}")

        important_factors: tuple[str, ...] = (primary.scope,)
        if primary.stakeholders:
            important_factors += (f"Stakeholders: {', '.join(primary.stakeholders)}",)

        return ContextInterpretation(
            objective_summary=primary.objective,
            context_reference_ids=tuple(sorted((item.id for item in matching), key=str)),
            explicitly_supplied_statements=(primary.objective, primary.scope, *constraints),
            assumptions=assumptions,
            key_constraints=constraints,
            important_factors=important_factors,
            missing_information=tuple(missing),
            ambiguities=tuple(ambiguities),
            clarification_items=tuple(clarifications),
        )

    def _permission_error(self, context: ExecutionContext) -> AgentExecutionResult | None:
        if context.agent_id != self.contract.agent_id:
            return AgentExecutionResult(status=ExecutionStatus.FAILED, error="Agent identity mismatch", error_code="AGENT_IDENTITY_MISMATCH")
        if context.agent_role != self.contract.role:
            return AgentExecutionResult(status=ExecutionStatus.FAILED, error="Agent role mismatch", error_code="AGENT_ROLE_MISMATCH")
        if not set(self.contract.permitted_capabilities).issubset(context.allowed_capabilities):
            return AgentExecutionResult(status=ExecutionStatus.FAILED, error="Missing agent capability", error_code="MISSING_CAPABILITY")
        if not set(self.contract.permitted_tool_ids).issubset(context.allowed_tool_ids):
            return AgentExecutionResult(status=ExecutionStatus.FAILED, error="Missing tool permission", error_code="MISSING_TOOL_PERMISSION")
        return None


class EvidenceProcessingAgent:
    contract = AgentContract(
        agent_id="enterprise-evidence-processor",
        role="EvidenceProcessor",
        responsibility="Assess supplied evidence provenance, authorisation, completeness and relevance",
        permitted_capabilities=("process_enterprise_evidence",),
        permitted_tool_ids=(),
    )

    def execute(self, context: ExecutionContext, input: EvidenceProcessingInput) -> AgentExecutionResult:
        permission_error = self._permission_error(context)
        if permission_error is not None:
            return permission_error

        result = self.assess(context, input)
        return AgentExecutionResult(
            status=ExecutionStatus.SUCCEEDED,
            output=AgentOutput(
                summary="Evidence records assessed for relevance and provenance",
                reference_ids=tuple(item.evidence_id for item in result.assessments),
            ),
        )

    def assess(self, context: ExecutionContext, input: EvidenceProcessingInput) -> EvidenceAssessmentResult:
        permission_error = self._permission_error(context)
        if permission_error is not None:
            raise PermissionError(permission_error.error or "Evidence processing permission denied")

        if any(item.decision_request_id != input.request.id for item in input.evidence_records):
            raise ValueError("Evidence record belongs outside the supplied decision request")

        objective = input.context_interpretation.objective_summary.lower()
        objective_words = {word for word in objective.replace("/", " ").split() if len(word) >= 4}
        assessments: list[EvidenceAssessment] = []

        for evidence in input.evidence_records:
            evidence = EvidenceRecord.model_validate(evidence.model_dump())
            searchable = f"{evidence.source_reference} {evidence.source_name} {evidence.payload}".lower()
            matches = sum(1 for word in objective_words if word in searchable)
            relevance = EvidenceRelevance.RELEVANT if matches >= 2 else EvidenceRelevance.PARTIALLY_RELEVANT if matches else EvidenceRelevance.NOT_RELEVANT

            limitations: list[str] = ["Payload cannot be deterministically verified against content_hash"]
            concerns: list[str] = []
            completeness = EvidenceCompleteness.COMPLETE
            # The domain validates hash syntax, but defines no canonical payload
            # serialization for recomputing content_hash.
            integrity = EvidenceIntegrity.NOT_CHECKABLE

            if evidence.status.value != "Current":
                limitations.append(f"Evidence status is {evidence.status.value}")
                completeness = EvidenceCompleteness.INCOMPLETE
                material_limitations = [f"Evidence status is {evidence.status.value}"]
            else:
                material_limitations = []
            if evidence.observed_at_utc is None or evidence.retrieved_at_utc is None:
                limitations.append("Observation or retrieval timestamp is missing")
                completeness = EvidenceCompleteness.INCOMPLETE
            if evidence.reporting_period_start is None or evidence.reporting_period_end is None:
                limitations.append("Reporting period is incomplete")
                completeness = EvidenceCompleteness.INCOMPLETE
                material_limitations.append("Reporting period is incomplete")
            if not evidence.is_authorised:
                concerns.append("Evidence is not explicitly authorised")
                completeness = EvidenceCompleteness.INSUFFICIENT
            if evidence.authorisation_reference is None:
                concerns.append("No explicit authorisation reference is supplied")
            if evidence.confidence == QualitativeLevel.LOW:
                limitations.append("Supplied evidence confidence is Low")
                if relevance != EvidenceRelevance.NOT_RELEVANT:
                    material_limitations.append("Low confidence on relevant evidence may materially affect analysis")

            conflicts = tuple(
                other.id
                for other in input.evidence_records
                if other.id != evidence.id
                and evidence.source_reference == other.source_reference
                and evidence.reporting_period_start == other.reporting_period_start
                and evidence.reporting_period_end == other.reporting_period_end
                and evidence.payload != other.payload
            )
            if conflicts:
                limitations.append("Conflicting payload found for the same source and reporting period")
                completeness = EvidenceCompleteness.INCOMPLETE
                material_limitations.append("Conflicting payload found for the same source and reporting period")

            if evidence.confidence == QualitativeLevel.LOW:
                reliability = EvidenceReliability.LIMITED
            else:
                # The domain records quality dimensions, not a reliability rating.
                # Confidence is not treated as an independent reliability verdict.
                reliability = EvidenceReliability.UNKNOWN

            constraints = input.context_interpretation.key_constraints
            if any(
                "conflicting constraints" in ambiguity
                for ambiguity in input.context_interpretation.ambiguities
            ):
                # There is no unambiguous budget while authoritative contexts differ.
                constraints = ()
            signals = (
                self._adverse_signals(evidence, constraints)
                if (
                    relevance != EvidenceRelevance.NOT_RELEVANT
                    and evidence.is_authorised
                    and evidence.confidence != QualitativeLevel.LOW
                    and completeness == EvidenceCompleteness.COMPLETE
                    and not conflicts
                )
                else ()
            )

            assessments.append(EvidenceAssessment(
                evidence_id=evidence.id,
                source_reference=evidence.source_reference,
                source_name=evidence.source_name,
                content_hash=evidence.content_hash,
                authorisation_reference=evidence.authorisation_reference,
                provenance_classification=evidence.evidence_type,
                relevance=relevance,
                completeness=completeness,
                conflict_evidence_ids=conflicts,
                limitations=tuple(limitations),
                authorisation_concerns=tuple(concerns),
                integrity=integrity,
                reliability=reliability,
                explicitly_authorised=evidence.is_authorised,
                confidence=evidence.confidence,
                reporting_period_start=evidence.reporting_period_start,
                reporting_period_end=evidence.reporting_period_end,
                observed_at_utc=evidence.observed_at_utc,
                retrieved_at_utc=evidence.retrieved_at_utc,
                data_quality_dimensions=frozenset(evidence.data_quality.assessed_dimensions),
                data_quality_assessment_basis=evidence.data_quality.assessment_basis,
                data_quality_notes=evidence.data_quality.notes,
                adverse_signals=signals,
                material_limitations=tuple(material_limitations),
            ))

        return EvidenceAssessmentResult(assessments=tuple(assessments))

    def _adverse_signals(
        self,
        evidence: EvidenceRecord,
        constraints: tuple[str, ...],
    ) -> tuple[EvidenceRiskSignal, ...]:
        texts = tuple(_text_values(evidence.payload))
        signals: list[EvidenceRiskSignal] = []
        indicators = (
            ("regulatory", ("prohibited", "restricted", "denied", "blocked", "non-compliant", "noncompliant")),
            ("market_demand", ("declining", "decreasing", "falling", "contracting", "negative_growth")),
            ("operational", ("failed", "failure", "shortage", "breach", "disruption", "dependency unavailable")),
        )
        for category, markers in indicators:
            marker = next((
                term for term in markers
                if _has_unnegated_marker(texts, term)
            ), None)
            if marker is not None:
                title = {
                    "regulatory": "Evidence indicates regulatory restriction",
                    "market_demand": "Evidence indicates declining demand",
                    "operational": "Evidence indicates an operational disruption",
                }[category]
                possible_consequence = {
                    "regulatory": "This condition could delay or prevent the contemplated activity.",
                    "market_demand": "This condition could reduce expected demand and affect the decision rationale.",
                    "operational": "This condition could disrupt execution of the contemplated activity.",
                }[category]
                signals.append(EvidenceRiskSignal(
                    title=title,
                    description=f"The supplied evidence payload explicitly contains the adverse indicator '{marker}'. {possible_consequence}",
                    category=category,
                    evidence_ids=(evidence.id,),
                    basis=RiskBasis.EVIDENCE_SUPPORTED,
                    assessment_basis=f"Deterministic marker '{marker}' found in the supplied evidence payload; no likelihood or impact inferred.",
                    uncertainty=("Likelihood, impact and downstream consequence require assessment",),
                ))

        if _budget_exceeded(evidence, constraints):
            signals.append(EvidenceRiskSignal(
                title="Evidence indicates an entry cost above the stated budget",
                description=f"The supplied cost value exceeds the budget constraint expressed in {evidence.payload['currency']}.",
                category="BudgetConstraint",
                evidence_ids=(evidence.id,),
                basis=RiskBasis.EVIDENCE_SUPPORTED,
                assessment_basis="Direct Decimal comparison of explicitly supplied cost and budget values in the same currency.",
                uncertainty=("Cost estimate and budget provenance still require human review",),
            ))
        return tuple(signals)

    def _permission_error(self, context: ExecutionContext) -> AgentExecutionResult | None:
        if context.agent_id != self.contract.agent_id:
            return AgentExecutionResult(status=ExecutionStatus.FAILED, error="Agent identity mismatch", error_code="AGENT_IDENTITY_MISMATCH")
        if context.agent_role != self.contract.role:
            return AgentExecutionResult(status=ExecutionStatus.FAILED, error="Agent role mismatch", error_code="AGENT_ROLE_MISMATCH")
        if not set(self.contract.permitted_capabilities).issubset(context.allowed_capabilities):
            return AgentExecutionResult(status=ExecutionStatus.FAILED, error="Missing agent capability", error_code="MISSING_CAPABILITY")
        if not set(self.contract.permitted_tool_ids).issubset(context.allowed_tool_ids):
            return AgentExecutionResult(status=ExecutionStatus.FAILED, error="Missing tool permission", error_code="MISSING_TOOL_PERMISSION")
        return None


class RiskAnalysisAgent:
    contract = AgentContract(
        agent_id="enterprise-risk-analyzer",
        role="RiskAnalyzer",
        responsibility="Identify and assess risks using context, evidence assessments and assumptions",
        permitted_capabilities=("identify_assess_risks",),
        permitted_tool_ids=(),
    )

    def execute(self, context: ExecutionContext, input: RiskAnalysisInput) -> AgentExecutionResult:
        permission_error = self._permission_error(context)
        if permission_error is not None:
            return permission_error
        result = self.assess(context, input)
        return AgentExecutionResult(
            status=ExecutionStatus.SUCCEEDED,
            output=AgentOutput(
                summary="Risks assessed without MCDA conversion",
                reference_ids=tuple(item.id for item in result.risk_records),
            ),
        )

    def assess(self, context: ExecutionContext, input: RiskAnalysisInput) -> "RiskAnalysisResult":
        permission_error = self._permission_error(context)
        if permission_error is not None:
            raise PermissionError(permission_error.error or "Risk analysis permission denied")
        from backend.orchestration.analysis import RiskAnalysisResult, RiskAssessmentItem

        items: list[RiskAssessmentItem] = []
        records: list[RiskRecord] = []

        assessments = input.evidence_assessment.assessments
        for assessment in assessments:
            for signal in assessment.adverse_signals:
                item = RiskAssessmentItem(
                    title=signal.title,
                    description=signal.description,
                    category=signal.category,
                    probability_state=AssessmentState.INSUFFICIENT_EVIDENCE,
                    impact_state=AssessmentState.INSUFFICIENT_EVIDENCE,
                    probability_assessment=None,
                    impact_assessment=None,
                    confidence=None,
                    assessment_basis=signal.assessment_basis,
                    evidence_ids=signal.evidence_ids,
                    uncertainty=signal.uncertainty,
                    hypothetical=False,
                    basis=RiskBasis.EVIDENCE_SUPPORTED,
                )
                items.append(item)
                records.append(self._risk_record(input, item))

        # Group conflicting records once per exact source and full reporting period.
        seen_conflicts: set[tuple[str, object, object, tuple[str, ...]]] = set()
        for assessment in assessments:
            if assessment.relevance == EvidenceRelevance.NOT_RELEVANT:
                continue
            material = bool(assessment.conflict_evidence_ids)
            material = material or (
                not assessment.explicitly_authorised
                and assessment.relevance != EvidenceRelevance.NOT_RELEVANT
            )
            material = material or bool(assessment.material_limitations)
            if not material:
                continue
            evidence_ids = tuple(sorted(
                {assessment.evidence_id, *assessment.conflict_evidence_ids},
                key=str,
            ))
            conflict_key = (
                assessment.source_reference,
                assessment.reporting_period_start,
                assessment.reporting_period_end,
                tuple(str(value) for value in evidence_ids),
            )
            if conflict_key in seen_conflicts:
                continue
            seen_conflicts.add(conflict_key)
            cause = "conflicting records" if assessment.conflict_evidence_ids else (
                "unauthorised evidence" if not assessment.explicitly_authorised else "material evidence limitations"
            )
            item = RiskAssessmentItem(
                title=f"Evidence quality concern: {assessment.source_reference}",
                description=f"{cause.capitalize()} may materially affect the decision analysis; this is an evidence-quality concern, not an asserted business event.",
                category="EvidenceQuality",
                probability_state=AssessmentState.INSUFFICIENT_EVIDENCE,
                impact_state=AssessmentState.INSUFFICIENT_EVIDENCE,
                assessment_basis="Material evidence conflict, authorisation concern or limitation is explicitly recorded in the evidence assessment.",
                evidence_ids=evidence_ids,
                uncertainty=tuple(dict.fromkeys((*assessment.limitations, *assessment.authorisation_concerns))),
                hypothetical=False,
                basis=RiskBasis.EVIDENCE_QUALITY,
            )
            items.append(item)
            records.append(self._risk_record(input, item))

        # Only explicit assumptions that signal dependence or unvalidated
        # conditions become hypothetical risks. Constraints alone never do.
        for assumption in input.context_interpretation.assumptions:
            text = assumption.lower()
            markers = ("unvalidated", "unverified", "provisional", "depends on", "subject to", "assumes")
            if not any(marker in text for marker in markers):
                continue
            subject_markers = ("regulatory", "approval", "demand", "market", "dependency", "supplier", "budget", "cost")
            if not any(marker in text for marker in subject_markers):
                continue
            item = RiskAssessmentItem(
                title="Unvalidated decision-critical assumption",
                description=f"The decision depends on an explicitly stated assumption that is not confirmed: {assumption}",
                category="AssumptionBasedPotentialRisk",
                probability_state=AssessmentState.INSUFFICIENT_EVIDENCE,
                impact_state=AssessmentState.INSUFFICIENT_EVIDENCE,
                assessment_basis="Hypothetical exposure derived from the exact supplied assumption; no event or severity is asserted.",
                evidence_ids=(),
                uncertainty=("The assumption requires validation before relying on it",),
                hypothetical=True,
                basis=RiskBasis.HYPOTHETICAL,
            )
            items.append(item)
            records.append(self._risk_record(input, item))

        critical_missing = {
            "decision horizon", "data cutoff", "explicit assumption summary",
            "regulatory approval status", "market demand validation", "critical dependency",
        }
        critical_missing_present = critical_missing.intersection(
            input.context_interpretation.missing_information
        )
        review_reasons: list[str] = []
        if any(
            assessment.conflict_evidence_ids
            and assessment.relevance != EvidenceRelevance.NOT_RELEVANT
            for assessment in assessments
        ):
            review_reasons.append("Conflicting relevant evidence requires reconciliation")
        if any(
            assessment.relevance != EvidenceRelevance.NOT_RELEVANT
            and not assessment.explicitly_authorised
            for assessment in assessments
        ):
            review_reasons.append("Relevant unauthorised evidence may influence analysis")
        if critical_missing_present:
            review_reasons.append("Decision-critical information is missing")
        if any("conflicting" in ambiguity.lower() for ambiguity in input.context_interpretation.ambiguities):
            review_reasons.append("Latest authoritative contexts contain unresolved conflicts")
        if any(item.basis == RiskBasis.HYPOTHETICAL for item in items):
            review_reasons.append("A material assumption requires confirmation")
        if any(
            item.probability_state == AssessmentState.INSUFFICIENT_EVIDENCE
            and item.impact_state == AssessmentState.INSUFFICIENT_EVIDENCE
            and item.basis != RiskBasis.HYPOTHETICAL
            for item in items
        ):
            review_reasons.append("A potentially material risk cannot be assessed from supplied evidence")

        clarification_items = tuple(
            item for item in input.context_interpretation.clarification_items
            if item
        )
        requires_human_review = bool(review_reasons)

        return RiskAnalysisResult(
            assessments=tuple(items),
            risk_records=tuple(records),
            requires_human_review=requires_human_review,
            human_review_reasons=tuple(dict.fromkeys(review_reasons)),
            clarification_items=clarification_items,
        )

    def _risk_record(self, input: RiskAnalysisInput, item: RiskAssessmentItem) -> RiskRecord:
        fingerprint = json.dumps(
            {
                "request_id": str(input.request.id),
                "title": item.title,
                "description": item.description,
                "category": item.category,
                "probability_state": item.probability_state.value,
                "impact_state": item.impact_state.value,
                "probability_assessment": item.probability_assessment.value if item.probability_assessment else None,
                "impact_assessment": item.impact_assessment.value if item.impact_assessment else None,
                "confidence": item.confidence.value if item.confidence else None,
                "assessment_basis": item.assessment_basis,
                "evidence_ids": [str(value) for value in item.evidence_ids],
                "uncertainty": list(item.uncertainty),
                "hypothetical": item.hypothetical,
                "basis": item.basis.value,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()
        risk_id = uuid5(NAMESPACE_URL, f"m3.2-risk:{digest}")
        return RiskRecord.model_validate({
            "id": risk_id,
            "decision_request_id": input.request.id,
            "title": item.title,
            "description": item.description,
            "category": item.category,
            "probability_assessment": item.probability_assessment,
            "impact_assessment": item.impact_assessment,
            "probability_state": item.probability_state,
            "impact_state": item.impact_state,
            "qualitative_assessment": f"{item.basis.value}: {item.description}",
            "confidence": item.confidence,
            "assessment_basis": item.assessment_basis,
            "risk_score": None,
            "status": "UnderReview",
            "evidence_ids": list(item.evidence_ids),
            "owner": None,
            "created_by": self.contract.role,
            "created_at_utc": input.assessment_timestamp_utc,
        })

    def _permission_error(self, context: ExecutionContext) -> AgentExecutionResult | None:
        if context.agent_id != self.contract.agent_id:
            return AgentExecutionResult(status=ExecutionStatus.FAILED, error="Agent identity mismatch", error_code="AGENT_IDENTITY_MISMATCH")
        if context.agent_role != self.contract.role:
            return AgentExecutionResult(status=ExecutionStatus.FAILED, error="Agent role mismatch", error_code="AGENT_ROLE_MISMATCH")
        if not set(self.contract.permitted_capabilities).issubset(context.allowed_capabilities):
            return AgentExecutionResult(status=ExecutionStatus.FAILED, error="Missing agent capability", error_code="MISSING_CAPABILITY")
        if not set(self.contract.permitted_tool_ids).issubset(context.allowed_tool_ids):
            return AgentExecutionResult(status=ExecutionStatus.FAILED, error="Missing tool permission", error_code="MISSING_TOOL_PERMISSION")
        return None
