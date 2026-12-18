import type { DataProvider } from './provider'
import type { ApprovalRecord, CreateRequestInput, DecisionContext, DecisionRequest, DemoMCDARevision, EvidenceRecord, FinalHumanDecision, WorkspaceData } from '../types/domain'
import { demoWorkspace } from '../demo/data'

function cloneData<T>(value: T): T {
  return structuredClone(value)
}

function canonicalJson(value: unknown): string {
  if (value === null || typeof value !== 'object') return JSON.stringify(value)
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(',')}]`
  const record = value as Record<string, unknown>
  return `{${Object.keys(record).sort().map((key) => `${JSON.stringify(key.normalize('NFC'))}:${canonicalJson(record[key])}`).join(',')}}`
}

export class DemoProvider implements DataProvider {
  readonly mode = 'demo' as const
  private data: WorkspaceData = cloneData(demoWorkspace)

  async loadWorkspace(): Promise<WorkspaceData> {
    return cloneData(this.data)
  }

  async createRequest(input: CreateRequestInput): Promise<DecisionRequest> {
    const now = new Date().toISOString()
    const id = crypto.randomUUID()
    const request: DecisionRequest = {
      id,
      title: input.title.trim(),
      category_id: input.category_id,
      status: 'Draft',
      created_by: input.created_by.trim(),
      created_at_utc: now,
      updated_at_utc: now,
      requested_decision_type: input.requested_decision_type.trim(),
    }
    const context: DecisionContext = {
      id: crypto.randomUUID(),
      decision_request_id: id,
      objective: input.context.objective.trim(),
      scope: input.context.scope.trim(),
      constraints: input.context.constraints,
      assumption_summary: input.context.assumption_summary?.trim() || null,
      version: 1,
      status: 'Active',
    }
    this.data.requests = [request, ...this.data.requests]
    this.data.contexts = [context, ...this.data.contexts]
    this.data.activity = [{ id: crypto.randomUUID(), title: 'Demo request created', detail: request.title, timestamp: now, kind: 'workflow' }, ...this.data.activity]
    return cloneData(request)
  }

  async ingestDemoEvidence(requestId: string, file: File): Promise<EvidenceRecord> {
    const request = this.data.requests.find((item) => item.id === requestId)
    if (!request) throw new Error('Select an existing demo request before adding sample evidence.')
    if (!/\.(txt|md|json|csv)$/i.test(file.name)) throw new Error('Supported demo file extensions are .txt, .md, .json and .csv.')
    if (file.size === 0 || file.size > 1_048_576) throw new Error('Choose a non-empty file no larger than 1 MiB.')
    const text = await file.text()
    let payload: Record<string, unknown>
    if (file.name.toLowerCase().endsWith('.json')) {
      let parsed: unknown
      try { parsed = JSON.parse(text) } catch { throw new Error('The selected JSON file is malformed; its contents were not displayed or uploaded.') }
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new Error('JSON demo evidence must contain an object.')
      payload = parsed as Record<string, unknown>
    } else {
      payload = { content: text, format: file.name.toLowerCase().endsWith('.md') ? 'text/markdown' : file.name.toLowerCase().endsWith('.csv') ? 'text/csv' : 'text/plain' }
    }
    const sourceReference = `demo-upload://${encodeURIComponent(file.name)}`
    const id = crypto.randomUUID()
    const now = new Date().toISOString()
    const userAssumption = { attributed_to: 'M Raihan', attribution_basis: 'Browser-only demonstration; not persisted' }
    const evidenceHashPayload = {
      schema_name: 'EvidenceRecord', schema_version: '1', evidence_type: 'UserAssumption',
      source_type: 'user_submission', source_reference: sourceReference, source_name: file.name,
      source_owner: 'Demo browser submission', is_authorised: false, authorisation_reference: null,
      observed_at_utc: null, retrieved_at_utc: now, reporting_period_start: null, reporting_period_end: null,
      payload, data_quality: { assessed_dimensions: [], assessment_basis: 'Demo browser upload; no source verification performed', notes: null },
      confidence: null, sensitivity: null, created_by: 'M Raihan', user_assumption_provenance: userAssumption,
      synthetic_provenance: null, calculated_provenance: null, interpretation_provenance: null,
    }
    const contentHash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(canonicalJson(evidenceHashPayload)))
    const evidence: EvidenceRecord = {
      id, decision_request_id: requestId, evidence_type: 'UserAssumption', source_type: 'user_submission',
      source_reference: sourceReference, source_name: file.name, source_owner: 'Demo browser submission',
      is_authorised: false, authorisation_reference: null,
      content_hash: [...new Uint8Array(contentHash)].map((byte) => byte.toString(16).padStart(2, '0')).join(''),
      retrieved_at_utc: now, payload, data_quality: { assessed_dimensions: [], assessment_basis: 'Demo browser upload; no source verification performed' },
      confidence: null, sensitivity: null, created_by: 'M Raihan', created_at_utc: now, status: 'Current',
      user_assumption_provenance: userAssumption,
    }
    this.data.evidence = [evidence, ...this.data.evidence]
    this.data.activity = [{ id: crypto.randomUUID(), title: 'Evidence added · Pre-Prod only', detail: `${file.name} · not sent to server`, timestamp: now, kind: 'evidence' }, ...this.data.activity]
    return cloneData(evidence)
  }

  async simulateReview(reviewId: string, action: 'Approve' | 'Reject' | 'Defer'): Promise<void> {
    const review = this.data.pendingReviews.find((item) => item.id === reviewId)
    if (!review || review.status !== 'Pending') throw new Error('This demo checkpoint is no longer pending.')
    const now = new Date().toISOString()
    if (action !== 'Defer') review.status = 'Completed'
    if (review.checkpoint === 'MCDAApproval' || review.checkpoint === 'FinalRecommendationReview') {
      const target = review.checkpoint === 'MCDAApproval' ? this.data.proposals.find((item) => item.decision_request_id === review.decision_request_id) : this.data.recommendations.find((item) => item.decision_request_id === review.decision_request_id)
      // MCDA cannot be validly approved without an approved snapshot and canonical
      // binding; keep this example action as local activity only.
      if (target && review.checkpoint === 'FinalRecommendationReview') {
        const approval: ApprovalRecord = {
          id: crypto.randomUUID(), decision_request_id: review.decision_request_id,
          workflow_execution_id: review.workflow_execution_id, action, checkpoint: review.checkpoint,
          reviewer_id: 'demo.reviewer', reviewer_role: 'DecisionReviewer', timestamp_utc: now,
          target_entity_type: 'DecisionRecommendation',
          target_entity_id: target.id, status: 'Active', snapshot_hash: '0'.repeat(64),
          approved_values: action === 'Approve' ? { entries: [{ key: 'demo_review_only', value: true }] } : null,
          comment: 'Synthetic interface action only; no backend approval was recorded.',
        }
        this.data.approvals.unshift(approval)
        const recommendation = this.data.recommendations.find((item) => item.id === target.id)
        if (recommendation && action !== 'Defer') {
          recommendation.status = action === 'Approve' ? 'ApprovedAsRecommendation' : 'Rejected'
          if (action === 'Approve') recommendation.recommendation_approval_id = approval.id
        }
      }
    }
    this.data.activity.unshift({ id: crypto.randomUUID(), title: `Demo review ${action.toLowerCase()}`, detail: `${review.checkpoint} · no backend mutation`, timestamp: now, kind: 'approval' })
  }

  async simulateFinalDecision(recommendationId: string, outcome: FinalHumanDecision['decision_outcome'], rationale: string): Promise<FinalHumanDecision> {
    const recommendation = this.data.recommendations.find((item) => item.id === recommendationId)
    if (!recommendation) throw new Error('Recommendation was not found in demo data.')
    const approval = this.data.approvals.find((item) => item.decision_request_id === recommendation.decision_request_id && item.checkpoint === 'FinalRecommendationReview' && item.action === 'Approve')
    if (!approval) throw new Error('A demo recommendation-review approval is required before this example final decision.')
    const decision: FinalHumanDecision = {
      id: crypto.randomUUID(), decision_request_id: recommendation.decision_request_id,
      recommendation_id: recommendation.id, selected_alternative_id: recommendation.recommended_alternative_id,
      decision_outcome: outcome, reviewer_id: 'demo.decision-maker', reviewer_role: 'DecisionMaker',
      approval_record_id: approval.id, rationale: rationale.trim(), decided_at_utc: new Date().toISOString(), status: 'Final',
    }
    this.data.finalDecisions.unshift(decision)
    this.data.activity.unshift({ id: crypto.randomUUID(), title: 'Demo final decision recorded', detail: 'Synthetic record · no enterprise action performed', timestamp: decision.decided_at_utc, kind: 'decision' })
    return cloneData(decision)
  }

  async saveDemoMcdaRevision(proposalId: string, weights: Record<string, string>, scores: Record<string, string>, note: string): Promise<DemoMCDARevision> {
    const proposal = this.data.proposals.find((item) => item.id === proposalId)
    if (!proposal) throw new Error('Demo MCDA proposal was not found.')
    const revision: DemoMCDARevision = {
      id: crypto.randomUUID(), proposal_id: proposalId, created_at_utc: new Date().toISOString(),
      reviewer_label: 'M Raihan', weights: { ...weights }, scores: { ...scores }, note: note.trim(), demo_only: true,
    }
    this.data.demoMcdaRevisions.unshift(revision)
    this.data.activity.unshift({ id: crypto.randomUUID(), title: 'Demo MCDA edits saved', detail: 'Local revision preview only · not a backend HumanMCDARevision', timestamp: revision.created_at_utc, kind: 'approval' })
    return cloneData(revision)
  }

  async retry(): Promise<WorkspaceData> {
    this.data = cloneData(demoWorkspace)
    return this.loadWorkspace()
  }
}