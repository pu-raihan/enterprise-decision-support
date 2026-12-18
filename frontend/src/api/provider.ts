import type { CreateRequestInput, DecisionRequest, DemoMCDARevision, EvidenceRecord, FinalHumanDecision, WorkspaceData } from '../types/domain'

export type AppMode = 'demo' | 'connected'

export interface DataProvider {
  readonly mode: AppMode
  loadWorkspace(signal?: AbortSignal): Promise<WorkspaceData>
  createRequest(input: CreateRequestInput): Promise<DecisionRequest>
  ingestDemoEvidence?(requestId: string, file: File): Promise<EvidenceRecord>
  simulateReview?(reviewId: string, action: 'Approve' | 'Reject' | 'Defer'): Promise<void>
  simulateFinalDecision?(recommendationId: string, outcome: FinalHumanDecision['decision_outcome'], rationale: string): Promise<FinalHumanDecision>
  saveDemoMcdaRevision?(proposalId: string, weights: Record<string, string>, scores: Record<string, string>, note: string): Promise<DemoMCDARevision>
  retry(): Promise<WorkspaceData>
}

export class ApiUnavailableError extends Error {
  constructor(message = 'The backend does not expose an HTTP API yet. Demo data was not used as a fallback.') {
    super(message)
    this.name = 'ApiUnavailableError'
  }
}