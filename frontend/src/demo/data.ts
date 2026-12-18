import type { WorkspaceData } from '../types/domain'

const created = '2026-12-17T09:00:00Z'
const updated = '2026-12-18T08:30:00Z'

const demoIdMap = new Map<string, string>()
function demoUuid(label: string): string {
  const known = demoIdMap.get(label)
  if (known) return known
  let first = 2166136261
  let second = 2246822519
  for (const char of label) {
    first = Math.imul(first ^ char.charCodeAt(0), 16777619) >>> 0
    second = Math.imul(second ^ char.charCodeAt(0), 3266489917) >>> 0
  }
  const tail = `${first.toString(16).padStart(8, '0')}${second.toString(16).padStart(8, '0')}`
  const hex = `${tail}${first.toString(16).padStart(8, '0')}${second.toString(16).padStart(8, '0')}`.slice(0, 32).split('')
  hex[12] = '5'
  hex[16] = ((parseInt(hex[16] ?? '8', 16) & 3) | 8).toString(16)
  const value = `${hex.slice(0, 8).join('')}-${hex.slice(8, 12).join('')}-${hex.slice(12, 16).join('')}-${hex.slice(16, 20).join('')}-${hex.slice(20).join('')}`
  demoIdMap.set(label, value)
  return value
}

function normalizeDemoIds<T>(value: T): T {
  if (Array.isArray(value)) return value.map((item) => normalizeDemoIds(item)) as T
  if (!value || typeof value !== 'object') return value
  const normalized: Record<string, unknown> = {}
  for (const [key, item] of Object.entries(value as Record<string, unknown>)) {
    if ((key === 'id' || key.endsWith('_id')) && typeof item === 'string' && /^(DR-|ctx-|ev-|risk-|alt-|wf-|agent-|approval-|proposal-|criterion-|score-|rec-|decision-|review-|act-)/.test(item)) {
      normalized[key] = demoUuid(item)
    } else if (key.endsWith('_ids') && Array.isArray(item)) {
      normalized[key] = item.map((reference) => typeof reference === 'string' && /^(DR-|ctx-|ev-|risk-|alt-|wf-|agent-|approval-|proposal-|criterion-|score-|rec-|decision-|review-|act-)/.test(reference) ? demoUuid(reference) : reference)
    } else {
      normalized[key] = normalizeDemoIds(item)
    }
  }
  return normalized as T
}

export const demoWorkspace: WorkspaceData = normalizeDemoIds<WorkspaceData>({
  requests: [
    { id: 'DR-2026-0142', title: 'Northstar market entry assessment', category_id: 'market_expansion', status: 'Active', created_by: 'Demo · Strategy Office', created_at_utc: created, updated_at_utc: updated, requested_decision_type: 'Evaluate a potential Nordic market entry' },
    { id: 'DR-2026-0138', title: 'Regional fulfilment strategy', category_id: 'operational_optimisation', status: 'WaitingApproval', created_by: 'Demo · Operations', created_at_utc: '2026-12-14T11:00:00Z', updated_at_utc: '2026-12-17T14:00:00Z', requested_decision_type: 'Choose a resilient fulfilment model' },
    { id: 'DR-2026-0129', title: 'Strategic supplier portfolio', category_id: 'supplier_selection', status: 'Active', created_by: 'Demo · Procurement', created_at_utc: '2026-12-10T10:15:00Z', updated_at_utc: '2026-12-16T15:40:00Z', requested_decision_type: 'Assess strategic supplier options' },
    { id: 'DR-2026-0117', title: '2027 investment priorities', category_id: 'investment_selection', status: 'Completed', created_by: 'Demo · Finance', created_at_utc: '2026-12-03T08:30:00Z', updated_at_utc: '2026-12-15T17:10:00Z', requested_decision_type: 'Prioritise a portfolio of investments' },
  ],
  contexts: [
    { id: 'ctx-northstar', decision_request_id: 'DR-2026-0142', objective: 'Evaluate a potential Nordic market entry', scope: 'Sweden and Denmark, planning horizon 2027–2029', constraints: ['Initial investment ceiling EUR 8 million', 'Maintain current service levels'], stakeholders: ['Strategy Office', 'Finance', 'Regional Operations'], decision_horizon_start: '2027-01-01', decision_horizon_end: '2029-12-31', data_cutoff_at_utc: '2026-12-15T00:00:00Z', assumption_summary: 'Demand estimates remain provisional pending local validation.', version: 2, status: 'Active' },
    { id: 'ctx-fulfilment', decision_request_id: 'DR-2026-0138', objective: 'Choose a resilient fulfilment model', scope: 'Northern Europe network', constraints: ['No reduction in service level'], stakeholders: ['Operations', 'Customer Experience'], version: 1, status: 'Active' },
  ],
  evidence: [
    { id: 'ev-0142-01', decision_request_id: 'DR-2026-0142', evidence_type: 'SyntheticData', source_type: 'synthetic_dataset', source_reference: 'demo://market-scan-q4-v1', source_name: 'Regional market scan · synthetic sample', source_owner: 'Demo dataset', is_authorised: false, authorisation_reference: null, content_hash: 'c5b403b98b763a50a81191e39a5481d514af6b12d8a53017bb3f32a5ec945e15', observed_at_utc: '2026-12-12T10:00:00Z', retrieved_at_utc: '2026-12-12T10:05:00Z', reporting_period_start: '2026-10-01', reporting_period_end: '2026-12-15', payload: { category: 'market conditions', summary: 'Synthetic regional market scan for interface demonstration', estimated_demand_index: 68, currency: 'EUR' }, data_quality: { assessed_dimensions: ['Completeness'], assessment_basis: 'Synthetic UI fixture; not a verified source assessment' }, confidence: 'Medium', sensitivity: 'Internal', created_by: 'Demo fixture', created_at_utc: '2026-12-12T10:10:00Z', status: 'Current', synthetic_provenance: { generator: 'Frontend demo seed', dataset_reference: 'demo://market-scan-q4-v1', dataset_version: '1', generated_at_utc: '2026-12-12T10:00:00Z' } },
    { id: 'ev-0142-02', decision_request_id: 'DR-2026-0142', evidence_type: 'UserAssumption', source_type: 'user_submission', source_reference: 'demo://assumption/local-partner-capacity', source_name: 'Demo · Reviewer assumption', source_owner: 'Demo · Strategy Office', is_authorised: false, content_hash: 'af84cd1ac4f4312c32d31051b2c4306b45e2736e03abacbc4963359cdfab20d6', payload: { assumption: 'Local partner capacity is sufficient for phased launch.' }, data_quality: { assessed_dimensions: [], assessment_basis: 'Explicitly supplied assumption; not independently validated' }, confidence: 'Low', sensitivity: 'Internal', created_by: 'M Raihan', created_at_utc: '2026-12-12T11:00:00Z', status: 'Current', user_assumption_provenance: { attributed_to: 'M Raihan', attribution_basis: 'Synthetic demonstration record' } },
    { id: 'ev-0138-01', decision_request_id: 'DR-2026-0138', evidence_type: 'SyntheticData', source_type: 'synthetic_dataset', source_reference: 'demo://fulfilment/scenario-v1', source_name: 'Demo fulfilment scenario', source_owner: 'Demo dataset', is_authorised: false, content_hash: '0012f66b543b39154da875cc582bb2b1f3265303b134cedcf9eb013b8158ef66', payload: { scenario: 'Illustrative capacity and lead-time profile', lead_time_days: 4 }, data_quality: { assessed_dimensions: [], assessment_basis: 'Generated synthetic fixture' }, created_by: 'Demo fixture', created_at_utc: '2026-12-15T12:00:00Z', status: 'Current', synthetic_provenance: { generator: 'Frontend demo seed', dataset_reference: 'demo://fulfilment/scenario-v1', dataset_version: '1', generated_at_utc: '2026-12-15T12:00:00Z' } },
  ],
  risks: [
    { id: 'risk-0142-01', decision_request_id: 'DR-2026-0142', title: 'Demand estimate requires validation', description: 'The supplied market scan is synthetic and cannot establish realised demand.', category: 'EvidenceQuality', probability_state: 'InsufficientEvidence', impact_state: 'InsufficientEvidence', qualitative_assessment: 'Evidence limitation; not an asserted business event.', assessment_basis: 'Demo-only record; validate source evidence and demand assumptions with an authorized source.', status: 'UnderReview', evidence_ids: ['ev-0142-01'], created_by: 'Demo fixture', created_at_utc: '2026-12-16T09:00:00Z' },
    { id: 'risk-0142-02', decision_request_id: 'DR-2026-0142', title: 'Partner capacity assumption is unverified', description: 'A supplied assumption describes partner capacity without supporting retrieved evidence.', category: 'AssumptionBasedPotentialRisk', probability_state: 'InsufficientEvidence', impact_state: 'InsufficientEvidence', assessment_basis: 'Synthetic demonstration assertion; likelihood and impact are not assessed.', status: 'Identified', evidence_ids: ['ev-0142-02'], created_by: 'Demo fixture', created_at_utc: '2026-12-16T10:00:00Z' },
    { id: 'risk-0138-01', decision_request_id: 'DR-2026-0138', title: 'Service continuity requires review', description: 'Operational continuity has not been assessed from verified evidence.', category: 'Operational', probability_state: 'Unknown', impact_state: 'Unknown', assessment_basis: 'Demo-only placeholder. No numeric severity is calculated.', status: 'UnderReview', evidence_ids: ['ev-0138-01'], created_by: 'Demo fixture', created_at_utc: '2026-12-17T10:00:00Z' },
  ],
  alternatives: [
    { id: 'alt-0142-01', decision_request_id: 'DR-2026-0142', name: 'Phased partner-led launch', description: 'Enter selected segments through a local partner before expanding.', status: 'UnderReview', source_type: 'HumanProposed', created_at_utc: '2026-12-16T12:00:00Z' },
    { id: 'alt-0142-02', decision_request_id: 'DR-2026-0142', name: 'Direct regional operation', description: 'Establish a directly managed regional operation in the target markets.', status: 'Proposed', source_type: 'HumanProposed', created_at_utc: '2026-12-16T12:15:00Z' },
    { id: 'alt-0138-01', decision_request_id: 'DR-2026-0138', name: 'Regional hub', description: 'Consolidate inventory at one regional fulfilment hub.', status: 'Proposed', source_type: 'HumanProposed', created_at_utc: '2026-12-15T12:30:00Z' },
    { id: 'alt-0117-01', decision_request_id: 'DR-2026-0117', name: 'Portfolio option A', description: 'Illustrative completed-workflow alternative for the demo decision record.', status: 'Approved', source_type: 'HumanProposed', created_at_utc: '2026-12-10T12:00:00Z' },
  ],
  alternativeEvaluations: [
    { alternative_id: 'alt-0142-01', assessments: [{ aspect: 'Partner capacity', assessment: 'Capacity may support a phased entry; this is a supplied hypothesis requiring validation.', basis: 'Hypothesis', evidence: [{ evidence_id: 'ev-0142-02', evidence_type: 'UserAssumption', status: 'Current', explicitly_authorised: false, source_reference: 'demo://assumption/local-partner-capacity', limitations: ['User assumption, not a retrieved fact.', 'Not independently validated.'] }], uncertainties: ['Local partner capability and capacity require human validation.'] }], constraints: [{ context_id: 'ctx-northstar', context_version: 2, context_status: 'Active', constraint: 'Initial investment ceiling EUR 8 million', compliance: 'Not assessed' }], uncertainties: ['Candidate and qualitative assessment are supplied demo claims.', 'Constraint compliance has not been assessed.', 'Cost estimates were not supplied.'] },
    { alternative_id: 'alt-0142-02', assessments: [{ aspect: 'Operating model', assessment: 'A directly managed operation is a supplied option; licensing and hiring are unresolved.', basis: 'Hypothesis', evidence: [{ evidence_id: 'ev-0142-01', evidence_type: 'SyntheticData', status: 'Current', explicitly_authorised: false, source_reference: 'demo://market-scan-q4-v1', limitations: ['Synthetic demonstration data; not an authorized retrieved fact.', 'Evidence quality and factual content are not verified.'] }], uncertainties: ['Hiring requirements and licensing status need verification.'] }], constraints: [{ context_id: 'ctx-northstar', context_version: 2, context_status: 'Active', constraint: 'Initial investment ceiling EUR 8 million', compliance: 'Not assessed' }], uncertainties: ['Candidate assessment is a supplied claim, not verified evidence.', 'Constraint compliance has not been assessed.', 'Cost estimates were not supplied.'] },
    { alternative_id: 'alt-0138-01', assessments: [], constraints: [{ context_id: 'ctx-fulfilment', context_version: 1, context_status: 'Active', constraint: 'No reduction in service level', compliance: 'Not assessed' }], uncertainties: ['Only synthetic scenario data was supplied.', 'Constraint applicability and compliance require human review.'] },
  ],
  workflows: [
    { id: 'wf-0142-01', decision_request_id: 'DR-2026-0142', workflow_version: '3.5-demo', status: 'Running', started_at_utc: '2026-12-16T12:00:00Z', current_stage: 'mcda_review' },
    { id: 'wf-0138-01', decision_request_id: 'DR-2026-0138', workflow_version: '3.5-demo', status: 'WaitingApproval', started_at_utc: '2026-12-15T09:00:00Z', current_stage: 'recommendation_review' },
    { id: 'wf-0117-01', decision_request_id: 'DR-2026-0117', workflow_version: '3.5-demo', status: 'Completed', started_at_utc: '2026-12-10T09:00:00Z', completed_at_utc: '2026-12-15T17:00:00Z', current_stage: 'm3.5:completed' },
  ],
  agents: [
    { id: 'agent-0142-context', workflow_execution_id: 'wf-0142-01', agent_role: 'EnterpriseContextInterpreter', task_scope: 'Interpret the supplied enterprise decision context', status: 'Completed', tool_permissions: { allowed_tools: [] }, input_reference_ids: ['ctx-northstar'], output_summary: 'Demo context interpretation; not an actual execution trace.', started_at_utc: '2026-12-16T12:00:00Z', completed_at_utc: '2026-12-16T12:01:00Z' },
    { id: 'agent-0142-evidence', workflow_execution_id: 'wf-0142-01', agent_role: 'EvidenceProcessor', task_scope: 'Assess supplied evidence provenance and relevance', status: 'Completed', tool_permissions: { allowed_tools: [] }, input_reference_ids: ['ctx-northstar', 'ev-0142-01', 'ev-0142-02'], output_summary: 'Demo evidence provenance and relevance assessment.', started_at_utc: '2026-12-16T12:01:00Z', completed_at_utc: '2026-12-16T12:02:00Z' },
    { id: 'agent-0142-risk', workflow_execution_id: 'wf-0142-01', agent_role: 'RiskAnalyzer', task_scope: 'Identify and assess risks without MCDA conversion', status: 'Completed', tool_permissions: { allowed_tools: [] }, input_reference_ids: ['ctx-northstar', 'ev-0142-01', 'ev-0142-02'], output_summary: 'Demo risk assessment; likelihood and impact remain unverified.', started_at_utc: '2026-12-16T12:02:00Z', completed_at_utc: '2026-12-16T12:04:00Z' },
    { id: 'agent-0142-alt', workflow_execution_id: 'wf-0142-01', agent_role: 'AlternativeAnalyzer', task_scope: 'Prepare and evaluate supplied strategic alternatives', status: 'Completed', tool_permissions: { allowed_tools: [] }, input_reference_ids: ['ctx-northstar', 'ev-0142-01'], output_summary: 'Demo supplied-option evaluation.', started_at_utc: '2026-12-16T12:05:00Z', completed_at_utc: '2026-12-16T12:06:00Z' },
    { id: 'agent-0142-mcda', workflow_execution_id: 'wf-0142-01', agent_role: 'MCDAProposer', task_scope: 'Prepare a supplied MCDA proposal', status: 'Completed', tool_permissions: { allowed_tools: [] }, input_reference_ids: ['alt-0142-01', 'alt-0142-02'], output_summary: 'Demo proposal values; not approved.', started_at_utc: '2026-12-17T09:00:00Z', completed_at_utc: '2026-12-17T09:01:00Z' },
    { id: 'agent-0138-rec', workflow_execution_id: 'wf-0138-01', agent_role: 'RecommendationAnalyzer', task_scope: 'Prepare a governed recommendation from approved MCDA', status: 'Completed', tool_permissions: { allowed_tools: [] }, input_reference_ids: ['alt-0138-01'], output_summary: 'Synthetic recommendation display fixture.', started_at_utc: '2026-12-17T10:58:00Z', completed_at_utc: '2026-12-17T11:00:00Z' },
  ],
  toolCalls: [],
  approvals: [
    { id: 'approval-demo-0142', decision_request_id: 'DR-2026-0142', workflow_execution_id: 'wf-0142-01', action: 'Defer', checkpoint: 'MCDAApproval', reviewer_id: 'demo.reviewer', reviewer_role: 'DecisionReviewer', timestamp_utc: '2026-12-17T10:30:00Z', target_entity_type: 'MCDAProposal', target_entity_id: 'proposal-0142', status: 'Active', snapshot_hash: '2a3d8e4ba2f2cdbd4a0d61d2a16fd03380ccbaade850768946cf73fed5174d21', comment: 'Demo record · clarify scale before approval' },
    { id: 'approval-demo-0117', decision_request_id: 'DR-2026-0117', workflow_execution_id: 'wf-0117-01', action: 'Approve', checkpoint: 'FinalRecommendationReview', reviewer_id: 'demo.reviewer', reviewer_role: 'DecisionReviewer', timestamp_utc: '2026-12-15T16:30:00Z', target_entity_type: 'DecisionRecommendation', target_entity_id: 'rec-0117', status: 'Active', snapshot_hash: '09b1163e37a63ce0102de52f548a2e3bf366610b894f2b26c734e1059eedfb51', approved_values: { entries: [{ key: 'demo', value: true }] } },
  ],
  demoMcdaRevisions: [],
  proposals: [{
    id: 'proposal-0142', decision_request_id: 'DR-2026-0142', agent_execution_id: 'agent-0142-mcda', workflow_execution_id: 'wf-0142-01', status: 'Proposed', calculation_method: 'WeightedSum', normalization_method: 'FixedScale0To1', proposed_weight_sum: '1.00', created_at_utc: '2026-12-17T09:00:00Z',
    criteria: [
      { id: 'criterion-growth', proposal_id: 'proposal-0142', name: 'Strategic fit', description: 'Alignment with the stated regional objective.', direction: 'Maximize', weight: '0.60', scale: 'Fixed', fixed_minimum: '0', fixed_maximum: '100', status: 'Proposed' },
      { id: 'criterion-cost', proposal_id: 'proposal-0142', name: 'Implementation cost', description: 'Relative cost within the supplied fixed scale.', direction: 'Minimize', weight: '0.40', scale: 'Fixed', fixed_minimum: '0', fixed_maximum: '100', status: 'Proposed' },
    ],
    alternative_scores: [
      { id: 'score-a-growth', proposal_id: 'proposal-0142', alternative_id: 'alt-0142-01', criterion_id: 'criterion-growth', proposed_score: '78.5', score_status: 'Provided', rationale: 'Synthetic proposal value; review before use.', evidence_ids: ['ev-0142-01'], created_at_utc: '2026-12-17T09:00:00Z' },
      { id: 'score-a-cost', proposal_id: 'proposal-0142', alternative_id: 'alt-0142-01', criterion_id: 'criterion-cost', proposed_score: '62', score_status: 'Provided', rationale: 'Synthetic proposal value; review before use.', evidence_ids: ['ev-0142-01'], created_at_utc: '2026-12-17T09:00:00Z' },
      { id: 'score-b-growth', proposal_id: 'proposal-0142', alternative_id: 'alt-0142-02', criterion_id: 'criterion-growth', proposed_score: '72', score_status: 'Provided', rationale: 'Synthetic proposal value; review before use.', evidence_ids: ['ev-0142-01'], created_at_utc: '2026-12-17T09:00:00Z' },
      { id: 'score-b-cost', proposal_id: 'proposal-0142', alternative_id: 'alt-0142-02', criterion_id: 'criterion-cost', score_status: 'Missing', rationale: 'No score supplied.', created_at_utc: '2026-12-17T09:00:00Z' },
    ],
  }],
  approvedMcdas: [],
  results: [],
  recommendations: [
    { id: 'rec-0138', decision_request_id: 'DR-2026-0138', workflow_execution_id: 'wf-0138-01', recommended_alternative_id: 'alt-0138-01', summary: 'Consider the regional hub option after verifying continuity assumptions.', rationale: 'This is a synthetic prepared recommendation for interface demonstration, not a decision.', mcda_result_id: null, risk_ids: ['risk-0138-01'], evidence_ids: ['ev-0138-01'], limitations: 'Synthetic demo content; no underlying approved calculation is shown.', status: 'AwaitingReview', prepared_by: 'Demo recommendation agent', created_at_utc: '2026-12-17T11:00:00Z' },
    { id: 'rec-0117', decision_request_id: 'DR-2026-0117', workflow_execution_id: 'wf-0117-01', recommended_alternative_id: null, summary: 'Demonstration recommendation for the completed sample workflow.', rationale: 'Synthetic placeholder only.', status: 'ApprovedAsRecommendation', prepared_by: 'Demo recommendation agent', created_at_utc: '2026-12-15T15:00:00Z', recommendation_approval_id: 'approval-demo-0117' },
  ],
  finalDecisions: [{ id: 'decision-0117', decision_request_id: 'DR-2026-0117', recommendation_id: 'rec-0117', selected_alternative_id: 'alt-0117-01', decision_outcome: 'ApprovedWithConditions', reviewer_id: 'demo.decision-maker', reviewer_role: 'DecisionMaker', approval_record_id: 'approval-demo-0117', rationale: 'Demo-only final decision record.', decided_at_utc: '2026-12-15T17:00:00Z', status: 'Final' }],
  pendingReviews: [
    { id: 'review-0142', decision_request_id: 'DR-2026-0142', workflow_execution_id: 'wf-0142-01', checkpoint: 'MCDAApproval', reason: 'One proposed alternative score is missing; human review required.', status: 'Pending' },
    { id: 'review-0138', decision_request_id: 'DR-2026-0138', workflow_execution_id: 'wf-0138-01', checkpoint: 'FinalRecommendationReview', reason: 'Review the prepared recommendation and its limitations.', status: 'Pending' },
  ],
  activity: [
    { id: 'act-1', title: 'MCDA proposal deferred', detail: 'Northstar market entry · synthetic demonstration event', timestamp: '2026-12-17T10:30:00Z', kind: 'approval' },
    { id: 'act-2', title: 'Evidence added to demo workspace', detail: 'Regional market scan · synthetic sample', timestamp: '2026-12-16T12:00:00Z', kind: 'evidence' },
    { id: 'act-3', title: 'Workflow reached review', detail: 'Regional fulfilment strategy · demo checkpoint', timestamp: '2026-12-15T09:00:00Z', kind: 'workflow' },
    { id: 'act-4', title: 'Final decision recorded', detail: '2027 investment priorities · demo record', timestamp: '2026-12-15T17:00:00Z', kind: 'decision' },
  ],
})