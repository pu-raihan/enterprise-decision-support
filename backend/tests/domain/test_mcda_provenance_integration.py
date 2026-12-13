from uuid import uuid4

from backend.domain.decision import DecisionRequest, StrategicAlternative
from backend.domain.mcda import (
    ApprovedMCDA,
    HumanMCDARevision,
    MCDAProposal,
    MCDAResult,
)
from backend.domain.workflow import (
    AgentExecution,
    ApprovalRecord,
    ToolPermissionSnapshot,
    WorkflowExecution,
)
from backend.integration.mcda_provenance import (
    APPROVED_ALTERNATIVE,
    APPROVED_APPROVAL,
    APPROVED_PROPOSAL,
    APPROVED_REVISION,
    PROPOSAL_AGENT,
    PROPOSAL_ALTERNATIVE,
    PROPOSAL_WORKFLOW,
    REQUEST_APPROVED,
    REQUEST_PROPOSAL,
    RESULT_APPROVED,
    REVISION_ALTERNATIVE,
    REVISION_APPROVAL,
    REVISION_PROPOSAL,
    validate_mcda_provenance,
)


HASH_A = "a" * 64
HASH_B = "b" * 64


def decision_request() -> DecisionRequest:
    return DecisionRequest.model_validate({
        "id": uuid4(),
        "title": "Expand into a target market",
        "category_id": "market_expansion",
        "status": "Draft",
        "created_by": "reviewer-001",
        "created_at_utc": "2026-12-10T12:00:00Z",
        "updated_at_utc": "2026-12-10T12:30:00Z",
        "requested_decision_type": "Market expansion recommendation",
    })


def alternative(request_id, *, alternative_id=None) -> StrategicAlternative:
    return StrategicAlternative.model_validate({
        "id": alternative_id or uuid4(),
        "decision_request_id": request_id,
        "name": "Partner entry",
        "description": "Enter through an authorised local partner.",
        "status": "Proposed",
        "source_type": "HumanProposed",
        "source_execution_id": None,
        "created_at_utc": "2026-12-10T12:10:00Z",
    })


def workflow(request_id, *, workflow_id=None) -> WorkflowExecution:
    return WorkflowExecution.model_validate({
        "id": workflow_id or uuid4(),
        "decision_request_id": request_id,
        "workflow_version": "1.0.0",
        "status": "Running",
        "started_at_utc": "2026-12-10T12:00:00Z",
        "completed_at_utc": None,
        "current_stage": "MCDA",
        "stopping_reason": None,
        "error_summary": None,
        "created_at_utc": "2026-12-10T11:59:00Z",
    })


def agent(workflow_id, *, agent_id=None) -> AgentExecution:
    return AgentExecution.model_validate({
        "id": agent_id or uuid4(),
        "workflow_execution_id": workflow_id,
        "agent_role": "mcda-agent",
        "task_scope": "Propose MCDA inputs",
        "status": "Running",
        "tool_permissions": ToolPermissionSnapshot(allowed_tools=("erp_read",)),
        "input_reference_ids": None,
        "output_summary": None,
        "error_record": None,
        "started_at_utc": "2026-12-10T12:00:00Z",
        "completed_at_utc": None,
        "stopping_reason": None,
    })


def approval(request_id, *, approval_id=None, action="Reject", target_type="AnyControlledType") -> ApprovalRecord:
    return ApprovalRecord.model_validate({
        "id": approval_id or uuid4(),
        "decision_request_id": request_id,
        "workflow_execution_id": None,
        "action": action,
        "checkpoint": "Uncertainty",
        "reviewer_id": "reviewer-001",
        "reviewer_role": "DecisionReviewer",
        "timestamp_utc": "2026-12-10T12:30:00Z",
        "approved_values": None,
        "modified_values": None,
        "comment": None,
        "target_entity_type": target_type,
        "target_entity_id": uuid4(),
        "status": "Active",
        "snapshot_hash": HASH_A,
    })


def proposal(
    request_id,
    agent_id,
    workflow_id,
    *,
    alternative_ids=(),
    proposal_id=None,
) -> MCDAProposal:
    proposal_id = proposal_id or uuid4()
    first = uuid4()
    second = uuid4()
    criteria = (
        {
            "id": first, "proposal_id": proposal_id, "name": "Growth", "description": "Growth",
            "direction": "Maximize", "weight": "0.4", "scale": "fixed", "fixed_minimum": "0",
            "fixed_maximum": "100", "status": "Proposed",
        },
        {
            "id": second, "proposal_id": proposal_id, "name": "Cost", "description": "Cost",
            "direction": "Minimize", "weight": "0.6", "scale": "fixed", "fixed_minimum": "0",
            "fixed_maximum": "100", "status": "Proposed",
        },
    )
    scores = tuple(
        {
            "id": uuid4(), "proposal_id": proposal_id, "alternative_id": alternative_id,
            "criterion_id": criterion["id"], "proposed_score": "50", "score_status": "Provided",
            "created_at_utc": "2026-12-10T12:00:00Z",
        }
        for alternative_id in alternative_ids
        for criterion in criteria
    )
    return MCDAProposal.model_validate({
        "id": proposal_id,
        "decision_request_id": request_id,
        "agent_execution_id": agent_id,
        "workflow_execution_id": workflow_id,
        "status": "Proposed",
        "calculation_method": "WeightedSum",
        "normalization_method": "FixedScale0To1",
        "proposed_weight_sum": "1.0",
        "created_at_utc": "2026-12-10T12:00:00Z",
        "criteria": criteria,
        "alternative_scores": scores,
    })


def revision(proposal_id, approval_id, *, alternative_ids=(), revision_id=None) -> HumanMCDARevision:
    revision_id = revision_id or uuid4()
    criteria = tuple(
        {
            "id": uuid4(), "revision_id": revision_id, "criterion_key": key, "name": key,
            "description": key, "direction": "Maximize", "weight": weight, "fixed_minimum": "0",
            "fixed_maximum": "100", "scale_validity_status": "Valid",
        }
        for key, weight in (("growth", "0.5"), ("cost", "0.5"))
    )
    scores = tuple(
        {
            "id": uuid4(), "revision_id": revision_id, "alternative_id": alternative_id,
            "criterion_key": "growth", "revised_score": "60", "missing_score": False,
        }
        for alternative_id in alternative_ids
    )
    return HumanMCDARevision.model_validate({
        "id": revision_id,
        "source_proposal_id": proposal_id,
        "approval_record_id": approval_id,
        "calculation_method": "WeightedSum",
        "normalization_method": "ApprovedFixedScale0To1",
        "reviewer_id": "reviewer-001",
        "reviewer_role": "DecisionReviewer",
        "created_at_utc": "2026-12-10T12:20:00Z",
        "status": "Active",
        "criteria": criteria,
        "alternative_scores": scores,
    })


def approved_mcda(
    request_id,
    proposal_id,
    approval_id,
    alternative_ids,
    *,
    revision_id=None,
    approved_id=None,
    input_hash=HASH_A,
) -> ApprovedMCDA:
    return ApprovedMCDA.model_validate({
        "id": approved_id or uuid4(),
        "decision_request_id": request_id,
        "source_proposal_id": proposal_id,
        "revision_id": revision_id,
        "approval_record_id": approval_id,
        "calculation_method": "WeightedSum",
        "normalization_method": "ApprovedFixedScale0To1",
        "approved_at_utc": "2026-12-10T12:40:00Z",
        "reviewer_id": "reviewer-001",
        "reviewer_role": "DecisionReviewer",
        "input_hash": input_hash,
        "status": "Approved",
        "alternative_ids": alternative_ids,
        "criteria": (
            {
                "criterion_key": "growth", "name": "Growth", "description": "Growth",
                "direction": "Maximize", "weight": "0.5", "fixed_minimum": "0",
                "fixed_maximum": "100", "scale_validity_status": "Valid",
            },
            {
                "criterion_key": "cost", "name": "Cost", "description": "Cost",
                "direction": "Minimize", "weight": "0.5", "fixed_minimum": "0",
                "fixed_maximum": "100", "scale_validity_status": "Valid",
            },
        ),
    })


def result(approved_id, *, input_hash=HASH_A, result_id=None) -> MCDAResult:
    return MCDAResult.model_validate({
        "id": result_id or uuid4(),
        "approved_mcda_id": approved_id,
        "engine_version": "1.0.0",
        "calculation_method": "WeightedSum",
        "calculation_version": "1.0.0",
        "calculation_timestamp_utc": "2026-12-10T12:50:00Z",
        "input_hash": input_hash,
        "status": "Calculated",
        "ranking_status": "Complete",
        "alternative_ranking": ({
            "alternative_id": uuid4(), "weighted_score": "0.8", "rank": 1, "status": "Valid",
        },),
    })


def run(
    request,
    *,
    alternatives=(),
    workflows=(),
    agents=(),
    approvals=(),
    proposals=(),
    revisions=(),
    approved=(),
    results=(),
):
    return validate_mcda_provenance(
        request,
        alternatives,
        workflows,
        agents,
        approvals,
        proposals,
        revisions,
        approved,
        results,
    )


def complete_graph():
    request = decision_request()
    alternatives = (alternative(request.id), alternative(request.id))
    alternative_ids = tuple(item.id for item in alternatives)
    workflow_record = workflow(request.id)
    agent_record = agent(workflow_record.id)
    revision_approval = approval(request.id)
    approved_approval = approval(request.id)
    proposal_record = proposal(
        request.id, agent_record.id, workflow_record.id, alternative_ids=alternative_ids,
    )
    revision_record = revision(
        proposal_record.id, revision_approval.id, alternative_ids=alternative_ids,
    )
    approved_record = approved_mcda(
        request.id, proposal_record.id, approved_approval.id, alternative_ids,
        revision_id=revision_record.id,
    )
    return {
        "request": request,
        "alternatives": alternatives,
        "workflows": (workflow_record,),
        "agents": (agent_record,),
        "approvals": (revision_approval, approved_approval),
        "proposals": (proposal_record,),
        "revisions": (revision_record,),
        "approved": (approved_record,),
        "results": (result(approved_record.id),),
    }


def relationships(report) -> list[str]:
    return [issue.relationship for issue in report.issues]


# --- Valid graphs ------------------------------------------------------------


def test_complete_chain_with_revision_is_valid() -> None:
    assert run(**complete_graph()).is_valid is True


def test_direct_proposal_to_approved_snapshot_without_revision_is_valid() -> None:
    graph = complete_graph()
    request = graph["request"]
    proposal_record = graph["proposals"][0]
    approved_record = approved_mcda(
        request.id,
        proposal_record.id,
        graph["approvals"][1].id,
        tuple(item.id for item in graph["alternatives"]),
    )
    graph["revisions"] = ()
    graph["approved"] = (approved_record,)
    graph["results"] = (result(approved_record.id),)
    assert run(**graph).is_valid is True


def test_empty_collections_are_valid() -> None:
    assert run(decision_request()).is_valid is True


def test_proposal_without_revision_or_approved_snapshot_is_valid() -> None:
    graph = complete_graph()
    graph["revisions"] = ()
    graph["approved"] = ()
    graph["results"] = ()
    assert run(**graph).is_valid is True


def test_approval_state_is_not_inferred_from_action_status_or_target_type() -> None:
    graph = complete_graph()
    request = graph["request"]
    rejected = approval(request.id, action="Reject", target_type="SomethingElse")
    deferred = approval(request.id, action="Defer", target_type="MCDAProposal")
    revision_record = revision(graph["proposals"][0].id, rejected.id)
    approved_record = approved_mcda(
        request.id,
        graph["proposals"][0].id,
        deferred.id,
        (graph["alternatives"][0].id,),
        revision_id=revision_record.id,
    )
    graph.update(
        approvals=(rejected, deferred),
        revisions=(revision_record,),
        approved=(approved_record,),
        results=(),
    )
    assert run(**graph).is_valid is True


# --- Proposals ----------------------------------------------------------------


def test_proposal_ownership_mismatch() -> None:
    graph = complete_graph()
    foreign = proposal(
        uuid4(), graph["agents"][0].id, graph["workflows"][0].id,
    )
    graph["proposals"] = (graph["proposals"][0], foreign)
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == REQUEST_PROPOSAL
    assert issue.source_entity_type == "DecisionRequest"
    assert issue.source_entity_id == graph["request"].id
    assert issue.target_entity_type == "MCDAProposal"
    assert issue.target_entity_id == foreign.id
    assert issue.explanation == "The MCDA proposal references a different decision request."


def test_duplicate_proposal_ids_are_reported_once_in_first_occurrence_order() -> None:
    graph = complete_graph()
    request = graph["request"]
    first_id, second_id = uuid4(), uuid4()
    records = tuple(
        proposal(request.id, graph["agents"][0].id, graph["workflows"][0].id, proposal_id=item_id)
        for item_id in (second_id, first_id, second_id, first_id, second_id)
    )
    graph.update(proposals=records, revisions=(), approved=(), results=())
    report = run(**graph)

    assert [issue.target_entity_id for issue in report.issues] == [second_id, first_id]
    for issue in report.issues:
        assert issue.relationship == REQUEST_PROPOSAL
        assert issue.source_entity_id == request.id
        assert issue.explanation == "Multiple supplied MCDA proposals use the same proposal ID."


def test_duplicate_proposal_lookup_uses_first_occurrence() -> None:
    graph = complete_graph()
    request = graph["request"]
    existing = graph["proposals"][0]
    foreign_duplicate = proposal(
        uuid4(), graph["agents"][0].id, graph["workflows"][0].id, proposal_id=existing.id,
    )
    graph["proposals"] = (existing, foreign_duplicate)
    report = run(**graph)

    # The first occurrence is in scope, so provenance references resolve; only ownership and duplicate issues exist.
    assert relationships(report) == [REQUEST_PROPOSAL, REQUEST_PROPOSAL]

    graph["proposals"] = (foreign_duplicate, existing)
    reversed_report = run(**graph)
    assert any(
        issue.relationship == APPROVED_PROPOSAL
        and issue.explanation == "The approved MCDA references a source proposal outside the supplied request's scope."
        for issue in reversed_report.issues
    )
    assert request.id == graph["request"].id


def test_proposal_references_missing_agent() -> None:
    graph = complete_graph()
    missing_agent_id = uuid4()
    record = proposal(graph["request"].id, missing_agent_id, graph["workflows"][0].id)
    graph.update(proposals=(record,), revisions=(), approved=(), results=())
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == PROPOSAL_AGENT
    assert issue.source_entity_type == "MCDAProposal"
    assert issue.source_entity_id == record.id
    assert issue.target_entity_type == "AgentExecution"
    assert issue.target_entity_id == missing_agent_id
    assert issue.explanation == (
        "The MCDA proposal references an agent execution absent from the supplied agent collection."
    )


def test_proposal_references_missing_workflow() -> None:
    graph = complete_graph()
    missing_workflow_id = uuid4()
    record = proposal(graph["request"].id, graph["agents"][0].id, missing_workflow_id)
    graph.update(proposals=(record,), revisions=(), approved=(), results=())
    report = run(**graph)

    assert relationships(report) == [PROPOSAL_AGENT, PROPOSAL_WORKFLOW]
    workflow_issue = report.issues[1]
    assert workflow_issue.source_entity_type == "MCDAProposal"
    assert workflow_issue.source_entity_id == record.id
    assert workflow_issue.target_entity_type == "WorkflowExecution"
    assert workflow_issue.target_entity_id == missing_workflow_id
    assert workflow_issue.explanation == (
        "The MCDA proposal references a workflow execution absent from the supplied workflow collection."
    )


def test_proposal_workflow_outside_request_scope() -> None:
    graph = complete_graph()
    foreign_workflow = workflow(uuid4())
    foreign_agent = agent(foreign_workflow.id)
    record = proposal(graph["request"].id, foreign_agent.id, foreign_workflow.id)
    graph.update(
        workflows=(foreign_workflow,),
        agents=(foreign_agent,),
        proposals=(record,),
        revisions=(),
        approved=(),
        results=(),
    )
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == PROPOSAL_WORKFLOW
    assert issue.target_entity_id == foreign_workflow.id
    assert issue.explanation == (
        "The MCDA proposal references a workflow execution outside the supplied request's workflow scope."
    )


def test_proposal_agent_and_workflow_inconsistency() -> None:
    graph = complete_graph()
    other_workflow = workflow(graph["request"].id)
    record = proposal(graph["request"].id, graph["agents"][0].id, other_workflow.id)
    graph.update(
        workflows=(graph["workflows"][0], other_workflow),
        proposals=(record,),
        revisions=(),
        approved=(),
        results=(),
    )
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == PROPOSAL_AGENT
    assert issue.source_entity_id == record.id
    assert issue.target_entity_id == graph["agents"][0].id
    assert issue.explanation == (
        "The MCDA proposal workflow is different from the workflow of the referenced agent execution."
    )


def test_proposal_scores_unresolved_and_foreign_alternatives() -> None:
    graph = complete_graph()
    request = graph["request"]
    valid_alternative = graph["alternatives"][0]
    foreign_alternative = alternative(uuid4())
    missing_alternative_id = uuid4()
    record = proposal(
        request.id,
        graph["agents"][0].id,
        graph["workflows"][0].id,
        alternative_ids=(missing_alternative_id, valid_alternative.id, foreign_alternative.id),
    )
    graph.update(
        alternatives=(valid_alternative, foreign_alternative),
        proposals=(record,),
        revisions=(),
        approved=(),
        results=(),
    )
    report = run(**graph)

    # Each alternative is scored against two criteria but is reported once per proposal, in first-score order.
    assert len(report.issues) == 2
    missing, foreign = report.issues
    assert missing.relationship == PROPOSAL_ALTERNATIVE
    assert missing.source_entity_type == "MCDAProposal"
    assert missing.source_entity_id == record.id
    assert missing.target_entity_type == "StrategicAlternative"
    assert missing.target_entity_id == missing_alternative_id
    assert missing.explanation == (
        "The MCDA proposal scores a strategic alternative absent from the supplied alternative collection."
    )
    assert foreign.target_entity_id == foreign_alternative.id
    assert foreign.explanation == "The MCDA proposal scores a strategic alternative outside the supplied request's scope."


def test_proposal_without_scores_has_no_alternative_issues() -> None:
    graph = complete_graph()
    record = proposal(graph["request"].id, graph["agents"][0].id, graph["workflows"][0].id)
    graph.update(alternatives=(), proposals=(record,), revisions=(), approved=(), results=())
    assert run(**graph).is_valid is True


# --- Revisions ----------------------------------------------------------------


def test_revision_references_missing_proposal() -> None:
    graph = complete_graph()
    missing_proposal_id = uuid4()
    record = revision(missing_proposal_id, graph["approvals"][0].id)
    graph.update(revisions=(record,), approved=(), results=())
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == REVISION_PROPOSAL
    assert issue.source_entity_type == "HumanMCDARevision"
    assert issue.source_entity_id == record.id
    assert issue.target_entity_type == "MCDAProposal"
    assert issue.target_entity_id == missing_proposal_id
    assert issue.explanation == (
        "The human MCDA revision references a source proposal absent from the supplied proposal collection."
    )


def test_revision_references_missing_approval() -> None:
    graph = complete_graph()
    missing_approval_id = uuid4()
    record = revision(graph["proposals"][0].id, missing_approval_id)
    graph.update(revisions=(record,), approved=(), results=())
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == REVISION_APPROVAL
    assert issue.source_entity_type == "HumanMCDARevision"
    assert issue.source_entity_id == record.id
    assert issue.target_entity_type == "ApprovalRecord"
    assert issue.target_entity_id == missing_approval_id
    assert issue.explanation == (
        "The human MCDA revision references an approval record absent from the supplied approval collection."
    )


def test_revision_approval_outside_request_scope() -> None:
    graph = complete_graph()
    foreign_approval = approval(uuid4())
    record = revision(graph["proposals"][0].id, foreign_approval.id)
    graph.update(
        approvals=(foreign_approval,),
        revisions=(record,),
        approved=(),
        results=(),
    )
    report = run(**graph)

    assert len(report.issues) == 1
    assert report.issues[0].relationship == REVISION_APPROVAL
    assert report.issues[0].explanation == (
        "The human MCDA revision references an approval record outside the supplied request's scope."
    )


def test_revision_scores_unresolved_and_foreign_alternatives() -> None:
    graph = complete_graph()
    foreign_alternative = alternative(uuid4())
    missing_alternative_id = uuid4()
    record = revision(
        graph["proposals"][0].id,
        graph["approvals"][0].id,
        alternative_ids=(missing_alternative_id, foreign_alternative.id),
    )
    graph.update(
        alternatives=graph["alternatives"] + (foreign_alternative,),
        revisions=(record,),
        approved=(),
        results=(),
    )
    report = run(**graph)

    assert relationships(report) == [REVISION_ALTERNATIVE, REVISION_ALTERNATIVE]
    assert [issue.target_entity_id for issue in report.issues] == [missing_alternative_id, foreign_alternative.id]
    assert report.issues[0].source_entity_type == "HumanMCDARevision"
    assert report.issues[0].explanation == (
        "The human MCDA revision scores a strategic alternative absent from the supplied alternative collection."
    )
    assert report.issues[1].explanation == (
        "The human MCDA revision scores a strategic alternative outside the supplied request's scope."
    )


def test_revision_of_foreign_proposal_is_not_reported_twice() -> None:
    graph = complete_graph()
    foreign = proposal(uuid4(), graph["agents"][0].id, graph["workflows"][0].id)
    record = revision(foreign.id, graph["approvals"][0].id)
    graph.update(proposals=(foreign,), revisions=(record,), approved=(), results=())
    report = run(**graph)

    assert relationships(report) == [REQUEST_PROPOSAL]


def test_multiple_revisions_for_one_proposal_are_not_restricted() -> None:
    graph = complete_graph()
    proposal_record = graph["proposals"][0]
    extra = revision(proposal_record.id, graph["approvals"][0].id)
    graph["revisions"] = (graph["revisions"][0], extra)
    assert run(**graph).is_valid is True


def test_duplicate_revision_ids_are_reported_once() -> None:
    graph = complete_graph()
    existing = graph["revisions"][0]
    duplicate = revision(existing.source_proposal_id, existing.approval_record_id, revision_id=existing.id)
    graph["revisions"] = (existing, duplicate, duplicate)
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == REVISION_PROPOSAL
    assert issue.source_entity_type == "MCDAProposal"
    assert issue.source_entity_id == existing.source_proposal_id
    assert issue.target_entity_type == "HumanMCDARevision"
    assert issue.target_entity_id == existing.id
    assert issue.explanation == "Multiple supplied human MCDA revisions use the same revision ID."


# --- Approved MCDA -------------------------------------------------------------


def test_approved_mcda_ownership_mismatch() -> None:
    graph = complete_graph()
    existing = graph["approved"][0]
    foreign = approved_mcda(
        uuid4(), graph["proposals"][0].id, graph["approvals"][0].id,
        tuple(item.id for item in graph["alternatives"]),
    )
    graph["approved"] = (existing, foreign)
    report = run(**graph)

    ownership = [issue for issue in report.issues if issue.relationship == REQUEST_APPROVED]
    assert len(ownership) == 1
    assert ownership[0].source_entity_type == "DecisionRequest"
    assert ownership[0].source_entity_id == graph["request"].id
    assert ownership[0].target_entity_type == "ApprovedMCDA"
    assert ownership[0].target_entity_id == foreign.id
    assert ownership[0].explanation == "The approved MCDA references a different decision request."


def test_duplicate_approved_mcda_ids_are_reported_once() -> None:
    graph = complete_graph()
    existing = graph["approved"][0]
    duplicate = approved_mcda(
        graph["request"].id,
        existing.source_proposal_id,
        existing.approval_record_id,
        existing.alternative_ids,
        revision_id=existing.revision_id,
        approved_id=existing.id,
    )
    graph["approved"] = (existing, duplicate, duplicate)
    graph["results"] = ()
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == REQUEST_APPROVED
    assert issue.target_entity_id == existing.id
    assert issue.explanation == "Multiple supplied approved MCDA snapshots use the same approved MCDA ID."


def test_approved_mcda_references_missing_proposal() -> None:
    graph = complete_graph()
    existing = graph["approved"][0]
    missing_proposal_id = uuid4()
    record = approved_mcda(
        graph["request"].id, missing_proposal_id, existing.approval_record_id, existing.alternative_ids,
    )
    graph.update(revisions=(), approved=(record,), results=())
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == APPROVED_PROPOSAL
    assert issue.source_entity_type == "ApprovedMCDA"
    assert issue.source_entity_id == record.id
    assert issue.target_entity_type == "MCDAProposal"
    assert issue.target_entity_id == missing_proposal_id
    assert issue.explanation == (
        "The approved MCDA references a source proposal absent from the supplied proposal collection."
    )


def test_approved_mcda_proposal_outside_request_scope() -> None:
    graph = complete_graph()
    existing = graph["approved"][0]
    foreign = proposal(uuid4(), graph["agents"][0].id, graph["workflows"][0].id)
    record = approved_mcda(
        graph["request"].id, foreign.id, existing.approval_record_id, existing.alternative_ids,
    )
    graph.update(proposals=(foreign,), revisions=(), approved=(record,), results=())
    report = run(**graph)

    assert relationships(report) == [REQUEST_PROPOSAL, APPROVED_PROPOSAL]
    assert report.issues[1].explanation == (
        "The approved MCDA references a source proposal outside the supplied request's scope."
    )


def test_approved_mcda_references_missing_revision() -> None:
    graph = complete_graph()
    existing = graph["approved"][0]
    missing_revision_id = uuid4()
    record = approved_mcda(
        graph["request"].id,
        existing.source_proposal_id,
        existing.approval_record_id,
        existing.alternative_ids,
        revision_id=missing_revision_id,
    )
    graph.update(approved=(record,), results=())
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == APPROVED_REVISION
    assert issue.source_entity_type == "ApprovedMCDA"
    assert issue.source_entity_id == record.id
    assert issue.target_entity_type == "HumanMCDARevision"
    assert issue.target_entity_id == missing_revision_id
    assert issue.explanation == (
        "The approved MCDA references a human revision absent from the supplied revision collection."
    )


def test_approved_mcda_and_revision_reference_different_proposals() -> None:
    graph = complete_graph()
    existing = graph["approved"][0]
    other_proposal = proposal(graph["request"].id, graph["agents"][0].id, graph["workflows"][0].id)
    record = approved_mcda(
        graph["request"].id,
        other_proposal.id,
        existing.approval_record_id,
        existing.alternative_ids,
        revision_id=existing.revision_id,
    )
    graph.update(proposals=(graph["proposals"][0], other_proposal), approved=(record,), results=())
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == APPROVED_REVISION
    assert issue.target_entity_id == existing.revision_id
    assert issue.explanation == "The approved MCDA and its human revision reference different source proposals."


def test_approved_mcda_references_missing_approval() -> None:
    graph = complete_graph()
    existing = graph["approved"][0]
    missing_approval_id = uuid4()
    record = approved_mcda(
        graph["request"].id,
        existing.source_proposal_id,
        missing_approval_id,
        existing.alternative_ids,
        revision_id=existing.revision_id,
    )
    graph.update(approved=(record,), results=())
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == APPROVED_APPROVAL
    assert issue.source_entity_type == "ApprovedMCDA"
    assert issue.source_entity_id == record.id
    assert issue.target_entity_type == "ApprovalRecord"
    assert issue.target_entity_id == missing_approval_id
    assert issue.explanation == (
        "The approved MCDA references an approval record absent from the supplied approval collection."
    )


def test_approved_mcda_approval_outside_request_scope() -> None:
    graph = complete_graph()
    existing = graph["approved"][0]
    foreign_approval = approval(uuid4())
    record = approved_mcda(
        graph["request"].id,
        existing.source_proposal_id,
        foreign_approval.id,
        existing.alternative_ids,
        revision_id=existing.revision_id,
    )
    graph.update(approvals=graph["approvals"] + (foreign_approval,), approved=(record,), results=())
    report = run(**graph)

    assert len(report.issues) == 1
    assert report.issues[0].relationship == APPROVED_APPROVAL
    assert report.issues[0].explanation == (
        "The approved MCDA references an approval record outside the supplied request's scope."
    )


def test_two_approved_snapshots_sharing_one_approval_record() -> None:
    graph = complete_graph()
    existing = graph["approved"][0]
    second = approved_mcda(
        graph["request"].id,
        existing.source_proposal_id,
        existing.approval_record_id,
        existing.alternative_ids,
    )
    graph.update(approved=(existing, second), results=())
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == APPROVED_APPROVAL
    assert issue.source_entity_type == "ApprovedMCDA"
    assert issue.source_entity_id == second.id
    assert issue.target_entity_type == "ApprovalRecord"
    assert issue.target_entity_id == existing.approval_record_id
    assert issue.explanation == "Multiple approved MCDA snapshots reference the same approval record."


def test_revision_and_approved_snapshot_may_use_distinct_approval_records() -> None:
    graph = complete_graph()
    assert graph["revisions"][0].approval_record_id != graph["approved"][0].approval_record_id
    assert run(**graph).is_valid is True


def test_approved_alternatives_unresolved_and_outside_scope_keep_order() -> None:
    graph = complete_graph()
    existing = graph["approved"][0]
    valid_alternative = graph["alternatives"][0]
    foreign_alternative = alternative(uuid4())
    missing_alternative_id = uuid4()
    record = approved_mcda(
        graph["request"].id,
        existing.source_proposal_id,
        existing.approval_record_id,
        (foreign_alternative.id, valid_alternative.id, missing_alternative_id),
        revision_id=existing.revision_id,
    )
    graph.update(
        alternatives=graph["alternatives"] + (foreign_alternative,),
        approved=(record,),
        results=(),
    )
    report = run(**graph)

    assert relationships(report) == [APPROVED_ALTERNATIVE, APPROVED_ALTERNATIVE]
    foreign, missing = report.issues
    assert foreign.source_entity_type == "ApprovedMCDA"
    assert foreign.source_entity_id == record.id
    assert foreign.target_entity_type == "StrategicAlternative"
    assert foreign.target_entity_id == foreign_alternative.id
    assert foreign.explanation == "The approved MCDA lists a strategic alternative outside the supplied request's scope."
    assert missing.target_entity_id == missing_alternative_id
    assert missing.explanation == (
        "The approved MCDA lists a strategic alternative absent from the supplied alternative collection."
    )


def test_approved_alternatives_need_not_cover_every_request_alternative() -> None:
    graph = complete_graph()
    existing = graph["approved"][0]
    record = approved_mcda(
        graph["request"].id,
        existing.source_proposal_id,
        existing.approval_record_id,
        (graph["alternatives"][0].id,),
        revision_id=existing.revision_id,
    )
    graph.update(approved=(record,), results=())
    assert run(**graph).is_valid is True


# --- Results --------------------------------------------------------------------


def test_result_references_missing_approved_mcda() -> None:
    graph = complete_graph()
    missing_approved_id = uuid4()
    record = result(missing_approved_id)
    graph["results"] = (record,)
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == RESULT_APPROVED
    assert issue.source_entity_type == "MCDAResult"
    assert issue.source_entity_id == record.id
    assert issue.target_entity_type == "ApprovedMCDA"
    assert issue.target_entity_id == missing_approved_id
    assert issue.explanation == (
        "The MCDA result references an approved MCDA absent from the supplied approved MCDA collection."
    )


def test_result_input_hash_mismatch() -> None:
    graph = complete_graph()
    approved_record = graph["approved"][0]
    record = result(approved_record.id, input_hash=HASH_B)
    graph["results"] = (record,)
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == RESULT_APPROVED
    assert issue.source_entity_id == record.id
    assert issue.target_entity_id == approved_record.id
    assert issue.explanation == (
        "The MCDA result input hash differs from the input hash of the referenced approved MCDA."
    )


def test_result_for_approved_mcda_outside_request_scope() -> None:
    graph = complete_graph()
    existing = graph["approved"][0]
    foreign = approved_mcda(
        uuid4(), existing.source_proposal_id, existing.approval_record_id, existing.alternative_ids,
    )
    graph.update(approved=(foreign,), results=(result(foreign.id),))
    report = run(**graph)

    assert REQUEST_APPROVED in relationships(report)
    scoped = [issue for issue in report.issues if issue.relationship == RESULT_APPROVED]
    assert len(scoped) == 1
    assert scoped[0].explanation == "The MCDA result references an approved MCDA outside the supplied request's scope."


def test_duplicate_result_ids_are_reported_once() -> None:
    graph = complete_graph()
    approved_record = graph["approved"][0]
    existing = graph["results"][0]
    duplicate = result(approved_record.id, result_id=existing.id)
    graph["results"] = (existing, duplicate, duplicate)
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == RESULT_APPROVED
    assert issue.source_entity_type == "ApprovedMCDA"
    assert issue.source_entity_id == approved_record.id
    assert issue.target_entity_type == "MCDAResult"
    assert issue.target_entity_id == existing.id
    assert issue.explanation == "Multiple supplied MCDA results use the same result ID."


def test_two_results_for_one_approved_mcda() -> None:
    graph = complete_graph()
    approved_record = graph["approved"][0]
    second = result(approved_record.id)
    graph["results"] = (graph["results"][0], second)
    report = run(**graph)

    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.relationship == RESULT_APPROVED
    assert issue.source_entity_id == approved_record.id
    assert issue.target_entity_id == second.id
    assert issue.explanation == "Multiple supplied MCDA results reference the same approved MCDA."


def test_duplicate_approved_lookup_uses_first_occurrence_for_result_hash() -> None:
    graph = complete_graph()
    existing = graph["approved"][0]
    duplicate = approved_mcda(
        graph["request"].id,
        existing.source_proposal_id,
        existing.approval_record_id,
        existing.alternative_ids,
        revision_id=existing.revision_id,
        approved_id=existing.id,
        input_hash=HASH_B,
    )
    graph["approved"] = (existing, duplicate)
    report = run(**graph)

    # The result hash matches the first occurrence, so only the duplicate-ID issue is reported.
    assert relationships(report) == [REQUEST_APPROVED]

    graph["approved"] = (duplicate, existing)
    reversed_report = run(**graph)
    assert relationships(reversed_report) == [REQUEST_APPROVED, RESULT_APPROVED]


# --- Combined behaviour ----------------------------------------------------------


def test_multiple_independent_issues_have_deterministic_section_order() -> None:
    graph = complete_graph()
    request = graph["request"]
    foreign_proposal = proposal(uuid4(), graph["agents"][0].id, graph["workflows"][0].id)
    orphan_revision = revision(uuid4(), uuid4())
    orphan_approved = approved_mcda(request.id, uuid4(), uuid4(), (uuid4(),))
    orphan_result = result(uuid4())
    graph.update(
        proposals=graph["proposals"] + (foreign_proposal,),
        revisions=graph["revisions"] + (orphan_revision,),
        approved=graph["approved"] + (orphan_approved,),
        results=graph["results"] + (orphan_result,),
    )
    report = run(**graph)
    repeated = run(**graph)

    assert report == repeated
    assert relationships(report) == [
        REQUEST_PROPOSAL,
        REVISION_PROPOSAL,
        REVISION_APPROVAL,
        APPROVED_PROPOSAL,
        APPROVED_APPROVAL,
        APPROVED_ALTERNATIVE,
        RESULT_APPROVED,
    ]


def test_validator_does_not_mutate_inputs() -> None:
    graph = complete_graph()
    request = graph.pop("request")
    request_snapshot = request.model_dump()
    snapshots = {
        key: (value, tuple(item.model_dump() for item in value))
        for key, value in graph.items()
    }

    run(request, **graph)

    assert request.model_dump() == request_snapshot
    for key, (original, dumped) in snapshots.items():
        assert graph[key] is original
        assert tuple(item.model_dump() for item in graph[key]) == dumped
