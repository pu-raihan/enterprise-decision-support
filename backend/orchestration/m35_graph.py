"""In-process, human-gated integration of the M3 analysis boundaries.

Checkpointing is local to this instance, not durable storage or authorization.
An MCDA deferral is retained in graph state, not the aggregate: the MCDA
review boundary cannot safely record it as an active proposal review. Workflow
records track start and terminal outcomes; agent records remain caller-managed.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from threading import RLock
from typing import TypedDict
from uuid import NAMESPACE_URL, UUID, uuid5

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from backend.application.application_facade import ApplicationFacade
from backend.application.decision_request_service import AggregateValidationFailure, DecisionRequestService
from backend.application.validation_service import DecisionRequestAggregateInput
from backend.domain.common import FrozenBaseModel, UTCDateTime, UUIDValue
from backend.domain.human_decision import FinalHumanDecision
from backend.domain.mcda import ApprovedMCDA, HumanMCDARevision
from backend.domain.workflow import (
    AgentExecutionStatus, ApprovalAction, ApprovalCheckpoint, ApprovalRecord,
    ApprovalRecordStatus, WorkflowStatus,
)
from backend.orchestration.alternative_analysis import (
    TASK_SCOPE as ALTERNATIVE_SCOPE, AlternativeAnalysisAgent, AlternativeAnalysisInput,
    AlternativeAnalysisResult, AlternativeCandidate,
)
from backend.orchestration.analysis import M32AnalysisInput
from backend.orchestration.application_integration import RiskRecordApplicationIntegration
from backend.orchestration.contracts import ExecutionContext
from backend.orchestration.m32_graph import build_m32_analysis_graph, execute_m32_analysis
from backend.orchestration.mcda_proposal import (
    TASK_SCOPE as PROPOSAL_SCOPE, MCDAProposalAgent, MCDAProposalInput,
    MCDAProposalResult, ProposalStatus,
)
from backend.orchestration.mcda_review import GovernedMCDAReview
from backend.orchestration.recommendation_analysis import (
    TASK_SCOPE as RECOMMENDATION_SCOPE, GovernedRecommendationAnalysis,
    RecommendationAnalysisInput, RecommendationAnalysisResult,
)
from backend.orchestration.state import (
    HumanCheckpointResponse, HumanResponseStatus, PendingHumanCheckpoint, WorkflowState,
)


class IntegratedWorkflowInput(FrozenBaseModel):
    request_id: UUIDValue
    workflow_id: UUIDValue
    assessment_timestamp_utc: UTCDateTime
    alternative_context: ExecutionContext
    candidates: tuple[AlternativeCandidate, ...]
    alternative_created_at_utc: UTCDateTime
    proposal_context: ExecutionContext
    proposal_input: MCDAProposalInput
    result_id: UUIDValue
    calculated_at_utc: UTCDateTime
    recommendation_context: ExecutionContext


class CheckpointResponse(FrozenBaseModel):
    checkpoint_id: UUIDValue
    status: HumanResponseStatus | None = None
    approval: ApprovalRecord | None = None
    revision: HumanMCDARevision | None = None
    snapshot: ApprovedMCDA | None = None
    recommendation_input: RecommendationAnalysisInput | None = None
    final_decision: FinalHumanDecision | None = None


class IntegratedWorkflowError(ValueError):
    """Invalid workflow input, checkpoint response, or execution state."""


class RecommendationBlockedError(IntegratedWorkflowError):
    """The supplied recommendation assertions do not clear all blockers."""

    def __init__(self, blockers: tuple[str, ...]) -> None:
        self.blockers = blockers
        super().__init__("Recommendation blocked: " + "; ".join(blockers))


class _State(TypedDict, total=False):
    # JSON strings preserve strict Pydantic tuples, UUIDs, enums and decimals
    # independently of the checkpointer's serializer.
    input: str
    status: str
    m32_input: str
    m32_state: str
    alternative_result: str
    alternative_checkpoint: str
    proposal_result: str
    mcda_approval: str
    mcda_snapshot: str
    mcda_revision: str | None
    mcda_result: str
    recommendation_input: str
    recommendation_result: str
    recommendation_approval: str
    final_decision: str
    mcda_deferrals: list[str]
    recommendation_deferrals: list[str]
    generic_responses: list[str]
    error: str


def _one(records: tuple, record_id: UUID, label: str):
    matches = [item for item in records if item.id == record_id]
    if len(matches) != 1:
        raise IntegratedWorkflowError(f"Expected exactly one {label}: {record_id}")
    return matches[0]


def _load_model(model, value: str):
    # The models' before validators turn JSON arrays into Python lists before
    # strict tuple validation. Decode our own serialized values non-strictly,
    # then revalidate the reconstructed object with its normal strict schema.
    decoded = model.model_validate_json(value, strict=False)
    return model.model_validate(decoded.model_dump())


def _payload(model) -> dict:
    return json.loads(model.model_dump_json())


def _checkpoint_id(workflow_id: UUID, kind: str, sequence: int = 0) -> UUID:
    return uuid5(NAMESPACE_URL, f"m3.5:{workflow_id}:{kind}:{sequence}")


def _m32_json(state: WorkflowState) -> str:
    # MappingProxyType in WorkflowState is not directly JSON serializable.
    data = state.model_dump()
    data["execution_metadata"] = dict(state.execution_metadata)
    return WorkflowState.model_validate(data).model_dump_json(
        fallback=lambda value: dict(value) if hasattr(value, "items") else str(value)
    )


def _m32_graph(input: M32AnalysisInput):
    # M3.2 owns a frozen MappingProxyType state and was not designed to be
    # checkpointed. Prevent implicit inheritance of the enclosing saver; its
    # validated output is persisted by the outer graph instead.
    graph = build_m32_analysis_graph(input)
    graph.checkpointer = False
    return graph


class IntegratedDecisionWorkflow:
    """One compiled LangGraph and in-memory checkpointer per facade instance.

    start/resume return the latest StateSnapshot. Inspect its values for
    serialized intermediate outputs and its interrupts (or tasks) for review.
    Direct calls to ``graph`` bypass this wrapper's validation and lock.
    """

    def __init__(self, facade: ApplicationFacade) -> None:
        self.facade = facade
        self._lock = RLock()
        self._risk = RiskRecordApplicationIntegration(facade=facade)
        self._alternatives = AlternativeAnalysisAgent()
        self._proposal = MCDAProposalAgent(facade.decision_requests)
        self._review = GovernedMCDAReview(facade.decision_requests)
        self._recommendation = GovernedRecommendationAnalysis(facade.decision_requests)
        graph = StateGraph(_State)
        for name, node in (
            ("analysis", self._analysis), ("persist_risks", self._persist_risks),
            ("uncertainty", self._uncertainty), ("alternatives", self._make_alternatives),
            ("alternative_review", self._alternative_review), ("proposal", self._make_proposal),
            ("mcda_review", self._mcda_review), ("calculate", self._calculate),
            ("recommendation_inputs", self._recommendation_inputs),
            ("recommendation_review", self._recommendation_review), ("final_decision", self._final_decision),
            ("failure", lambda state: {}),
        ):
            graph.add_node(name, node)
        graph.add_edge(START, "analysis")
        graph.add_edge("analysis", "persist_risks")
        graph.add_conditional_edges("persist_risks", self._after_risks, {"review": "uncertainty", "next": "alternatives"})
        graph.add_conditional_edges("uncertainty", self._after_generic, {"next": "alternatives", "stop": END})
        graph.add_conditional_edges("alternatives", self._after_alternatives, {"review": "alternative_review", "next": "proposal"})
        graph.add_conditional_edges("alternative_review", self._after_generic, {"next": "proposal", "stop": END})
        graph.add_edge("proposal", "mcda_review")
        graph.add_conditional_edges("mcda_review", self._after_mcda, {"defer": "mcda_review", "next": "calculate", "stop": END})
        graph.add_edge("calculate", "recommendation_inputs")
        graph.add_edge("recommendation_inputs", "recommendation_review")
        graph.add_conditional_edges("recommendation_review", self._after_recommendation, {"defer": "recommendation_review", "next": "final_decision", "stop": END})
        graph.add_edge("final_decision", END)
        graph.add_edge("failure", END)
        self.graph = graph.compile(checkpointer=InMemorySaver())

    @staticmethod
    def _config(workflow_id: UUID) -> dict:
        return {"configurable": {"thread_id": str(workflow_id)}}

    def _aggregate(self, request_id: UUID) -> DecisionRequestAggregateInput:
        aggregate = DecisionRequestAggregateInput.model_validate(
            self.facade.get_request(request_id).model_dump()
        )
        report = self.facade.validation_service.validate(aggregate)
        if not report.is_valid:
            raise AggregateValidationFailure(report)
        if aggregate.request.id != request_id:
            raise IntegratedWorkflowError("Aggregate request ID mismatch")
        return aggregate

    def _validate_execution(self, input: IntegratedWorkflowInput, aggregate: DecisionRequestAggregateInput) -> None:
        workflow = _one(aggregate.workflows, input.workflow_id, "workflow")
        if workflow.decision_request_id != input.request_id or workflow.status != WorkflowStatus.RUNNING:
            raise IntegratedWorkflowError("Workflow must be Running and owned by the request")
        for context, contract, scope in (
            (input.alternative_context, self._alternatives.contract, ALTERNATIVE_SCOPE),
            (input.proposal_context, self._proposal.contract, PROPOSAL_SCOPE),
            (input.recommendation_context, self._recommendation.contract, RECOMMENDATION_SCOPE),
        ):
            agent = _one(aggregate.agents, context.agent_execution_id, "agent execution")
            if (context.decision_request_id != input.request_id or context.workflow_execution_id != input.workflow_id
                or context.agent_id != contract.agent_id or context.agent_role != contract.role
                or context.task_scope != scope or agent.workflow_execution_id != input.workflow_id
                or agent.agent_role != context.agent_role or agent.task_scope != scope
                or agent.status != AgentExecutionStatus.RUNNING):
                raise IntegratedWorkflowError("Execution context, running agent, or workflow linkage is invalid")
            if (not set(contract.permitted_capabilities).issubset(context.allowed_capabilities)
                or not set(contract.permitted_tool_ids).issubset(context.allowed_tool_ids)
                or not set(context.allowed_tool_ids).issubset(agent.tool_permissions.allowed_tools)):
                raise PermissionError("Execution context exceeds or lacks its agent permissions")
            if (not set(context.context_ids).issubset({x.id for x in aggregate.contexts})
                or not set(context.evidence_ids).issubset({x.id for x in aggregate.evidence_records})):
                raise IntegratedWorkflowError("Execution context references records outside the aggregate")
        if (not {x.id for x in aggregate.contexts}.issubset(input.alternative_context.context_ids)
            or not {x.id for x in aggregate.evidence_records}.issubset(input.alternative_context.evidence_ids)):
            raise IntegratedWorkflowError("Alternative execution must cover supplied aggregate context and evidence")

    def start(self, input: IntegratedWorkflowInput):
        with self._lock:
            input = IntegratedWorkflowInput.model_validate(input.model_dump())
            config = self._config(input.workflow_id)
            if self.graph.get_state(config).values:
                raise IntegratedWorkflowError("Workflow already started in this instance")
            aggregate = self._aggregate(input.request_id)
            self._validate_execution(input, aggregate)
            workflow = _one(aggregate.workflows, input.workflow_id, "workflow")
            if workflow.current_stage is not None and workflow.current_stage.startswith("m3.5:"):
                raise IntegratedWorkflowError("Workflow already started and cannot be restarted in another instance")
            self._update_workflow(input, "m3.5:running")
            try:
                self.graph.invoke({"input": input.model_dump_json(), "status": "running"}, config)
            except Exception as exc:
                self._fail(input, config, exc)
                raise
            return self.graph.get_state(config)

    def get_state(self, workflow_id: UUID):
        with self._lock:
            snapshot = self.graph.get_state(self._config(workflow_id))
            if not snapshot.values:
                raise IntegratedWorkflowError("Workflow has not been started in this instance")
            return snapshot

    @staticmethod
    def _interrupt(snapshot) -> dict:
        interrupts = getattr(snapshot, "interrupts", ()) or tuple(
            item for task in snapshot.tasks for item in task.interrupts
        )
        if len(interrupts) != 1 or not isinstance(interrupts[0].value, dict):
            raise IntegratedWorkflowError("Workflow has no single pending checkpoint")
        return interrupts[0].value

    def resume(self, workflow_id: UUID, response: CheckpointResponse):
        with self._lock:
            response = CheckpointResponse.model_validate(response.model_dump())
            snapshot = self.get_state(workflow_id)
            pending = self._interrupt(snapshot)
            if response.checkpoint_id != UUID(str(pending["checkpoint_id"])):
                raise IntegratedWorkflowError("Response does not match the current checkpoint")
            input = _load_model(IntegratedWorkflowInput, snapshot.values["input"])
            aggregate = self._aggregate(input.request_id)
            self._validate_execution(input, aggregate)
            self._validate_response(snapshot.values, pending, response, input, aggregate)
            config = self._config(workflow_id)
            try:
                self.graph.invoke(Command(resume=response.model_dump_json()), config)
                result = self.graph.get_state(config)
                if result.values.get("status") in {"completed", "stopped"}:
                    self._update_workflow(input, "m3.5:" + result.values["status"],
                                          result.values["status"])
                return result
            except Exception as exc:
                self._fail(input, config, exc)
                raise

    def _update_workflow(self, input: IntegratedWorkflowInput, stage: str, terminal: str | None = None) -> None:
        aggregate = self._aggregate(input.request_id)
        workflow = _one(aggregate.workflows, input.workflow_id, "workflow")
        data = workflow.model_dump()
        data["current_stage"] = stage
        if terminal:
            data["status"] = {"completed": WorkflowStatus.COMPLETED, "stopped": WorkflowStatus.STOPPED,
                              "failed": WorkflowStatus.FAILED}[terminal]
            data["completed_at_utc"] = max(datetime.now(timezone.utc), workflow.started_at_utc)
            if terminal == "failed":
                data["error_summary"] = "Integrated workflow execution failed"
        updated_workflow = type(workflow).model_validate(data)
        updated = DecisionRequestAggregateInput.model_validate({**aggregate.model_dump(),
            "workflows": tuple(updated_workflow if w.id == workflow.id else w for w in aggregate.workflows)})
        self.facade.decision_requests.replace_aggregate(input.request_id, updated)

    def _fail(self, input: IntegratedWorkflowInput, config: dict, exc: Exception) -> None:
        try:
            snapshot = self.graph.get_state(config)
            if snapshot.values:
                self.graph.update_state(config, {"status": "failed", "error": f"{type(exc).__name__}: {exc}"},
                                        as_node="failure")
        except Exception as state_error:
            exc.add_note(f"Could not record graph failure: {state_error!r}")
        try:
            self._update_workflow(input, "m3.5:failed", "failed")
        except Exception as persistence_error:
            exc.add_note(f"Could not persist workflow failure: {persistence_error!r}")

    def _isolated_facade(self, aggregate: DecisionRequestAggregateInput) -> ApplicationFacade:
        # Exercise the actual write boundaries without mutating the real repository.
        service = DecisionRequestService(validation_service=self.facade.validation_service)
        service.create(aggregate)
        return ApplicationFacade(decision_request_service=service)

    def _validate_response(self, state: _State, pending: dict, response: CheckpointResponse,
                           input: IntegratedWorkflowInput, aggregate: DecisionRequestAggregateInput) -> None:
        kind = pending["kind"]
        if "alternative_result" in state:
            generated = _load_model(AlternativeAnalysisResult, state["alternative_result"])
            for alternative in generated.alternatives:
                if _one(aggregate.alternatives, alternative.id, "reviewed alternative") != alternative:
                    raise IntegratedWorkflowError("Reviewed alternative was changed after analysis")
        if "proposal_result" in state:
            reviewed_proposal = _load_model(MCDAProposalResult, state["proposal_result"]).proposal
            if _one(aggregate.mcda_proposals, reviewed_proposal.id, "reviewed proposal") != reviewed_proposal:
                raise IntegratedWorkflowError("MCDA proposal changed after presentation for review")
        if kind in {"recommendation", "final_decision"}:
            supplied = _load_model(RecommendationAnalysisInput, state["recommendation_input"])
            original = _load_model(RecommendationAnalysisResult, state["recommendation_result"])
            current = self._recommendation.analyze(input.recommendation_context, supplied)
            if current != original or current.recommendation is None:
                raise IntegratedWorkflowError("Recommendation inputs or analysis changed after review")
            if _one(aggregate.recommendations, current.recommendation.id, "recommendation") != current.recommendation:
                raise IntegratedWorkflowError("Recommendation changed after it was presented for review")
        if kind == "final_decision":
            previous = _load_model(ApprovalRecord, state["recommendation_approval"])
            if _one(aggregate.approvals, previous.id, "recommendation approval") != previous:
                raise IntegratedWorkflowError("Recommendation approval changed after review")
        present = {name for name in ("status", "approval", "revision", "snapshot", "recommendation_input", "final_decision")
                   if getattr(response, name) is not None}
        if kind in {"uncertainty", "alternatives"}:
            if present != {"status"} or response.status not in {HumanResponseStatus.APPROVE, HumanResponseStatus.REJECT}:
                raise IntegratedWorkflowError("Generic review requires only Approve or Reject status")
            HumanCheckpointResponse(checkpoint_id=response.checkpoint_id, status=response.status)
            return
        if kind == "mcda":
            if "approval" not in present or not present.issubset({"approval", "snapshot", "revision"}):
                raise IntegratedWorkflowError("MCDA review requires an approval and optional revision/snapshot")
            approval = response.approval
            self._check_approval(approval, input, ApprovalCheckpoint.MCDA_APPROVAL)
            proposal = _load_model(MCDAProposalResult, state["proposal_result"]).proposal
            if any(_load_model(ApprovalRecord, item).id == approval.id for item in state.get("mcda_deferrals", [])):
                raise IntegratedWorkflowError("MCDA deferral approval ID was already used")
            if approval.action == ApprovalAction.DEFER:
                if response.snapshot is not None or response.revision is not None:
                    raise IntegratedWorkflowError("Deferred MCDA review cannot include a snapshot or revision")
                if (approval.target_entity_type, approval.target_entity_id) != ("MCDAProposal", proposal.id):
                    raise IntegratedWorkflowError("Deferred MCDA approval must target the current proposal")
                self._isolated_facade(aggregate).record_approval(input.request_id, approval)
                return
            if approval.action not in {ApprovalAction.APPROVE, ApprovalAction.REJECT}:
                raise IntegratedWorkflowError("MCDA review action must be Approve, Reject or Defer")
            if approval.action == ApprovalAction.APPROVE and response.snapshot is None:
                raise IntegratedWorkflowError("MCDA approval requires an approved snapshot")
            if response.snapshot is not None and set(response.snapshot.alternative_ids) != set(input.proposal_input.alternative_ids):
                raise IntegratedWorkflowError("Approved snapshot alternative universe differs from the reviewed proposal")
            trial = self._isolated_facade(aggregate)
            GovernedMCDAReview(trial.decision_requests).record_review(
                input.request_id, proposal.id, approval, revision=response.revision, snapshot=response.snapshot)
            return
        if kind == "recommendation_inputs":
            if present != {"recommendation_input"}:
                raise IntegratedWorkflowError("Recommendation inputs checkpoint requires only explicit inputs")
            supplied = response.recommendation_input
            snapshot = _load_model(ApprovedMCDA, state["mcda_snapshot"])
            if supplied.approved_mcda_id != snapshot.id or supplied.mcda_result_id != input.result_id:
                raise IntegratedWorkflowError("Recommendation inputs must reference this approved snapshot and result")
            trial = self._isolated_facade(aggregate)
            result = GovernedRecommendationAnalysis(trial.decision_requests).attach(input.recommendation_context, supplied)
            if result.blockers or result.recommendation is None:
                raise RecommendationBlockedError(result.blockers or ("No recommendation produced",))
            return
        if kind == "recommendation":
            if present != {"approval"}:
                raise IntegratedWorkflowError("Recommendation review requires only an approval record")
            approval = response.approval
            self._check_approval(approval, input, ApprovalCheckpoint.FINAL_RECOMMENDATION_REVIEW)
            recommendation = _load_model(RecommendationAnalysisResult, state["recommendation_result"]).recommendation
            if ((approval.target_entity_type, approval.target_entity_id) != ("DecisionRecommendation", recommendation.id)
                or approval.action not in {ApprovalAction.APPROVE, ApprovalAction.REJECT, ApprovalAction.DEFER}):
                raise IntegratedWorkflowError("Recommendation approval target or action is invalid")
            self._isolated_facade(aggregate).record_approval(input.request_id, approval)
            return
        if kind == "final_decision":
            if present != {"final_decision"}:
                raise IntegratedWorkflowError("Final decision checkpoint requires only a final decision")
            decision = response.final_decision
            recommendation = _load_model(RecommendationAnalysisResult, state["recommendation_result"]).recommendation
            approval = _load_model(ApprovalRecord, state["recommendation_approval"])
            if (decision.decision_request_id != input.request_id or decision.recommendation_id != recommendation.id
                or decision.approval_record_id != approval.id):
                raise IntegratedWorkflowError("Final decision request, recommendation, or approval linkage differs")
            if decision.selected_alternative_id is not None:
                alternative = _one(aggregate.alternatives, decision.selected_alternative_id, "selected alternative")
                if alternative.decision_request_id != input.request_id:
                    raise IntegratedWorkflowError("Selected alternative is outside the request")
            self._isolated_facade(aggregate).record_final_decision(input.request_id, decision)
            return
        raise IntegratedWorkflowError(f"Unknown checkpoint kind: {kind}")

    @staticmethod
    def _check_approval(approval: ApprovalRecord, input: IntegratedWorkflowInput, checkpoint: ApprovalCheckpoint) -> None:
        if (approval.decision_request_id != input.request_id or approval.workflow_execution_id != input.workflow_id
            or approval.checkpoint != checkpoint or approval.status != ApprovalRecordStatus.ACTIVE):
            raise IntegratedWorkflowError("Approval request, workflow, checkpoint or status is invalid")

    def _analysis(self, state: _State) -> dict:
        input = _load_model(IntegratedWorkflowInput, state["input"])
        aggregate = self._aggregate(input.request_id)
        self._validate_execution(input, aggregate)
        if not aggregate.contexts:
            raise IntegratedWorkflowError("Decision context is required")
        if not input.candidates:
            raise IntegratedWorkflowError("At least one supplied alternative candidate is required")
        m32_input = M32AnalysisInput(request=aggregate.request, workflow_execution_id=input.workflow_id,
            contexts=aggregate.contexts, evidence_records=aggregate.evidence_records,
            assessment_timestamp_utc=input.assessment_timestamp_utc)
        result = execute_m32_analysis(_m32_graph(m32_input), WorkflowState(
            decision_request_id=input.request_id, workflow_execution_id=input.workflow_id))
        if result.status not in {WorkflowStatus.COMPLETED, WorkflowStatus.WAITING_APPROVAL}:
            raise IntegratedWorkflowError(f"M3.2 analysis failed or stopped: {result.error}")
        if result.risk_analysis is None:
            raise IntegratedWorkflowError("M3.2 analysis did not produce risk analysis")
        return {"m32_input": m32_input.model_dump_json(), "m32_state": _m32_json(result)}

    def _persist_risks(self, state: _State) -> dict:
        input = _load_model(IntegratedWorkflowInput, state["input"])
        result = _load_model(WorkflowState, state["m32_state"])
        aggregate = self._aggregate(input.request_id)
        new = []
        for risk in result.risk_analysis.risk_records:
            matches = [x for x in aggregate.risks if x.id == risk.id]
            if matches and (len(matches) != 1 or matches[0] != risk):
                raise IntegratedWorkflowError("Conflicting generated risk ID")
            if not matches:
                new.append(risk)
        if new:
            self._risk.accept_risk_records(input.request_id, tuple(new))
        return {}

    @staticmethod
    def _after_risks(state: _State) -> str:
        return "review" if _load_model(WorkflowState, state["m32_state"]).pending_checkpoint else "next"

    def _uncertainty(self, state: _State) -> dict:
        m32 = _load_model(WorkflowState, state["m32_state"])
        pending = m32.pending_checkpoint
        raw = interrupt({"checkpoint_id": str(pending.checkpoint_id), "kind": "uncertainty",
            "checkpoint": _payload(pending), "analysis": _payload(m32.risk_analysis),
            "context_interpretation": _payload(m32.context_interpretation),
            "evidence_assessment": _payload(m32.evidence_assessment)})
        response = _load_model(CheckpointResponse, raw)
        self._validate_node_response(state, {"kind": "uncertainty", "checkpoint_id": str(pending.checkpoint_id)}, response)
        generic = HumanCheckpointResponse(checkpoint_id=response.checkpoint_id, status=response.status)
        m32_input = _load_model(M32AnalysisInput, state["m32_input"])
        resumed = execute_m32_analysis(_m32_graph(m32_input), m32.update(human_response=generic))
        if resumed.status not in {WorkflowStatus.COMPLETED, WorkflowStatus.STOPPED}:
            raise IntegratedWorkflowError(f"M3.2 review failed: {resumed.error}")
        return {"m32_state": _m32_json(resumed), "status": "stopped" if resumed.status == WorkflowStatus.STOPPED else "running",
                "generic_responses": [generic.model_dump_json()]}

    @staticmethod
    def _after_generic(state: _State) -> str:
        return "stop" if state["status"] == "stopped" else "next"

    def _make_alternatives(self, state: _State) -> dict:
        input = _load_model(IntegratedWorkflowInput, state["input"])
        aggregate = self._aggregate(input.request_id)
        self._validate_execution(input, aggregate)
        result = self._alternatives.analyze(input.alternative_context, AlternativeAnalysisInput(
            request=aggregate.request, workflow=_one(aggregate.workflows, input.workflow_id, "workflow"),
            agent_execution=_one(aggregate.agents, input.alternative_context.agent_execution_id, "agent"),
            contexts=aggregate.contexts, evidence_records=aggregate.evidence_records,
            candidates=input.candidates, created_at_utc=input.alternative_created_at_utc))
        additions = []
        for alternative in result.alternatives:
            existing = [x for x in aggregate.alternatives if x.id == alternative.id]
            if existing and (len(existing) != 1 or existing[0] != alternative):
                raise IntegratedWorkflowError("Conflicting generated alternative ID")
            if not existing:
                additions.append(alternative)
        if additions:
            updated = DecisionRequestAggregateInput.model_validate({**aggregate.model_dump(),
                "alternatives": aggregate.alternatives + tuple(additions)})
            self.facade.decision_requests.replace_aggregate(input.request_id, updated)
        return {"alternative_result": result.model_dump_json()}

    @staticmethod
    def _after_alternatives(state: _State) -> str:
        return "review" if _load_model(AlternativeAnalysisResult, state["alternative_result"]).requires_human_review else "next"

    def _alternative_review(self, state: _State) -> dict:
        input = _load_model(IntegratedWorkflowInput, state["input"])
        pending = PendingHumanCheckpoint(checkpoint_id=_checkpoint_id(input.workflow_id, "alternatives"),
            description="Review the supplied alternatives and qualitative analysis")
        raw = interrupt({"checkpoint_id": str(pending.checkpoint_id), "kind": "alternatives",
                         "checkpoint": _payload(pending), "analysis": json.loads(state["alternative_result"])})
        response = _load_model(CheckpointResponse, raw)
        self._validate_node_response(state, {"kind": "alternatives", "checkpoint_id": str(pending.checkpoint_id)}, response)
        generic = HumanCheckpointResponse(checkpoint_id=response.checkpoint_id, status=response.status)
        return {"alternative_checkpoint": pending.model_dump_json(),
                "generic_responses": [*state.get("generic_responses", []), generic.model_dump_json()],
                "status": "stopped" if generic.status == HumanResponseStatus.REJECT else "running"}

    def _make_proposal(self, state: _State) -> dict:
        input = _load_model(IntegratedWorkflowInput, state["input"])
        alternatives = _load_model(AlternativeAnalysisResult, state["alternative_result"]).alternatives
        ids = input.proposal_input.alternative_ids
        if len(ids) != len(set(ids)) or set(ids) != {item.id for item in alternatives}:
            raise IntegratedWorkflowError("Proposal alternative IDs must exactly match generated alternatives")
        result = self._proposal.generate(input.proposal_context, input.proposal_input)
        if result.status != ProposalStatus.READY or result.proposal is None:
            raise IntegratedWorkflowError(f"MCDA proposal is incomplete: {result.clarifications}")
        self._review.submit_proposal(input.request_id, result.proposal)
        return {"proposal_result": result.model_dump_json()}

    def _mcda_review(self, state: _State) -> dict:
        input = _load_model(IntegratedWorkflowInput, state["input"])
        proposal = _load_model(MCDAProposalResult, state["proposal_result"]).proposal
        deferrals = state.get("mcda_deferrals", [])
        raw = interrupt({"checkpoint_id": str(_checkpoint_id(input.workflow_id, "mcda", len(deferrals))),
                         "kind": "mcda", "proposal": _payload(proposal), "deferral_count": len(deferrals)})
        response = _load_model(CheckpointResponse, raw)
        self._validate_node_response(state, {"kind": "mcda", "checkpoint_id": str(_checkpoint_id(input.workflow_id, "mcda", len(deferrals)))}, response)
        if response.approval.action == ApprovalAction.DEFER:
            return {"mcda_deferrals": [*deferrals, response.approval.model_dump_json()], "status": "mcda_deferred"}
        self._review.record_review(input.request_id, proposal.id, response.approval,
                                   revision=response.revision, snapshot=response.snapshot)
        if response.approval.action == ApprovalAction.REJECT:
            return {"mcda_approval": response.approval.model_dump_json(), "status": "stopped"}
        return {"mcda_approval": response.approval.model_dump_json(), "mcda_snapshot": response.snapshot.model_dump_json(),
                "mcda_revision": response.revision.model_dump_json() if response.revision else None, "status": "running"}

    @staticmethod
    def _after_mcda(state: _State) -> str:
        return {"stopped": "stop", "mcda_deferred": "defer"}.get(state["status"], "next")

    def _calculate(self, state: _State) -> dict:
        input = _load_model(IntegratedWorkflowInput, state["input"])
        snapshot = _load_model(ApprovedMCDA, state["mcda_snapshot"])
        result = self._review.calculate(input.request_id, snapshot.id, result_id=input.result_id,
                                        calculated_at_utc=input.calculated_at_utc)
        return {"mcda_result": result.model_dump_json()}

    def _recommendation_inputs(self, state: _State) -> dict:
        input = _load_model(IntegratedWorkflowInput, state["input"])
        raw = interrupt({"checkpoint_id": str(_checkpoint_id(input.workflow_id, "recommendation_inputs")),
                         "kind": "recommendation_inputs", "snapshot": json.loads(state["mcda_snapshot"]),
                         "result": json.loads(state["mcda_result"]),
                         "instruction": "Supply explicit context, evidence, constraint and risk review assertions."})
        response = _load_model(CheckpointResponse, raw)
        self._validate_node_response(state, {"kind": "recommendation_inputs", "checkpoint_id": str(_checkpoint_id(input.workflow_id, "recommendation_inputs"))}, response)
        result = self._recommendation.attach(input.recommendation_context, response.recommendation_input)
        if result.blockers or result.recommendation is None:
            raise RecommendationBlockedError(result.blockers or ("No recommendation produced",))
        return {"recommendation_input": response.recommendation_input.model_dump_json(),
                "recommendation_result": result.model_dump_json()}

    def _recommendation_review(self, state: _State) -> dict:
        input = _load_model(IntegratedWorkflowInput, state["input"])
        result = _load_model(RecommendationAnalysisResult, state["recommendation_result"])
        deferrals = state.get("recommendation_deferrals", [])
        raw = interrupt({"checkpoint_id": str(_checkpoint_id(input.workflow_id, "recommendation", len(deferrals))),
                         "kind": "recommendation", "analysis": _payload(result), "deferral_count": len(deferrals)})
        response = _load_model(CheckpointResponse, raw)
        self._validate_node_response(state, {"kind": "recommendation", "checkpoint_id": str(_checkpoint_id(input.workflow_id, "recommendation", len(deferrals)))}, response)
        self.facade.record_approval(input.request_id, response.approval)
        if response.approval.action == ApprovalAction.DEFER:
            return {"recommendation_deferrals": [*deferrals, response.approval.model_dump_json()], "status": "recommendation_deferred"}
        return {"recommendation_approval": response.approval.model_dump_json(),
                "status": "stopped" if response.approval.action == ApprovalAction.REJECT else "running"}

    @staticmethod
    def _after_recommendation(state: _State) -> str:
        return {"stopped": "stop", "recommendation_deferred": "defer"}.get(state["status"], "next")

    def _final_decision(self, state: _State) -> dict:
        input = _load_model(IntegratedWorkflowInput, state["input"])
        raw = interrupt({"checkpoint_id": str(_checkpoint_id(input.workflow_id, "final_decision")),
                         "kind": "final_decision", "recommendation": json.loads(state["recommendation_result"]),
                         "approval": json.loads(state["recommendation_approval"])})
        response = _load_model(CheckpointResponse, raw)
        self._validate_node_response(state, {"kind": "final_decision", "checkpoint_id": str(_checkpoint_id(input.workflow_id, "final_decision"))}, response)
        self.facade.record_final_decision(input.request_id, response.final_decision)
        return {"final_decision": response.final_decision.model_dump_json(), "status": "completed"}

    def _validate_node_response(self, state: _State, pending: dict, response: CheckpointResponse) -> None:
        if response.checkpoint_id != UUID(pending["checkpoint_id"]):
            raise IntegratedWorkflowError("Response does not match the current checkpoint")
        input = _load_model(IntegratedWorkflowInput, state["input"])
        aggregate = self._aggregate(input.request_id)
        self._validate_execution(input, aggregate)
        self._validate_response(state, pending, response, input, aggregate)