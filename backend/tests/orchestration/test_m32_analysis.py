from datetime import date
from uuid import uuid4

import pytest

from backend.application.application_facade import ApplicationFacade
from backend.application.decision_request_service import DecisionRequestService
from backend.domain.common import DataQualityAssessment
from backend.domain.decision import DecisionContext, DecisionRequest, StrategicAlternative
from backend.application.validation_service import DecisionRequestAggregateInput
from backend.domain.evidence import EvidenceRecord
from backend.orchestration.agents import (
    ContextInterpretationAgent,
    EvidenceProcessingAgent,
    RiskAnalysisAgent,
)
from backend.orchestration.analysis import (
    ContextInterpretationInput,
    EvidenceProcessingInput,
    M32AnalysisInput,
    RiskAnalysisInput,
    RiskBasis,
)
from backend.orchestration.contracts import ExecutionContext
from backend.orchestration.m32_graph import build_m32_analysis_graph, execute_m32_analysis
from backend.orchestration.state import WorkflowState, HumanResponseStatus, HumanCheckpointResponse
from backend.orchestration.application_integration import (
    DuplicateRiskRecordError,
    RiskRecordApplicationIntegration,
    RiskRecordOutOfScopeError,
)


HASH = "a" * 64


def decision_request() -> DecisionRequest:
    return DecisionRequest.model_validate({
        "id": uuid4(),
        "title": "Choose an investment",
        "category_id": "investment_selection",
        "status": "Draft",
        "created_by": "reviewer-001",
        "created_at_utc": "2026-12-13T12:00:00Z",
        "updated_at_utc": "2026-12-13T12:30:00Z",
        "requested_decision_type": "Investment selection",
    })


def decision_context(request_id) -> DecisionContext:
    return DecisionContext.model_validate({
        "id": uuid4(),
        "decision_request_id": request_id,
        "objective": "Choose an investment with bounded operational risk",
        "scope": "Investment portfolio for 2027",
        "constraints": ["No unsupported market expansion", "Human review required"],
        "stakeholders": ["Finance team"],
        "decision_horizon_start": date(2027, 1, 1),
        "decision_horizon_end": date(2027, 12, 31),
        "data_cutoff_at_utc": "2026-12-13T12:00:00Z",
        "assumption_summary": "The supplied 2027 investment assumptions remain provisional",
        "version": 1,
        "status": "Active",
    })


def evidence(
    request_id,
    *,
    evidence_id=None,
    authorised=True,
    source_reference="ERP/INVESTMENT/2026-Q4",
    payload=None,
    reporting_period_start=date(2026, 10, 1),
    reporting_period_end=date(2026, 12, 31),
    confidence="Medium",
) -> EvidenceRecord:
    data = {
        "id": evidence_id or uuid4(),
        "decision_request_id": request_id,
        "evidence_type": "RetrievedFact" if authorised else "SyntheticData",
        "source_type": "authorised_erp" if authorised else "synthetic_dataset",
        "source_reference": source_reference,
        "source_name": "Enterprise Investment ERP",
        "source_owner": "Finance Data Team",
        "is_authorised": authorised,
        "authorisation_reference": "governance://approval/evidence-001" if authorised else None,
        "content_hash": HASH,
        "observed_at_utc": "2026-12-13T10:00:00Z",
        "retrieved_at_utc": "2026-12-13T10:05:00Z",
        "reporting_period_start": reporting_period_start,
        "reporting_period_end": reporting_period_end,
        "payload": payload or {"investment_return": 8, "currency": "EUR"},
        "data_quality": DataQualityAssessment(assessed_dimensions=frozenset(), assessment_basis="Synthetic test assessment"),
        "confidence": confidence,
        "sensitivity": "Internal",
        "created_by": "test-user",
        "created_at_utc": "2026-12-13T10:10:00Z",
        "supersedes_id": None,
        "status": "Current",
    }
    if not authorised:
        data["synthetic_provenance"] = {
            "generator": "M3.2 synthetic test",
            "dataset_reference": source_reference,
            "dataset_version": "1",
            "generated_at_utc": "2026-12-13T10:00:00Z",
        }
    return EvidenceRecord.model_validate(data)


def context_execution(request_id, workflow_id) -> ExecutionContext:
    return ExecutionContext(
        decision_request_id=request_id,
        workflow_execution_id=workflow_id,
        agent_execution_id=uuid4(),
        agent_id="enterprise-context-interpreter",
        agent_role="EnterpriseContextInterpreter",
        allowed_capabilities=("interpret_enterprise_context",),
        task_scope="Interpret the supplied enterprise decision context",
    )


def interpret_context(request: DecisionRequest, *contexts: DecisionContext):
    return ContextInterpretationAgent().interpret(
        context_execution(request.id, uuid4()),
        ContextInterpretationInput(request=request, contexts=tuple(contexts)),
    )


def assess_evidence(request: DecisionRequest, interpretation, *records: EvidenceRecord):
    agent = EvidenceProcessingAgent()
    context = ExecutionContext(
        decision_request_id=request.id,
        workflow_execution_id=uuid4(),
        agent_execution_id=uuid4(),
        agent_id=agent.contract.agent_id,
        agent_role=agent.contract.role,
        allowed_capabilities=agent.contract.permitted_capabilities,
        task_scope="Assess supplied evidence provenance and relevance",
    )
    return agent.assess(
        context,
        EvidenceProcessingInput(
            request=request,
            evidence_records=tuple(records),
            context_interpretation=interpretation,
        ),
    )


def assess_risks(request: DecisionRequest, interpretation, evidence_assessment):
    agent = RiskAnalysisAgent()
    context = ExecutionContext(
        decision_request_id=request.id,
        workflow_execution_id=uuid4(),
        agent_execution_id=uuid4(),
        agent_id=agent.contract.agent_id,
        agent_role=agent.contract.role,
        allowed_capabilities=agent.contract.permitted_capabilities,
        task_scope="Identify and assess risks without MCDA conversion",
    )
    return agent.assess(
        context,
        RiskAnalysisInput(
            request=request,
            context_interpretation=interpretation,
            evidence_assessment=evidence_assessment,
            assessment_timestamp_utc="2026-12-13T13:00:00Z",
        ),
    )


def test_context_interpretation_is_valid_and_preserves_explicit_data() -> None:
    request = decision_request()
    context = decision_context(request.id)
    agent = ContextInterpretationAgent()

    result = agent.interpret(
        context_execution(request.id, uuid4()),
        ContextInterpretationInput(request=request, contexts=(context,)),
    )

    assert result.objective_summary == context.objective
    assert tuple(result.key_constraints) == tuple(context.constraints)
    assert result.assumptions == (context.assumption_summary,)


def test_context_interpretation_rejects_missing_context() -> None:
    request = decision_request()
    agent = ContextInterpretationAgent()

    with pytest.raises(ValueError):
        agent.interpret(
            context_execution(request.id, uuid4()),
            ContextInterpretationInput(request=request, contexts=()),
        )


def test_context_interpreter_identity_permission_is_enforced() -> None:
    request = decision_request()
    context = decision_context(request.id)
    agent = ContextInterpretationAgent()
    execution = context_execution(request.id, uuid4()).model_copy(update={"agent_id": "different-agent"})

    with pytest.raises(PermissionError):
        agent.interpret(execution, ContextInterpretationInput(request=request, contexts=(context,)))


def test_evidence_assessment_preserves_provenance_and_authorisation() -> None:
    request = decision_request()
    context = decision_context(request.id)
    evidence_record = evidence(request.id)
    context_agent = ContextInterpretationAgent()
    context_result = context_agent.interpret(
        context_execution(request.id, uuid4()),
        ContextInterpretationInput(request=request, contexts=(context,)),
    )

    evidence_agent = EvidenceProcessingAgent()
    execution = ExecutionContext(
        decision_request_id=request.id,
        workflow_execution_id=uuid4(),
        agent_execution_id=uuid4(),
        agent_id=evidence_agent.contract.agent_id,
        agent_role=evidence_agent.contract.role,
        allowed_capabilities=evidence_agent.contract.permitted_capabilities,
        task_scope="Assess supplied evidence provenance and relevance",
    )
    result = evidence_agent.assess(
        execution,
        EvidenceProcessingInput(request=request, evidence_records=(evidence_record,), context_interpretation=context_result),
    )

    assessment = result.assessments[0]
    assert assessment.evidence_id == evidence_record.id
    assert assessment.source_reference == evidence_record.source_reference
    assert assessment.authorisation_concerns == ()
    assert assessment.content_hash == evidence_record.content_hash
    assert assessment.authorisation_reference == evidence_record.authorisation_reference
    assert assessment.data_quality_assessment_basis == evidence_record.data_quality.assessment_basis


def test_evidence_assessment_identifies_unauthorised_and_conflicting_evidence() -> None:
    request = decision_request()
    context = decision_context(request.id)
    context_agent = ContextInterpretationAgent()
    context_result = context_agent.interpret(
        context_execution(request.id, uuid4()),
        ContextInterpretationInput(request=request, contexts=(context,)),
    )
    first = evidence(request.id, authorised=False)
    second = EvidenceRecord.model_validate({
        **first.model_dump(),
        "id": uuid4(),
        "payload": {"investment_return": 12, "currency": "EUR"},
        "is_authorised": False,
        "authorisation_reference": None,
    })

    evidence_agent = EvidenceProcessingAgent()
    execution = ExecutionContext(
        decision_request_id=request.id,
        workflow_execution_id=uuid4(),
        agent_execution_id=uuid4(),
        agent_id=evidence_agent.contract.agent_id,
        agent_role=evidence_agent.contract.role,
        allowed_capabilities=evidence_agent.contract.permitted_capabilities,
        task_scope="Assess supplied evidence provenance and relevance",
    )
    result = evidence_agent.assess(
        execution,
        EvidenceProcessingInput(request=request, evidence_records=(first, second), context_interpretation=context_result),
    )

    assert any(assessment.authorisation_concerns for assessment in result.assessments)
    assert any(assessment.conflict_evidence_ids for assessment in result.assessments)

    risk_result = assess_risks(request, context_result, result)
    assert len(risk_result.risk_records) == 1
    quality_risk = risk_result.risk_records[0]
    assert quality_risk.category == "EvidenceQuality"
    assert set(quality_risk.evidence_ids or ()) == {first.id, second.id}
    assert quality_risk.probability_state.value == "InsufficientEvidence"
    assert quality_risk.impact_state.value == "InsufficientEvidence"
    assert quality_risk.probability_assessment is None
    assert quality_risk.impact_assessment is None
    assert risk_result.requires_human_review is True


def test_different_complete_reporting_periods_are_not_conflicting() -> None:
    request = decision_request()
    interpretation = interpret_context(request, decision_context(request.id))
    earlier = evidence(
        request.id,
        payload={"investment_return": 8, "currency": "EUR"},
        reporting_period_start=date(2026, 10, 1),
        reporting_period_end=date(2026, 12, 31),
    )
    later = evidence(
        request.id,
        payload={"investment_return": 2, "currency": "EUR"},
        reporting_period_start=date(2026, 10, 1),
        reporting_period_end=date(2027, 3, 31),
    )

    result = assess_evidence(request, interpretation, earlier, later)

    assert all(assessment.conflict_evidence_ids == () for assessment in result.assessments)


def test_same_reporting_period_conflict_is_material_evidence_quality_concern() -> None:
    request = decision_request()
    interpretation = interpret_context(request, decision_context(request.id))
    first = evidence(request.id, payload={"investment_return": 8, "currency": "EUR"})
    second = evidence(request.id, payload={"investment_return": 12, "currency": "EUR"})

    evidence_result = assess_evidence(request, interpretation, first, second)
    risk_result = assess_risks(request, interpretation, evidence_result)

    assert all(assessment.conflict_evidence_ids for assessment in evidence_result.assessments)
    assert len(risk_result.risk_records) == 1
    assert risk_result.risk_records[0].category == "EvidenceQuality"
    assert set(risk_result.risk_records[0].evidence_ids or ()) == {first.id, second.id}
    assert risk_result.requires_human_review is True


def test_matching_approval_resumes_m32_checkpoint_without_rerunning_completed_agents(monkeypatch) -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={"assumption_summary": None})
    workflow_id = uuid4()
    analysis_input = M32AnalysisInput(
        request=request,
        workflow_execution_id=workflow_id,
        contexts=(context,),
        evidence_records=(evidence(request.id),),
        assessment_timestamp_utc="2026-12-13T13:00:00Z",
    )
    calls = {"context": 0, "evidence": 0, "risk": 0}

    original_context = ContextInterpretationAgent.interpret
    original_evidence = EvidenceProcessingAgent.assess
    original_risk = RiskAnalysisAgent.assess

    def context_spy(self, *args, **kwargs):
        calls["context"] += 1
        return original_context(self, *args, **kwargs)

    def evidence_spy(self, *args, **kwargs):
        calls["evidence"] += 1
        return original_evidence(self, *args, **kwargs)

    def risk_spy(self, *args, **kwargs):
        calls["risk"] += 1
        return original_risk(self, *args, **kwargs)

    monkeypatch.setattr(ContextInterpretationAgent, "interpret", context_spy)
    monkeypatch.setattr(EvidenceProcessingAgent, "assess", evidence_spy)
    monkeypatch.setattr(RiskAnalysisAgent, "assess", risk_spy)

    graph = build_m32_analysis_graph(analysis_input)
    pending = execute_m32_analysis(
        graph,
        WorkflowState(decision_request_id=request.id, workflow_execution_id=workflow_id),
    )
    checkpoint = pending.pending_checkpoint
    assert checkpoint is not None
    counts_before_resume = calls.copy()

    approved = pending.update(human_response=HumanCheckpointResponse(
        checkpoint_id=checkpoint.checkpoint_id,
        status=HumanResponseStatus.APPROVE,
    ))
    resumed = execute_m32_analysis(graph, approved)

    assert resumed.status.value == "Completed"
    assert calls == counts_before_resume
    assert resumed.pending_checkpoint is not None
    assert resumed.pending_checkpoint.status.value == "Responded"
    assert not hasattr(resumed, "final_decisions")


def test_facade_checkpoint_approval_replay_does_not_create_final_human_decision() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={"assumption_summary": None})
    workflow_id = uuid4()
    graph = build_m32_analysis_graph(M32AnalysisInput(
        request=request,
        workflow_execution_id=workflow_id,
        contexts=(context,),
        evidence_records=(evidence(request.id),),
        assessment_timestamp_utc="2026-12-13T13:00:00Z",
    ))
    pending = execute_m32_analysis(
        graph,
        WorkflowState(decision_request_id=request.id, workflow_execution_id=workflow_id),
    )
    checkpoint = pending.pending_checkpoint
    assert checkpoint is not None
    facade = ApplicationFacade()
    facade.create_request(DecisionRequestAggregateInput(
        request=request,
        contexts=(context,),
        alternatives=(StrategicAlternative.model_validate({
            "id": uuid4(),
            "decision_request_id": request.id,
            "name": "Approval test alternative",
            "description": "No execution is performed by checkpoint replay",
            "status": "Proposed",
            "source_type": "HumanProposed",
            "source_execution_id": None,
            "created_at_utc": "2026-12-13T12:00:00Z",
        }),),
    ))

    resumed = execute_m32_analysis(graph, pending.update(human_response=HumanCheckpointResponse(
        checkpoint_id=checkpoint.checkpoint_id,
        status=HumanResponseStatus.APPROVE,
    )))

    assert resumed.status.value == "Completed"
    assert facade.get_request(request.id).final_decisions == ()


def test_relevant_complete_authorised_positive_evidence_does_not_generate_risk() -> None:
    request = decision_request()
    context = decision_context(request.id)
    evidence_record = evidence(request.id)
    context_agent = ContextInterpretationAgent()
    context_result = context_agent.interpret(context_execution(request.id, uuid4()), ContextInterpretationInput(request=request, contexts=(context,)))
    evidence_agent = EvidenceProcessingAgent()
    evidence_execution = ExecutionContext(
        decision_request_id=request.id,
        workflow_execution_id=uuid4(),
        agent_execution_id=uuid4(),
        agent_id=evidence_agent.contract.agent_id,
        agent_role=evidence_agent.contract.role,
        allowed_capabilities=evidence_agent.contract.permitted_capabilities,
        task_scope="Assess supplied evidence provenance and relevance",
    )
    evidence_result = evidence_agent.assess(evidence_execution, EvidenceProcessingInput(request=request, evidence_records=(evidence_record,), context_interpretation=context_result))

    risk_agent = RiskAnalysisAgent()
    risk_execution = ExecutionContext(
        decision_request_id=request.id,
        workflow_execution_id=uuid4(),
        agent_execution_id=uuid4(),
        agent_id=risk_agent.contract.agent_id,
        agent_role=risk_agent.contract.role,
        allowed_capabilities=risk_agent.contract.permitted_capabilities,
        task_scope="Identify and assess risks without MCDA conversion",
    )
    result = risk_agent.assess(risk_execution, RiskAnalysisInput(request=request, context_interpretation=context_result, evidence_assessment=evidence_result, assessment_timestamp_utc="2026-12-13T13:00:00Z"))

    assert result.assessments == ()
    assert result.risk_records == ()
    assert result.requires_human_review is False


def test_m32_graph_runs_context_evidence_risk_sequence_and_reaches_checkpoint() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={"assumption_summary": None})
    evidence_record = evidence(request.id)
    workflow_id = uuid4()
    analysis_input = M32AnalysisInput(
        request=request,
        workflow_execution_id=workflow_id,
        contexts=(context,),
        evidence_records=(evidence_record,),
        assessment_timestamp_utc="2026-12-13T13:00:00Z",
    )
    graph = build_m32_analysis_graph(analysis_input)
    initial = WorkflowState(
        decision_request_id=request.id,
        workflow_execution_id=workflow_id,
        current_task="Perform M3.2 context, evidence and risk analysis",
    )

    result = execute_m32_analysis(graph, initial)

    assert result.context_interpretation is not None
    assert result.evidence_assessment is not None
    assert result.risk_analysis is not None
    assert result.pending_checkpoint is not None


def test_m32_pending_checkpoint_does_not_auto_approve() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={"assumption_summary": None})
    workflow_id = uuid4()
    evidence_record = evidence(request.id)
    analysis_input = M32AnalysisInput(request=request, workflow_execution_id=workflow_id, contexts=(context,), evidence_records=(evidence_record,), assessment_timestamp_utc="2026-12-13T13:00:00Z")
    graph = build_m32_analysis_graph(analysis_input)
    pending = execute_m32_analysis(graph, WorkflowState(decision_request_id=request.id, workflow_execution_id=workflow_id))

    assert pending.status.value == "WaitingApproval"
    assert pending.human_response is None


def test_m32_matching_rejection_is_terminal() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={"assumption_summary": None})
    workflow_id = uuid4()
    evidence_record = evidence(request.id)
    analysis_input = M32AnalysisInput(request=request, workflow_execution_id=workflow_id, contexts=(context,), evidence_records=(evidence_record,), assessment_timestamp_utc="2026-12-13T13:00:00Z")
    graph = build_m32_analysis_graph(analysis_input)
    pending = execute_m32_analysis(graph, WorkflowState(decision_request_id=request.id, workflow_execution_id=workflow_id))
    checkpoint = pending.pending_checkpoint
    assert checkpoint is not None

    rejected = pending.update(human_response=HumanCheckpointResponse(checkpoint_id=checkpoint.checkpoint_id, status=HumanResponseStatus.REJECT))
    stopped = execute_m32_analysis(graph, rejected)
    replayed = execute_m32_analysis(graph, stopped)

    assert stopped.status.value == "Stopped"
    assert replayed.status.value == "Stopped"


def test_superseded_context_difference_does_not_create_ambiguity() -> None:
    request = decision_request()
    first = decision_context(request.id)
    second = first.model_copy(update={
        "id": uuid4(),
        "version": 2,
        "objective": "Choose a different investment objective",
        "scope": "Different investment scope",
    })

    result = ContextInterpretationAgent().interpret(
        context_execution(request.id, uuid4()),
        ContextInterpretationInput(request=request, contexts=(first, second)),
    )

    assert result.objective_summary == second.objective
    assert result.context_reference_ids == tuple(sorted((first.id, second.id), key=str))
    assert not any("conflicting" in item for item in result.ambiguities)


def test_equal_version_context_disagreement_is_preserved_as_ambiguity() -> None:
    request = decision_request()
    first = decision_context(request.id)
    second = first.model_copy(update={
        "id": uuid4(),
        "objective": "Choose a distinct objective at the same version",
    })

    result = interpret_context(request, first, second)

    assert result.objective_summary == max((first, second), key=lambda item: str(item.id)).objective
    assert "Multiple matching contexts provide conflicting decision objectives" in result.ambiguities
    risk_result = assess_risks(request, result, assess_evidence(request, result))
    assert risk_result.requires_human_review is True
    assert risk_result.risk_records == ()


@pytest.mark.parametrize(
    ("field", "different", "label"),
    [
        ("constraints", ["Another budget limit"], "constraints"),
        ("stakeholders", ["Legal team"], "stakeholders"),
        ("assumption_summary", "An unvalidated approval is required", "assumption summary"),
        ("decision_horizon_start", date(2027, 2, 1), "decision horizon start"),
        ("decision_horizon_end", date(2028, 1, 1), "decision horizon end"),
        ("data_cutoff_at_utc", None, "data cutoff"),
        ("status", "Superseded", "status"),
    ],
)
def test_latest_context_field_disagreement_is_preserved_and_requests_review(field, different, label) -> None:
    request = decision_request()
    first = decision_context(request.id)
    second = first.model_copy(update={"id": uuid4(), field: different})

    result = interpret_context(request, first, second)

    assert f"Confirm the authoritative {label}" in result.clarification_items
    assert any(
        f"conflicting {label}" in ambiguity
        and str(first.id) in ambiguity
        and str(second.id) in ambiguity
        and repr(getattr(first, field)) in ambiguity
        and repr(getattr(second, field)) in ambiguity
        for ambiguity in result.ambiguities
    )
    assert interpret_context(request, second, first) == result
    risk_result = assess_risks(request, result, assess_evidence(request, result))
    assert risk_result.requires_human_review is True


def test_superseded_decision_relevant_field_differences_do_not_require_review() -> None:
    request = decision_request()
    older = decision_context(request.id)
    newer = older.model_copy(update={
        "id": uuid4(), "version": 2,
        "constraints": ["New constraint"],
        "stakeholders": ["New stakeholder"],
        "assumption_summary": "New assumption",
        "decision_horizon_end": date(2028, 1, 1),
        "data_cutoff_at_utc": None,
    })

    result = interpret_context(request, older, newer)

    assert not any("conflicting" in ambiguity for ambiguity in result.ambiguities)
    assert result.key_constraints == ("New constraint",)
    assert result.assumptions == ("New assumption",)


def test_out_of_scope_context_is_rejected() -> None:
    request = decision_request()
    foreign = decision_context(uuid4())

    with pytest.raises(ValueError):
        ContextInterpretationAgent().interpret(
            context_execution(request.id, uuid4()),
            ContextInterpretationInput(request=request, contexts=(foreign,)),
        )


def test_authorised_incomplete_evidence_is_not_reliable() -> None:
    request = decision_request()
    context = decision_context(request.id)
    interpreted = ContextInterpretationAgent().interpret(
        context_execution(request.id, uuid4()),
        ContextInterpretationInput(request=request, contexts=(context,)),
    )
    incomplete = EvidenceRecord.model_validate({
        **evidence(request.id).model_dump(),
        "observed_at_utc": None,
        "retrieved_at_utc": None,
    })

    result = EvidenceProcessingAgent().assess(
        ExecutionContext(
            decision_request_id=request.id,
            workflow_execution_id=uuid4(),
            agent_execution_id=uuid4(),
            agent_id="enterprise-evidence-processor",
            agent_role="EvidenceProcessor",
            allowed_capabilities=("process_enterprise_evidence",),
            task_scope="Assess supplied evidence provenance and relevance",
        ),
        EvidenceProcessingInput(request=request, evidence_records=(incomplete,), context_interpretation=interpreted),
    )

    assessment = result.assessments[0]
    assert assessment.explicitly_authorised is True
    assert assessment.completeness.value == "Incomplete"
    assert assessment.reliability.value == "Unknown"


def test_synthetic_evidence_remains_synthetic_and_unreliable() -> None:
    request = decision_request()
    context = decision_context(request.id)
    interpreted = ContextInterpretationAgent().interpret(
        context_execution(request.id, uuid4()),
        ContextInterpretationInput(request=request, contexts=(context,)),
    )
    synthetic = evidence(request.id, authorised=False)

    result = EvidenceProcessingAgent().assess(
        ExecutionContext(
            decision_request_id=request.id,
            workflow_execution_id=uuid4(),
            agent_execution_id=uuid4(),
            agent_id="enterprise-evidence-processor",
            agent_role="EvidenceProcessor",
            allowed_capabilities=("process_enterprise_evidence",),
            task_scope="Assess supplied evidence provenance and relevance",
        ),
        EvidenceProcessingInput(request=request, evidence_records=(synthetic,), context_interpretation=interpreted),
    )

    assessment = result.assessments[0]
    assert assessment.provenance_classification.value == "SyntheticData"
    assert assessment.explicitly_authorised is False
    assert assessment.reliability.value == "Unknown"


def test_content_hash_is_format_valid_but_payload_is_not_claimed_verified() -> None:
    request = decision_request()
    context = decision_context(request.id)
    interpreted = ContextInterpretationAgent().interpret(
        context_execution(request.id, uuid4()),
        ContextInterpretationInput(request=request, contexts=(context,)),
    )
    evidence_record = evidence(request.id)

    result = EvidenceProcessingAgent().assess(
        ExecutionContext(
            decision_request_id=request.id,
            workflow_execution_id=uuid4(),
            agent_execution_id=uuid4(),
            agent_id="enterprise-evidence-processor",
            agent_role="EvidenceProcessor",
            allowed_capabilities=("process_enterprise_evidence",),
            task_scope="Assess supplied evidence provenance and relevance",
        ),
        EvidenceProcessingInput(request=request, evidence_records=(evidence_record,), context_interpretation=interpreted),
    )

    assessment = result.assessments[0]
    assert assessment.integrity.value == "NotCheckable"
    assert any("cannot be deterministically verified" in item for item in assessment.limitations)


def test_high_confidence_alone_does_not_establish_reliability() -> None:
    request = decision_request()
    interpretation = interpret_context(request, decision_context(request.id))
    high_confidence = evidence(request.id, confidence="High")

    assessment = assess_evidence(request, interpretation, high_confidence).assessments[0]

    assert assessment.reliability.value == "Unknown"


def test_low_confidence_is_preserved_as_a_reliability_limitation() -> None:
    request = decision_request()
    interpretation = interpret_context(request, decision_context(request.id))
    low_confidence = evidence(request.id, confidence="Low")

    assessment = assess_evidence(request, interpretation, low_confidence).assessments[0]

    assert assessment.confidence.value == "Low"
    assert assessment.reliability.value == "Limited"


def test_constraint_without_identified_violation_does_not_generate_risk() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={
        "constraints": ["Entry budget must not exceed EUR 500,000"],
        "assumption_summary": None,
    })
    interpretation = interpret_context(request, context)
    positive = evidence(request.id, payload={"estimated_entry_cost": 250000, "currency": "EUR"})
    evidence_result = assess_evidence(request, interpretation, positive)

    risk_result = assess_risks(request, interpretation, evidence_result)

    assert risk_result.assessments == ()
    assert risk_result.risk_records == ()


def test_cost_evidence_above_explicit_budget_generates_traceable_risk() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={
        "constraints": ["Entry budget must not exceed EUR 500,000"],
        "assumption_summary": None,
    })
    interpretation = interpret_context(request, context)
    cost_evidence = evidence(request.id, payload={"estimated_entry_cost": 650000, "currency": "EUR"})

    risk_result = assess_risks(request, interpretation, assess_evidence(request, interpretation, cost_evidence))

    assert len(risk_result.risk_records) == 1
    risk = risk_result.risk_records[0]
    assert risk.category == "BudgetConstraint"
    assert risk.evidence_ids == [cost_evidence.id]
    assert risk.probability_state.value == "InsufficientEvidence"
    assert risk.impact_state.value == "InsufficientEvidence"
    assert risk.probability_assessment is None
    assert risk.impact_assessment is None
    assert risk.risk_score is None
    assert risk.decision_request_id == request.id


@pytest.mark.parametrize(
    ("constraint", "payload", "expected"),
    [
        ("Entry budget must not exceed EUR 500,000", {"estimated_entry_cost": 650000, "currency": "EUR"}, True),
        ("Entry budget must not exceed EUR 500,000", {"estimated_entry_cost": 500000, "currency": "EUR"}, False),
        ("Entry budget must not exceed EUR 500,000", {"estimated_entry_cost": 499999, "currency": "EUR"}, False),
        ("Entry budget must not exceed EUR 500,000 in 2027", {"estimated_entry_cost": 650000, "currency": "EUR"}, False),
        ("Entry budget in 2027 must not exceed EUR 500,000", {"estimated_entry_cost": 650000, "currency": "EUR"}, False),
        ("Entry budget must not exceed EUR 500,000 to 600,000", {"estimated_entry_cost": 650000, "currency": "EUR"}, False),
        ("Entry budget must not exceed USD 500,000", {"estimated_entry_cost": 650000, "currency": "EUR"}, False),
        ("Entry budget must not exceed EUR 500,000", {"estimated_entry_cost": 650000}, False),
        ("Entry budget must not exceed EUR 500,000", {"estimated_entry_cost": "NaN", "currency": "EUR"}, False),
        ("Entry budget must not exceed EUR 500,000", {"estimated_entry_cost": "Infinity", "currency": "EUR"}, False),
        ("Entry budget must not exceed EUR NaN", {"estimated_entry_cost": 650000, "currency": "EUR"}, False),
        ("Entry budget must not exceed EUR 500,000", {"estimated_entry_cost": True, "currency": "EUR"}, False),
        ("Entry budget must not exceed EUR 500,000", {"estimated_entry_cost": 650000, "estimated_cost": 100, "currency": "EUR"}, False),
        ("Entry budget must not exceed EUR 500,000", {"estimated_entry_cost": 650000, "cost_amount": "unknown", "currency": "EUR"}, False),
        ("Entry budget must not exceed XYZ 500,000", {"estimated_entry_cost": 650000, "currency": "XYZ"}, False),
        ("Entry budget must not exceed EUR 500,000", {"estimated_entry_cost": "650,000.50", "currency": "EUR"}, True),
    ],
)
def test_budget_comparison_requires_unambiguous_amounts_and_currency(constraint, payload, expected) -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={
        "constraints": [constraint], "assumption_summary": None,
    })
    interpretation = interpret_context(request, context)
    record = evidence(request.id, payload=payload)

    result = assess_risks(request, interpretation, assess_evidence(request, interpretation, record))

    budget_risks = [risk for risk in result.risk_records if risk.category == "BudgetConstraint"]
    assert bool(budget_risks) is expected
    assert len(budget_risks) == int(expected)
    if expected:
        assert budget_risks[0].evidence_ids == [record.id]


@pytest.mark.parametrize(
    ("cost", "expected"),
    [
        pytest.param(650000.5, False, id="float-rejected"),
        pytest.param(650000, True, id="integer-accepted"),
        pytest.param("650000.50", True, id="decimal-string-accepted"),
    ],
)
def test_budget_comparison_rejects_float_costs_but_accepts_exact_values(cost, expected) -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={
        "constraints": ["Entry budget must not exceed EUR 500,000"],
        "assumption_summary": None,
    })
    interpretation = interpret_context(request, context)
    record = evidence(request.id, payload={"estimated_entry_cost": cost, "currency": "EUR"})

    result = assess_risks(request, interpretation, assess_evidence(request, interpretation, record))

    budget_risks = [risk for risk in result.risk_records if risk.category == "BudgetConstraint"]
    assert len(budget_risks) == int(expected)
    if expected:
        assert budget_risks[0].evidence_ids == [record.id]


def test_multiple_explicit_budget_constraints_are_not_arbitrarily_selected() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={
        "constraints": ["Entry budget must not exceed EUR 500,000", "Entry budget must not exceed EUR 700,000"],
        "assumption_summary": None,
    })
    interpretation = interpret_context(request, context)
    record = evidence(request.id, payload={"estimated_entry_cost": 650000, "currency": "EUR"})

    result = assess_risks(request, interpretation, assess_evidence(request, interpretation, record))

    assert not any(risk.category == "BudgetConstraint" for risk in result.risk_records)


def test_conflicting_latest_context_budgets_are_not_arbitrarily_compared() -> None:
    request = decision_request()
    first = decision_context(request.id).model_copy(update={
        "constraints": ["Entry budget must not exceed EUR 500,000"],
        "assumption_summary": None,
    })
    second = first.model_copy(update={
        "id": uuid4(),
        "constraints": ["Entry budget must not exceed EUR 700,000"],
    })
    interpretation = interpret_context(request, first, second)
    record = evidence(request.id, payload={"estimated_entry_cost": 650000, "currency": "EUR"})

    result = assess_risks(request, interpretation, assess_evidence(request, interpretation, record))

    assert not any(risk.category == "BudgetConstraint" for risk in result.risk_records)
    assert result.requires_human_review is True


def test_explicit_adverse_evidence_generates_evidence_supported_risk() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={"assumption_summary": None})
    interpretation = interpret_context(request, context)
    adverse = evidence(request.id, payload={"regulatory_status": "restricted", "currency": "EUR"})

    risk_result = assess_risks(request, interpretation, assess_evidence(request, interpretation, adverse))

    assert len(risk_result.risk_records) == 1
    risk = risk_result.risk_records[0]
    assert risk.category == "regulatory"
    assert risk.evidence_ids == [adverse.id]
    assert "restricted" in risk.description
    assert risk.probability_state.value == "InsufficientEvidence"
    assert risk.impact_state.value == "InsufficientEvidence"
    assert risk.risk_score is None


def test_negated_adverse_marker_does_not_generate_risk() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={"assumption_summary": None})
    interpretation = interpret_context(request, context)
    evidence_record = evidence(request.id, payload={"regulatory_status": "not restricted"})

    result = assess_risks(request, interpretation, assess_evidence(request, interpretation, evidence_record))

    assert result.assessments == ()
    assert result.risk_records == ()


@pytest.mark.parametrize(
    ("statement", "category", "expected"),
    [
        ("restricted", "regulatory", True),
        ("not restricted", "regulatory", False),
        ("not currently restricted", "regulatory", False),
        ("no longer restricted", "regulatory", False),
        ("never restricted", "regulatory", False),
        ("declining", "market_demand", True),
        ("not currently declining", "market_demand", False),
        ("no longer falling", "market_demand", False),
        ("disruption", "operational", True),
        ("without any disruption", "operational", False),
        ("no longer experiencing shortage", "operational", False),
        ("not currently failed", "operational", False),
    ],
)
def test_adverse_marker_negation_is_scoped_to_each_occurrence(statement, category, expected) -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={"assumption_summary": None})
    interpretation = interpret_context(request, context)
    record = evidence(request.id, payload={"observation": statement})

    result = assess_risks(request, interpretation, assess_evidence(request, interpretation, record))

    assert any(risk.category == category for risk in result.risk_records) is expected


def test_negated_marker_in_one_field_does_not_suppress_positive_occurrence_in_another() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={"assumption_summary": None})
    interpretation = interpret_context(request, context)
    record = evidence(request.id, payload={
        "historical": "not restricted",
        "current": "restricted",
    })

    result = assess_risks(request, interpretation, assess_evidence(request, interpretation, record))

    assert [risk.category for risk in result.risk_records] == ["regulatory"]


def test_unauthorised_adverse_payload_is_not_an_established_supported_risk() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={"assumption_summary": None})
    interpretation = interpret_context(request, context)
    unauthorised = evidence(
        request.id,
        authorised=False,
        payload={"regulatory_status": "restricted"},
    )
    risk_result = assess_risks(
        request,
        interpretation,
        assess_evidence(request, interpretation, unauthorised),
    )

    assert not any(item.basis == RiskBasis.EVIDENCE_SUPPORTED for item in risk_result.assessments)
    assert any(item.basis == RiskBasis.EVIDENCE_QUALITY for item in risk_result.assessments)
    assert risk_result.requires_human_review is True


def test_explicit_unvalidated_material_assumption_is_hypothetical_risk() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={
        "assumption_summary": "The decision depends on unvalidated regulatory approval status",
    })
    interpretation = interpret_context(request, context)
    evidence_result = assess_evidence(request, interpretation)

    risk_result = assess_risks(request, interpretation, evidence_result)

    assert len(risk_result.risk_records) == 1
    risk = risk_result.risk_records[0]
    assert risk.category == "AssumptionBasedPotentialRisk"
    assert risk.evidence_ids == []
    assert "depends on unvalidated regulatory approval" in risk.description
    assert risk.probability_assessment is None
    assert risk.impact_assessment is None
    assert risk.risk_score is None
    assert risk_result.assessments[0].basis == RiskBasis.HYPOTHETICAL


def test_noncritical_missing_stakeholder_requires_clarification_not_risk() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={
        "stakeholders": None,
        "assumption_summary": "No material assumptions supplied",
    })
    interpretation = interpret_context(request, context)
    risk_result = assess_risks(request, interpretation, assess_evidence(request, interpretation))

    assert "stakeholders" in interpretation.missing_information
    assert risk_result.clarification_items
    assert risk_result.risk_records == ()
    assert risk_result.requires_human_review is False


def test_critical_missing_information_requires_review_without_forced_risk() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={"decision_horizon_start": None, "decision_horizon_end": None})
    interpretation = interpret_context(request, context)
    risk_result = assess_risks(request, interpretation, assess_evidence(request, interpretation))

    assert risk_result.requires_human_review is True
    assert any("Decision-critical information is missing" in reason for reason in risk_result.human_review_reasons)


def test_positive_complete_authorised_evidence_does_not_create_evidence_supported_risk() -> None:
    request = decision_request()
    context = decision_context(request.id)
    evidence_record = evidence(request.id)
    context_result = ContextInterpretationAgent().interpret(
        context_execution(request.id, uuid4()),
        ContextInterpretationInput(request=request, contexts=(context,)),
    )
    evidence_result = EvidenceProcessingAgent().assess(
        ExecutionContext(
            decision_request_id=request.id,
            workflow_execution_id=uuid4(),
            agent_execution_id=uuid4(),
            agent_id="enterprise-evidence-processor",
            agent_role="EvidenceProcessor",
            allowed_capabilities=("process_enterprise_evidence",),
            task_scope="Assess supplied evidence provenance and relevance",
        ),
        EvidenceProcessingInput(request=request, evidence_records=(evidence_record,), context_interpretation=context_result),
    )

    result = RiskAnalysisAgent().assess(
        ExecutionContext(
            decision_request_id=request.id,
            workflow_execution_id=uuid4(),
            agent_execution_id=uuid4(),
            agent_id="enterprise-risk-analyzer",
            agent_role="RiskAnalyzer",
            allowed_capabilities=("identify_assess_risks",),
            task_scope="Identify and assess risks without MCDA conversion",
        ),
        RiskAnalysisInput(request=request, context_interpretation=context_result, evidence_assessment=evidence_result, assessment_timestamp_utc="2026-12-13T13:00:00Z"),
    )

    assert result.assessments == ()
    assert result.risk_records == ()
    assert result.requires_human_review is False


def test_repeated_risk_assessment_has_stable_change_sensitive_identity() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={"assumption_summary": None})
    context_result = interpret_context(request, context)
    first_evidence = evidence(request.id, payload={"regulatory_status": "restricted"})
    second_evidence = evidence(request.id, payload={"regulatory_status": "prohibited"})
    agent = RiskAnalysisAgent()
    execution = ExecutionContext(
        decision_request_id=request.id, workflow_execution_id=uuid4(),
        agent_execution_id=uuid4(), agent_id=agent.contract.agent_id,
        agent_role=agent.contract.role,
        allowed_capabilities=agent.contract.permitted_capabilities,
        task_scope="Identify and assess risks without MCDA conversion",
    )
    first_result = agent.assess(
        execution,
        RiskAnalysisInput(
            request=request,
            context_interpretation=context_result,
            evidence_assessment=assess_evidence(request, context_result, first_evidence),
            assessment_timestamp_utc="2026-12-13T13:00:00Z",
        ),
    )
    repeated_result = agent.assess(
        execution,
        RiskAnalysisInput(
            request=request,
            context_interpretation=context_result,
            evidence_assessment=assess_evidence(request, context_result, first_evidence),
            assessment_timestamp_utc="2026-12-13T13:00:00Z",
        ),
    )
    changed_result = agent.assess(
        execution,
        RiskAnalysisInput(
            request=request,
            context_interpretation=context_result,
            evidence_assessment=assess_evidence(request, context_result, second_evidence),
            assessment_timestamp_utc="2026-12-13T13:00:00Z",
        ),
    )
    changed_same_id = first_evidence.model_copy(update={
        "payload": {"regulatory_status": "prohibited"},
    })
    changed_same_id_result = agent.assess(
        execution,
        RiskAnalysisInput(
            request=request,
            context_interpretation=context_result,
            evidence_assessment=assess_evidence(request, context_result, changed_same_id),
            assessment_timestamp_utc="2026-12-13T13:00:00Z",
        ),
    )

    assert len(first_result.risk_records) == 1
    assert tuple(risk.id for risk in first_result.risk_records) == tuple(risk.id for risk in repeated_result.risk_records)
    assert first_result.risk_records[0].id != changed_result.risk_records[0].id
    assert first_result.risk_records[0].id != changed_same_id_result.risk_records[0].id


def test_risk_acceptance_validates_and_preserves_unrelated_entities() -> None:
    request = decision_request()
    context = decision_context(request.id).model_copy(update={"assumption_summary": None})
    alternative = StrategicAlternative.model_validate({
        "id": uuid4(),
        "decision_request_id": request.id,
        "name": "Alternative A",
        "description": "Synthetic alternative",
        "status": "Proposed",
        "source_type": "HumanProposed",
        "source_execution_id": None,
        "created_at_utc": "2026-12-13T12:00:00Z",
    })
    evidence_record = evidence(request.id, payload={"regulatory_status": "restricted"})
    initial = DecisionRequestAggregateInput(request=request, contexts=(context,), alternatives=(alternative,), evidence_records=(evidence_record,))
    facade = ApplicationFacade()
    facade.create_request(initial)

    context_result = ContextInterpretationAgent().interpret(context_execution(request.id, uuid4()), ContextInterpretationInput(request=request, contexts=(context,)))
    evidence_result = EvidenceProcessingAgent().assess(
        ExecutionContext(decision_request_id=request.id, workflow_execution_id=uuid4(), agent_execution_id=uuid4(), agent_id="enterprise-evidence-processor", agent_role="EvidenceProcessor", allowed_capabilities=("process_enterprise_evidence",), task_scope="Assess supplied evidence provenance and relevance"),
        EvidenceProcessingInput(request=request, evidence_records=(evidence_record,), context_interpretation=context_result),
    )
    risk_result = RiskAnalysisAgent().assess(
        ExecutionContext(decision_request_id=request.id, workflow_execution_id=uuid4(), agent_execution_id=uuid4(), agent_id="enterprise-risk-analyzer", agent_role="RiskAnalyzer", allowed_capabilities=("identify_assess_risks",), task_scope="Identify and assess risks without MCDA conversion"),
        RiskAnalysisInput(request=request, context_interpretation=context_result, evidence_assessment=evidence_result, assessment_timestamp_utc="2026-12-13T13:00:00Z"),
    )

    assert risk_result.risk_records

    integration = RiskRecordApplicationIntegration(facade=facade)
    stored = integration.accept_risk_records(request.id, risk_result.risk_records)

    assert stored.risks == risk_result.risk_records
    assert tuple(item.id for item in stored.alternatives) == (alternative.id,)
    stored_snapshot = facade.get_request(request.id).model_dump()

    with pytest.raises(DuplicateRiskRecordError):
        integration.accept_risk_records(request.id, risk_result.risk_records)
    assert facade.get_request(request.id).model_dump() == stored_snapshot

    foreign_record = risk_result.risk_records[0].model_copy(update={"decision_request_id": uuid4()})
    with pytest.raises(RiskRecordOutOfScopeError):
        integration.accept_risk_records(request.id, (foreign_record,))
    assert facade.get_request(request.id).model_dump() == stored_snapshot
