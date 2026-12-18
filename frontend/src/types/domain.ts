export type RequestStatus = 'Draft' | 'Active' | 'WaitingApproval' | 'Completed' | 'Cancelled' | 'Superseded'
export type EvidenceType = 'RetrievedFact' | 'SyntheticData' | 'UserAssumption' | 'CalculatedValue' | 'GeneratedInterpretation'
export type RiskStatus = 'Identified' | 'UnderReview' | 'Assessed' | 'Accepted' | 'Mitigated' | 'Closed' | 'Superseded'
export type CheckpointKind = 'Uncertainty' | 'RiskReview' | 'AlternativeReview' | 'MCDAApproval' | 'FinalRecommendationReview' | 'FinalDecision'

export interface DecisionRequest {
  id: string
  title: string
  category_id: string
  status: RequestStatus
  created_by: string
  created_at_utc: string
  updated_at_utc: string
  requested_decision_type: string
}

export interface DecisionContext {
  id: string
  decision_request_id: string
  objective: string
  scope: string
  constraints: string[]
  stakeholders?: string[] | null
  decision_horizon_start?: string | null
  decision_horizon_end?: string | null
  data_cutoff_at_utc?: string | null
  assumption_summary?: string | null
  version: number
  status: 'Draft' | 'Active' | 'Superseded'
}

export interface EvidenceRecord {
  id: string
  decision_request_id: string
  evidence_type: EvidenceType
  source_type: string
  source_reference: string
  source_name: string
  source_owner: string
  is_authorised: boolean
  authorisation_reference?: string | null
  content_hash: string
  observed_at_utc?: string | null
  retrieved_at_utc?: string | null
  reporting_period_start?: string | null
  reporting_period_end?: string | null
  payload: Record<string, unknown>
  data_quality: { assessed_dimensions: string[]; assessment_basis?: string | null; notes?: string | null }
  confidence?: 'Low' | 'Medium' | 'High' | null
  sensitivity?: 'Public' | 'Internal' | 'Restricted' | null
  created_by: string
  created_at_utc: string
  status: 'Current' | 'Superseded' | 'Rejected' | 'Invalidated'
  synthetic_provenance?: Record<string, unknown> | null
  user_assumption_provenance?: Record<string, unknown> | null
  calculated_provenance?: Record<string, unknown> | null
  interpretation_provenance?: Record<string, unknown> | null
}

export interface RiskRecord {
  id: string
  decision_request_id: string
  title: string
  description: string
  category: string
  probability_assessment?: 'Low' | 'Medium' | 'High' | null
  impact_assessment?: 'Low' | 'Medium' | 'High' | null
  probability_state: 'Assessed' | 'Unknown' | 'InsufficientEvidence'
  impact_state: 'Assessed' | 'Unknown' | 'InsufficientEvidence'
  qualitative_assessment?: string | null
  confidence?: 'Low' | 'Medium' | 'High' | null
  assessment_basis: string
  risk_score?: string | null
  status: RiskStatus
  evidence_ids?: string[] | null
  owner?: string | null
  created_by: string
  created_at_utc: string
}

export interface StrategicAlternative {
  id: string
  decision_request_id: string
  name: string
  description: string
  status: 'Proposed' | 'UnderReview' | 'Approved' | 'Rejected' | 'Superseded'
  source_type: 'AgentGenerated' | 'HumanProposed' | 'SystemImported'
  source_execution_id?: string | null
  created_at_utc: string
}

export interface WorkflowExecution {
  id: string
  decision_request_id: string
  workflow_version: string
  status: 'Running' | 'WaitingApproval' | 'Completed' | 'Failed' | 'Stopped' | 'Superseded'
  started_at_utc: string
  completed_at_utc?: string | null
  current_stage?: string | null
  stopping_reason?: string | null
  error_summary?: string | null
}

export interface ApprovalRecord {
  id: string
  decision_request_id: string
  workflow_execution_id?: string | null
  action: 'Approve' | 'Reject' | 'Modify' | 'Defer' | 'Escalate'
  checkpoint: 'Uncertainty' | 'RiskReview' | 'MCDAApproval' | 'FinalRecommendationReview'
  reviewer_id: string
  reviewer_role: string
  timestamp_utc: string
  target_entity_type: string
  target_entity_id: string
  status: 'Active' | 'Superseded'
  snapshot_hash: string
  approved_values?: { entries: Array<{ key: string; value: string | number | boolean | null }> } | null
  comment?: string | null
}

export interface MCDAProposal {
  id: string
  decision_request_id: string
  agent_execution_id: string
  workflow_execution_id: string
  status: 'Proposed' | 'Withdrawn' | 'Superseded' | 'Rejected'
  calculation_method: 'WeightedSum'
  normalization_method: string
  proposed_weight_sum?: string | null
  created_at_utc: string
  criteria: Array<{
    id: string; proposal_id: string; name: string; description: string; direction: 'Minimize' | 'Maximize';
    weight: string; scale: string; fixed_minimum: string; fixed_maximum: string; status: string
  }>
  alternative_scores: Array<{
    id: string; proposal_id: string; alternative_id: string; criterion_id: string; proposed_score?: string | null;
    score_status: 'Provided' | 'Missing'; rationale?: string | null; evidence_ids?: string[] | null; created_at_utc: string
  }>
}

export interface ApprovedMCDA {
  id: string
  source_proposal_id: string
  revision_id?: string | null
  approval_record_id: string
  input_hash: string
  status: 'Approved' | 'Invalidated' | 'Superseded'
  approved_at_utc: string
  reviewer_id: string
  alternative_ids: string[]
}

export interface MCDAResult {
  id: string
  approved_mcda_id: string
  input_hash: string
  status: 'Calculated' | 'Invalidated' | 'Superseded'
  ranking_status: 'Complete' | 'Partial' | 'NoFormalRanking'
  calculation_timestamp_utc: string
  alternative_ranking: Array<{
    alternative_id: string; weighted_score?: string | null; rank?: number | null;
    status: 'Valid' | 'BlockedOrInvalid'; blocking_reasons: string[]
  }>
}

export interface DemoMCDARevision {
  id: string
  proposal_id: string
  created_at_utc: string
  reviewer_label: string
  weights: Record<string, string>
  scores: Record<string, string>
  note: string
  demo_only: true
}

export interface DecisionRecommendation {
  id: string
  decision_request_id: string
  workflow_execution_id: string
  recommended_alternative_id?: string | null
  summary: string
  rationale: string
  mcda_result_id?: string | null
  risk_ids?: string[] | null
  evidence_ids?: string[] | null
  limitations?: string | null
  status: 'Draft' | 'Prepared' | 'AwaitingReview' | 'ApprovedAsRecommendation' | 'Rejected' | 'Superseded'
  prepared_by: string
  created_at_utc: string
  recommendation_approval_id?: string | null
}

export interface FinalHumanDecision {
  id: string
  decision_request_id: string
  recommendation_id?: string | null
  selected_alternative_id?: string | null
  decision_outcome: 'Approved' | 'ApprovedWithConditions' | 'Deferred' | 'Rejected' | 'Escalated'
  reviewer_id: string
  reviewer_role: string
  approval_record_id: string
  rationale: string
  decided_at_utc: string
  status: 'Final' | 'Superseded'
}

export interface PendingReview {
  id: string
  decision_request_id: string
  workflow_execution_id: string
  checkpoint: CheckpointKind
  reason: string
  status: 'Pending' | 'Completed'
}

export interface ActivityEntry {
  id: string
  title: string
  detail: string
  timestamp: string
  kind: 'workflow' | 'evidence' | 'approval' | 'decision'
}

export interface WorkspaceData {
  requests: DecisionRequest[]
  contexts: DecisionContext[]
  evidence: EvidenceRecord[]
  risks: RiskRecord[]
  alternatives: StrategicAlternative[]
  alternativeEvaluations: AlternativeEvaluation[]
  workflows: WorkflowExecution[]
  agents: AgentExecution[]
  toolCalls: ToolCallEvent[]
  approvals: ApprovalRecord[]
  proposals: MCDAProposal[]
  demoMcdaRevisions: DemoMCDARevision[]
  approvedMcdas: ApprovedMCDA[]
  results: MCDAResult[]
  recommendations: DecisionRecommendation[]
  finalDecisions: FinalHumanDecision[]
  pendingReviews: PendingReview[]
  activity: ActivityEntry[]
}

export interface CreateRequestInput {
  title: string
  category_id: string
  requested_decision_type: string
  created_by: string
  context: Pick<DecisionContext, 'objective' | 'scope' | 'constraints' | 'assumption_summary'>
}

export interface AlternativeEvaluation {
  alternative_id: string
  assessments: Array<{
    aspect: string
    assessment: string
    basis: 'Reported' | 'Hypothesis'
    evidence: Array<{
      evidence_id: string
      evidence_type: EvidenceType
      status: EvidenceRecord['status']
      explicitly_authorised: boolean
      source_reference: string
      limitations: string[]
    }>
    uncertainties: string[]
  }>
  constraints: Array<{
    context_id: string
    context_version: number
    context_status: DecisionContext['status']
    constraint: string
    compliance: string
  }>
  uncertainties: string[]
}

export interface AgentExecution {
  id: string
  workflow_execution_id: string
  agent_role: string
  task_scope: string
  status: 'Running' | 'Completed' | 'Failed' | 'Stopped' | 'Superseded'
  tool_permissions: { allowed_tools: string[] }
  input_reference_ids?: string[] | null
  output_summary?: string | null
  error_record?: string | null
  started_at_utc: string
  completed_at_utc?: string | null
  stopping_reason?: string | null
}

export interface ToolCallEvent {
  id: string
  agent_execution_id: string
  workflow_execution_id: string
  tool_name: string
  tool_version: string
  started_at_utc: string
  completed_at_utc?: string | null
  status: 'Running' | 'Completed' | 'Failed' | 'Rejected'
  input_hash: string
  output_reference?: string | null
  output_hash?: string | null
  error_record?: string | null
}