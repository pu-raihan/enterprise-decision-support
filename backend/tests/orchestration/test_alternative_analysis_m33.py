from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.domain.common import DecisionContextStatus, StrategicAlternativeSourceType, StrategicAlternativeStatus
from backend.domain.evidence import EvidenceStatus
from backend.domain.workflow import AgentExecution, WorkflowExecution
from backend.integration.alternative_provenance import validate_alternative_source_executions
from backend.orchestration.alternative_analysis import (
    TASK_SCOPE,
    AlternativeAnalysisAgent,
    AlternativeAnalysisInput,
    AlternativeCandidate,
    AssessmentBasis,
    CandidateAssessment,
)
from backend.orchestration.contracts import ExecutionContext
from backend.tests.orchestration.test_m32_analysis import decision_context, decision_request, evidence


NOW = "2026-12-13T13:00:00Z"


def make_input(*, with_candidate=True):
    request = decision_request()
    decision_ctx = decision_context(request.id)
    record = evidence(request.id)
    agent = AlternativeAnalysisAgent()
    workflow = WorkflowExecution(
        id=uuid4(), decision_request_id=request.id, workflow_version="1.0.0",
        status="Running", started_at_utc=NOW, created_at_utc=NOW,
    )
    execution = AgentExecution(
        id=uuid4(), workflow_execution_id=workflow.id,
        agent_role=agent.contract.role, task_scope=TASK_SCOPE, status="Running",
        tool_permissions={"allowed_tools": ()}, started_at_utc=NOW,
    )
    context = ExecutionContext(
        decision_request_id=request.id, workflow_execution_id=workflow.id,
        agent_execution_id=execution.id, agent_id=agent.contract.agent_id,
        agent_role=agent.contract.role, task_scope=TASK_SCOPE,
        allowed_capabilities=agent.contract.permitted_capabilities,
        context_ids=(decision_ctx.id,), evidence_ids=(record.id,),
    )
    candidate = AlternativeCandidate(
        id=uuid4(), name="Candidate A", description="A supplied option",
        assessments=(
            CandidateAssessment(
                aspect="Operational feasibility", assessment="Potentially feasible",
                basis="Hypothesis", evidence_ids=(record.id,),
                uncertainties=("Availability remains unconfirmed",),
            ),
            CandidateAssessment(
                aspect="Cost", assessment="Costs have not been estimated", basis="Reported",
            ),
        ),
    )
    input = AlternativeAnalysisInput(
        request=request, workflow=workflow, agent_execution=execution,
        contexts=(decision_ctx,), evidence_records=(record,),
        candidates=(candidate,) if with_candidate else (), created_at_utc=NOW,
    )
    return agent, context, input


def test_supplied_candidates_and_qualitative_assessments_preserve_provenance():
    agent, context, input = make_input()
    before = input.model_dump()

    result = agent.analyze(context, input)

    assert input.model_dump() == before
    alternative, = result.alternatives
    evaluation, = result.evaluations
    candidate = input.candidates[0]
    assert (alternative.id, alternative.name, alternative.description) == (
        candidate.id, candidate.name, candidate.description,
    )
    assert alternative.decision_request_id == input.request.id
    assert alternative.source_type == StrategicAlternativeSourceType.AGENT_GENERATED
    assert alternative.status == StrategicAlternativeStatus.PROPOSED
    assert alternative.source_execution_id == context.agent_execution_id
    assert alternative.created_at_utc == input.created_at_utc
    assert validate_alternative_source_executions(
        input.request, result.alternatives, (input.workflow,), (input.agent_execution,),
    ).is_valid
    assert evaluation.alternative_id == candidate.id
    assert evaluation.assessments[0].basis == AssessmentBasis.HYPOTHESIS
    assert evaluation.assessments[0].uncertainties == ("Availability remains unconfirmed",)
    assert evaluation.assessments[0].evidence[0].evidence_id == input.evidence_records[0].id
    assert evaluation.assessments[1].basis == AssessmentBasis.REPORTED
    assert evaluation.assessments[1].evidence == ()
    assert result.requires_human_review
    assert agent.analyze(context, input) == result


def test_empty_candidates_do_not_generate_alternatives():
    agent, context, input = make_input(with_candidate=False)
    result = agent.analyze(context, input)
    assert result.alternatives == ()
    assert result.evaluations == ()
    assert result.requires_human_review


def test_constraints_from_all_supplied_contexts_are_never_marked_compliant():
    agent, context, input = make_input()
    other = input.contexts[0].model_copy(update={
        "id": uuid4(), "version": 2, "constraints": ["A conflicting constraint"],
        "status": DecisionContextStatus.SUPERSEDED,
    })
    context = context.model_copy(update={"context_ids": (*context.context_ids, other.id)})
    result = agent.analyze(context, input.model_copy(update={"contexts": (*input.contexts, other)}))
    considerations = result.evaluations[0].constraints
    assert [item.constraint for item in considerations] == [
        *input.contexts[0].constraints, "A conflicting constraint",
    ]
    assert all(item.compliance == "Not assessed" for item in considerations)
    assert considerations[-1].context_id == other.id
    assert considerations[-1].context_version == 2
    assert considerations[-1].context_status.value == "Superseded"
    assert any("human review" in item for item in result.evaluations[0].uncertainties)


def test_missing_assessments_and_constraints_are_explicit_uncertainties():
    agent, context, input = make_input()
    candidate = input.candidates[0].model_copy(update={"assessments": ()})
    result = agent.analyze(context, input.model_copy(update={"contexts": (), "candidates": (candidate,)}))
    evaluation = result.evaluations[0]
    assert evaluation.assessments == evaluation.constraints == ()
    assert any("No qualitative" in item for item in evaluation.uncertainties)
    assert any("compliance is unknown" in item for item in evaluation.uncertainties)


def test_evidence_reference_is_not_a_claim_of_support_or_verification():
    agent, context, input = make_input()
    result = agent.analyze(context, input)
    evaluation = result.evaluations[0]
    reference = evaluation.assessments[0].evidence[0]
    assert reference.evidence_type.value == "RetrievedFact"
    assert reference.explicitly_authorised
    assert any("does not verify" in limitation for limitation in reference.limitations)
    assert any("do not establish" in item for item in evaluation.uncertainties)


def test_synthetic_and_superseded_evidence_preserves_its_limitations():
    agent, context, input = make_input()
    record = evidence(input.request.id, authorised=False).model_copy(update={"status": EvidenceStatus.SUPERSEDED})
    candidate = input.candidates[0]
    assessment = candidate.assessments[0].model_copy(update={"evidence_ids": (record.id,)})
    candidate = candidate.model_copy(update={"assessments": (assessment,)})
    context = context.model_copy(update={"evidence_ids": (record.id,)})
    input = input.model_copy(update={"evidence_records": (record,), "candidates": (candidate,)})
    ref = agent.analyze(context, input).evaluations[0].assessments[0].evidence[0]
    assert ref.evidence_type.value == "SyntheticData"
    assert ref.status.value == "Superseded"
    assert not ref.explicitly_authorised
    assert any("not an authorised retrieved fact" in item for item in ref.limitations)
    assert any("not explicitly authorised" in item for item in ref.limitations)
    assert any("Superseded" in item for item in ref.limitations)


@pytest.mark.parametrize("field,value", [
    ("agent_id", "wrong"), ("agent_role", "wrong"),
    ("task_scope", "unrelated"), ("allowed_capabilities", ()),
    ("context_ids", ()), ("evidence_ids", ()),
])
def test_execution_contract_scope_is_enforced(field, value):
    agent, context, input = make_input()
    with pytest.raises(PermissionError):
        agent.analyze(context.model_copy(update={field: value}), input)


@pytest.mark.parametrize("field", ["decision_request_id", "workflow_execution_id", "agent_execution_id"])
def test_execution_chain_mismatch_is_rejected(field):
    agent, context, input = make_input()
    with pytest.raises(ValueError):
        agent.analyze(context.model_copy(update={field: uuid4()}), input)


@pytest.mark.parametrize("field,value", [
    ("workflow_execution_id", uuid4()), ("agent_role", "different"),
    ("task_scope", "different"),
])
def test_agent_execution_snapshot_mismatch_is_rejected(field, value):
    agent, context, input = make_input()
    execution = input.agent_execution.model_copy(update={field: value})
    with pytest.raises(ValueError):
        agent.analyze(context, input.model_copy(update={"agent_execution": execution}))


def test_foreign_workflow_context_and_evidence_are_rejected():
    agent, context, input = make_input()
    foreign_id = uuid4()
    for field, altered in (
        ("workflow", input.workflow.model_copy(update={"decision_request_id": foreign_id})),
        ("contexts", (input.contexts[0].model_copy(update={"decision_request_id": foreign_id}),)),
        ("evidence_records", (input.evidence_records[0].model_copy(update={"decision_request_id": foreign_id}),)),
    ):
        with pytest.raises(ValueError):
            agent.analyze(context, input.model_copy(update={field: altered}))


def test_missing_or_foreign_evidence_reference_is_rejected():
    agent, context, input = make_input()
    assessment = input.candidates[0].assessments[0].model_copy(update={"evidence_ids": (uuid4(),)})
    candidate = input.candidates[0].model_copy(update={"assessments": (assessment,)})
    with pytest.raises(ValueError, match="absent or out-of-scope"):
        agent.analyze(context, input.model_copy(update={"candidates": (candidate,)}))


@pytest.mark.parametrize("field", ["contexts", "evidence_records", "candidates"])
def test_duplicate_ids_are_rejected(field):
    agent, context, input = make_input()
    items = getattr(input, field)
    with pytest.raises(ValueError, match="Duplicate"):
        agent.analyze(context, input.model_copy(update={field: (*items, items[0])}))


def test_duplicate_assessment_references_and_blank_candidate_text_are_invalid():
    ref = uuid4()
    with pytest.raises(ValidationError):
        CandidateAssessment(aspect="A", assessment="B", basis="Hypothesis", evidence_ids=(ref, ref))
    with pytest.raises(ValidationError):
        AlternativeCandidate(id=uuid4(), name="  ", description="B")
    with pytest.raises(ValidationError):
        CandidateAssessment(aspect="A", assessment="B", basis="Reported", uncertainties=(" ",))


def test_invalid_model_copy_is_revalidated_at_boundary():
    agent, context, input = make_input()
    candidate = input.candidates[0].model_copy(update={"name": " "})
    with pytest.raises(ValidationError):
        agent.analyze(context, input.model_copy(update={"candidates": (candidate,)}))