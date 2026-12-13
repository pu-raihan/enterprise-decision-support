from __future__ import annotations

from backend.domain.decision import DecisionRequest, StrategicAlternative
from backend.domain.mcda import (
    ApprovedMCDA,
    HumanMCDARevision,
    MCDAProposal,
    MCDAResult,
)
from backend.domain.workflow import AgentExecution, ApprovalRecord, WorkflowExecution
from backend.integration._lookup import first_duplicate_occurrences, index_by_first_id
from backend.integration.validation import (
    IntegrationValidationIssue,
    IntegrationValidationReport,
)


REQUEST_PROPOSAL = "DecisionRequest-to-MCDAProposal"
PROPOSAL_AGENT = "MCDAProposal-to-AgentExecution"
PROPOSAL_WORKFLOW = "MCDAProposal-to-WorkflowExecution"
PROPOSAL_ALTERNATIVE = "MCDAProposal-to-StrategicAlternative"
REVISION_PROPOSAL = "HumanMCDARevision-to-MCDAProposal"
REVISION_APPROVAL = "HumanMCDARevision-to-ApprovalRecord"
REVISION_ALTERNATIVE = "HumanMCDARevision-to-StrategicAlternative"
REQUEST_APPROVED = "DecisionRequest-to-ApprovedMCDA"
APPROVED_PROPOSAL = "ApprovedMCDA-to-MCDAProposal"
APPROVED_REVISION = "ApprovedMCDA-to-HumanMCDARevision"
APPROVED_APPROVAL = "ApprovedMCDA-to-ApprovalRecord"
APPROVED_ALTERNATIVE = "ApprovedMCDA-to-StrategicAlternative"
RESULT_APPROVED = "MCDAResult-to-ApprovedMCDA"


def validate_mcda_provenance(
    request: DecisionRequest,
    alternatives: tuple[StrategicAlternative, ...],
    workflows: tuple[WorkflowExecution, ...],
    agents: tuple[AgentExecution, ...],
    approvals: tuple[ApprovalRecord, ...],
    proposals: tuple[MCDAProposal, ...],
    revisions: tuple[HumanMCDARevision, ...],
    approved_mcdas: tuple[ApprovedMCDA, ...],
    results: tuple[MCDAResult, ...],
) -> IntegrationValidationReport:
    issues: list[IntegrationValidationIssue] = []

    alternative_by_id = index_by_first_id(alternatives)
    workflow_by_id = index_by_first_id(workflows)
    agent_by_id = index_by_first_id(agents)
    approval_by_id = index_by_first_id(approvals)
    proposal_by_id = index_by_first_id(proposals)
    revision_by_id = index_by_first_id(revisions)
    approved_by_id = index_by_first_id(approved_mcdas)

    # 1. Proposal ownership, duplicates and provenance.
    for proposal in proposals:
        if proposal.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=REQUEST_PROPOSAL,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="MCDAProposal",
                target_entity_id=proposal.id,
                explanation="The MCDA proposal references a different decision request.",
            ))

    for proposal in first_duplicate_occurrences(proposals):
        issues.append(IntegrationValidationIssue(
            relationship=REQUEST_PROPOSAL,
            source_entity_type="DecisionRequest",
            source_entity_id=request.id,
            target_entity_type="MCDAProposal",
            target_entity_id=proposal.id,
            explanation="Multiple supplied MCDA proposals use the same proposal ID.",
        ))

    for proposal in proposals:
        agent = agent_by_id.get(proposal.agent_execution_id)
        if agent is None:
            issues.append(IntegrationValidationIssue(
                relationship=PROPOSAL_AGENT,
                source_entity_type="MCDAProposal",
                source_entity_id=proposal.id,
                target_entity_type="AgentExecution",
                target_entity_id=proposal.agent_execution_id,
                explanation="The MCDA proposal references an agent execution absent from the supplied agent collection.",
            ))
        elif agent.workflow_execution_id != proposal.workflow_execution_id:
            issues.append(IntegrationValidationIssue(
                relationship=PROPOSAL_AGENT,
                source_entity_type="MCDAProposal",
                source_entity_id=proposal.id,
                target_entity_type="AgentExecution",
                target_entity_id=proposal.agent_execution_id,
                explanation="The MCDA proposal workflow is different from the workflow of the referenced agent execution.",
            ))

        workflow = workflow_by_id.get(proposal.workflow_execution_id)
        if workflow is None:
            issues.append(IntegrationValidationIssue(
                relationship=PROPOSAL_WORKFLOW,
                source_entity_type="MCDAProposal",
                source_entity_id=proposal.id,
                target_entity_type="WorkflowExecution",
                target_entity_id=proposal.workflow_execution_id,
                explanation="The MCDA proposal references a workflow execution absent from the supplied workflow collection.",
            ))
        elif workflow.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=PROPOSAL_WORKFLOW,
                source_entity_type="MCDAProposal",
                source_entity_id=proposal.id,
                target_entity_type="WorkflowExecution",
                target_entity_id=proposal.workflow_execution_id,
                explanation="The MCDA proposal references a workflow execution outside the supplied request's workflow scope.",
            ))

        reported_alternative_ids: set[object] = set()
        for score in proposal.alternative_scores:
            if score.alternative_id in reported_alternative_ids:
                continue
            reported_alternative_ids.add(score.alternative_id)
            alternative = alternative_by_id.get(score.alternative_id)
            if alternative is None:
                issues.append(IntegrationValidationIssue(
                    relationship=PROPOSAL_ALTERNATIVE,
                    source_entity_type="MCDAProposal",
                    source_entity_id=proposal.id,
                    target_entity_type="StrategicAlternative",
                    target_entity_id=score.alternative_id,
                    explanation="The MCDA proposal scores a strategic alternative absent from the supplied alternative collection.",
                ))
            elif alternative.decision_request_id != request.id:
                issues.append(IntegrationValidationIssue(
                    relationship=PROPOSAL_ALTERNATIVE,
                    source_entity_type="MCDAProposal",
                    source_entity_id=proposal.id,
                    target_entity_type="StrategicAlternative",
                    target_entity_id=score.alternative_id,
                    explanation="The MCDA proposal scores a strategic alternative outside the supplied request's scope.",
                ))

    # 2. Human revision references.
    for revision in revisions:
        source_proposal = proposal_by_id.get(revision.source_proposal_id)
        if source_proposal is None:
            issues.append(IntegrationValidationIssue(
                relationship=REVISION_PROPOSAL,
                source_entity_type="HumanMCDARevision",
                source_entity_id=revision.id,
                target_entity_type="MCDAProposal",
                target_entity_id=revision.source_proposal_id,
                explanation="The human MCDA revision references a source proposal absent from the supplied proposal collection.",
            ))

        approval = approval_by_id.get(revision.approval_record_id)
        if approval is None:
            issues.append(IntegrationValidationIssue(
                relationship=REVISION_APPROVAL,
                source_entity_type="HumanMCDARevision",
                source_entity_id=revision.id,
                target_entity_type="ApprovalRecord",
                target_entity_id=revision.approval_record_id,
                explanation="The human MCDA revision references an approval record absent from the supplied approval collection.",
            ))
        elif approval.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=REVISION_APPROVAL,
                source_entity_type="HumanMCDARevision",
                source_entity_id=revision.id,
                target_entity_type="ApprovalRecord",
                target_entity_id=revision.approval_record_id,
                explanation="The human MCDA revision references an approval record outside the supplied request's scope.",
            ))

        reported_alternative_ids = set()
        for score in revision.alternative_scores:
            if score.alternative_id in reported_alternative_ids:
                continue
            reported_alternative_ids.add(score.alternative_id)
            alternative = alternative_by_id.get(score.alternative_id)
            if alternative is None:
                issues.append(IntegrationValidationIssue(
                    relationship=REVISION_ALTERNATIVE,
                    source_entity_type="HumanMCDARevision",
                    source_entity_id=revision.id,
                    target_entity_type="StrategicAlternative",
                    target_entity_id=score.alternative_id,
                    explanation="The human MCDA revision scores a strategic alternative absent from the supplied alternative collection.",
                ))
            elif alternative.decision_request_id != request.id:
                issues.append(IntegrationValidationIssue(
                    relationship=REVISION_ALTERNATIVE,
                    source_entity_type="HumanMCDARevision",
                    source_entity_id=revision.id,
                    target_entity_type="StrategicAlternative",
                    target_entity_id=score.alternative_id,
                    explanation="The human MCDA revision scores a strategic alternative outside the supplied request's scope.",
                ))

    for revision in first_duplicate_occurrences(revisions):
        issues.append(IntegrationValidationIssue(
            relationship=REVISION_PROPOSAL,
            source_entity_type="MCDAProposal",
            source_entity_id=revision.source_proposal_id,
            target_entity_type="HumanMCDARevision",
            target_entity_id=revision.id,
            explanation="Multiple supplied human MCDA revisions use the same revision ID.",
        ))

    # 3. Approved snapshot ownership, duplicates and provenance.
    for approved in approved_mcdas:
        if approved.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=REQUEST_APPROVED,
                source_entity_type="DecisionRequest",
                source_entity_id=request.id,
                target_entity_type="ApprovedMCDA",
                target_entity_id=approved.id,
                explanation="The approved MCDA references a different decision request.",
            ))

    for approved in first_duplicate_occurrences(approved_mcdas):
        issues.append(IntegrationValidationIssue(
            relationship=REQUEST_APPROVED,
            source_entity_type="DecisionRequest",
            source_entity_id=request.id,
            target_entity_type="ApprovedMCDA",
            target_entity_id=approved.id,
            explanation="Multiple supplied approved MCDA snapshots use the same approved MCDA ID.",
        ))

    first_approved_by_approval: dict[object, ApprovedMCDA] = {}
    for approved in approved_mcdas:
        first_for_approval = first_approved_by_approval.setdefault(approved.approval_record_id, approved)
        if first_for_approval.id != approved.id:
            issues.append(IntegrationValidationIssue(
                relationship=APPROVED_APPROVAL,
                source_entity_type="ApprovedMCDA",
                source_entity_id=approved.id,
                target_entity_type="ApprovalRecord",
                target_entity_id=approved.approval_record_id,
                explanation="Multiple approved MCDA snapshots reference the same approval record.",
            ))

    for approved in approved_mcdas:
        approved_proposal = proposal_by_id.get(approved.source_proposal_id)
        if approved_proposal is None:
            issues.append(IntegrationValidationIssue(
                relationship=APPROVED_PROPOSAL,
                source_entity_type="ApprovedMCDA",
                source_entity_id=approved.id,
                target_entity_type="MCDAProposal",
                target_entity_id=approved.source_proposal_id,
                explanation="The approved MCDA references a source proposal absent from the supplied proposal collection.",
            ))
        elif approved_proposal.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=APPROVED_PROPOSAL,
                source_entity_type="ApprovedMCDA",
                source_entity_id=approved.id,
                target_entity_type="MCDAProposal",
                target_entity_id=approved.source_proposal_id,
                explanation="The approved MCDA references a source proposal outside the supplied request's scope.",
            ))

        if approved.revision_id is not None:
            approved_revision = revision_by_id.get(approved.revision_id)
            if approved_revision is None:
                issues.append(IntegrationValidationIssue(
                    relationship=APPROVED_REVISION,
                    source_entity_type="ApprovedMCDA",
                    source_entity_id=approved.id,
                    target_entity_type="HumanMCDARevision",
                    target_entity_id=approved.revision_id,
                    explanation="The approved MCDA references a human revision absent from the supplied revision collection.",
                ))
            elif approved_revision.source_proposal_id != approved.source_proposal_id:
                issues.append(IntegrationValidationIssue(
                    relationship=APPROVED_REVISION,
                    source_entity_type="ApprovedMCDA",
                    source_entity_id=approved.id,
                    target_entity_type="HumanMCDARevision",
                    target_entity_id=approved.revision_id,
                    explanation="The approved MCDA and its human revision reference different source proposals.",
                ))

        approved_approval = approval_by_id.get(approved.approval_record_id)
        if approved_approval is None:
            issues.append(IntegrationValidationIssue(
                relationship=APPROVED_APPROVAL,
                source_entity_type="ApprovedMCDA",
                source_entity_id=approved.id,
                target_entity_type="ApprovalRecord",
                target_entity_id=approved.approval_record_id,
                explanation="The approved MCDA references an approval record absent from the supplied approval collection.",
            ))
        elif approved_approval.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=APPROVED_APPROVAL,
                source_entity_type="ApprovedMCDA",
                source_entity_id=approved.id,
                target_entity_type="ApprovalRecord",
                target_entity_id=approved.approval_record_id,
                explanation="The approved MCDA references an approval record outside the supplied request's scope.",
            ))

        for alternative_id in approved.alternative_ids:
            alternative = alternative_by_id.get(alternative_id)
            if alternative is None:
                issues.append(IntegrationValidationIssue(
                    relationship=APPROVED_ALTERNATIVE,
                    source_entity_type="ApprovedMCDA",
                    source_entity_id=approved.id,
                    target_entity_type="StrategicAlternative",
                    target_entity_id=alternative_id,
                    explanation="The approved MCDA lists a strategic alternative absent from the supplied alternative collection.",
                ))
            elif alternative.decision_request_id != request.id:
                issues.append(IntegrationValidationIssue(
                    relationship=APPROVED_ALTERNATIVE,
                    source_entity_type="ApprovedMCDA",
                    source_entity_id=approved.id,
                    target_entity_type="StrategicAlternative",
                    target_entity_id=alternative_id,
                    explanation="The approved MCDA lists a strategic alternative outside the supplied request's scope.",
                ))

    # 4. Result identity and input-hash consistency.
    for result in results:
        result_approved = approved_by_id.get(result.approved_mcda_id)
        if result_approved is None:
            issues.append(IntegrationValidationIssue(
                relationship=RESULT_APPROVED,
                source_entity_type="MCDAResult",
                source_entity_id=result.id,
                target_entity_type="ApprovedMCDA",
                target_entity_id=result.approved_mcda_id,
                explanation="The MCDA result references an approved MCDA absent from the supplied approved MCDA collection.",
            ))
            continue

        if result_approved.decision_request_id != request.id:
            issues.append(IntegrationValidationIssue(
                relationship=RESULT_APPROVED,
                source_entity_type="MCDAResult",
                source_entity_id=result.id,
                target_entity_type="ApprovedMCDA",
                target_entity_id=result.approved_mcda_id,
                explanation="The MCDA result references an approved MCDA outside the supplied request's scope.",
            ))

        if result.input_hash != result_approved.input_hash:
            issues.append(IntegrationValidationIssue(
                relationship=RESULT_APPROVED,
                source_entity_type="MCDAResult",
                source_entity_id=result.id,
                target_entity_type="ApprovedMCDA",
                target_entity_id=result.approved_mcda_id,
                explanation="The MCDA result input hash differs from the input hash of the referenced approved MCDA.",
            ))

    for result in first_duplicate_occurrences(results):
        issues.append(IntegrationValidationIssue(
            relationship=RESULT_APPROVED,
            source_entity_type="ApprovedMCDA",
            source_entity_id=result.approved_mcda_id,
            target_entity_type="MCDAResult",
            target_entity_id=result.id,
            explanation="Multiple supplied MCDA results use the same result ID.",
        ))

    first_result_by_approved: dict[object, MCDAResult] = {}
    for result in results:
        first_for_approved = first_result_by_approved.setdefault(result.approved_mcda_id, result)
        if first_for_approved.id != result.id:
            issues.append(IntegrationValidationIssue(
                relationship=RESULT_APPROVED,
                source_entity_type="ApprovedMCDA",
                source_entity_id=result.approved_mcda_id,
                target_entity_type="MCDAResult",
                target_entity_id=result.id,
                explanation="Multiple supplied MCDA results reference the same approved MCDA.",
            ))

    return IntegrationValidationReport(issues=tuple(issues))
