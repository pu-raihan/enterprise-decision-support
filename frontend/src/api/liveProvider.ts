import { httpClient } from './client'
import { ApiUnavailableError, type DataProvider } from './provider'
import type { CreateRequestInput, DecisionRequest, DemoMCDARevision, EvidenceRecord, WorkspaceData } from '../types/domain'

/**
 * Explicitly unavailable until backend HTTP routes are implemented.
 * Axios is centralized here, but no endpoint paths are fabricated.
 */
export class ConnectedProvider implements DataProvider {
  readonly mode = 'connected' as const

  async loadWorkspace(_signal?: AbortSignal): Promise<WorkspaceData> {
    if (!httpClient.defaults.baseURL) throw new ApiUnavailableError('VITE_API_BASE_URL is not configured.')
    throw new ApiUnavailableError()
  }

  async createRequest(_input: CreateRequestInput): Promise<DecisionRequest> {
    if (!httpClient.defaults.baseURL) throw new ApiUnavailableError('VITE_API_BASE_URL is not configured.')
    throw new ApiUnavailableError('Request creation is unavailable: the backend has no HTTP API route.')
  }

  async ingestDemoEvidence(_requestId: string, _file: File): Promise<EvidenceRecord> {
    throw new ApiUnavailableError('Evidence ingestion requires a backend HTTP route; no file was uploaded.')
  }

  async simulateReview(): Promise<void> {
    throw new ApiUnavailableError('Human review requires the backend workflow API; no approval was recorded.')
  }

  async simulateFinalDecision(): Promise<never> {
    throw new ApiUnavailableError('Final decision recording requires the backend application API; no decision was recorded.')
  }

  async saveDemoMcdaRevision(): Promise<DemoMCDARevision> {
    throw new ApiUnavailableError('MCDA revision submission requires the backend review API; no revision was saved.')
  }

  async retry(): Promise<WorkspaceData> {
    return this.loadWorkspace()
  }
}