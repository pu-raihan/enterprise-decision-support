import { defineStore } from 'pinia'
import { computed, ref, shallowRef } from 'vue'
import { DemoProvider } from '../api/demoProvider'
import { ConnectedProvider } from '../api/liveProvider'
import { ApiUnavailableError, type AppMode, type DataProvider } from '../api/provider'
import type { CreateRequestInput, FinalHumanDecision, WorkspaceData } from '../types/domain'

const emptyWorkspace = (): WorkspaceData => ({
  requests: [], contexts: [], evidence: [], risks: [], alternatives: [], workflows: [], approvals: [],
  alternativeEvaluations: [], agents: [], toolCalls: [], proposals: [], demoMcdaRevisions: [], approvedMcdas: [], results: [], recommendations: [], finalDecisions: [], pendingReviews: [], activity: [],
})

export const useWorkspaceStore = defineStore('workspace', () => {
  const mode = ref<AppMode>(import.meta.env.VITE_DATA_MODE === 'connected' ? 'connected' : 'demo')
  const provider = shallowRef<DataProvider>(mode.value === 'demo' ? new DemoProvider() : new ConnectedProvider())
  const data = ref<WorkspaceData>(emptyWorkspace())
  const loading = ref(false)
  const loadError = ref<string | null>(null)
  const ready = ref(false)

  const pendingCount = computed(() => data.value.pendingReviews.filter((review) => review.status === 'Pending').length)
  const activeWorkflowCount = computed(() => data.value.workflows.filter((workflow) => workflow.status === 'Running' || workflow.status === 'WaitingApproval').length)
  const completedCount = computed(() => data.value.finalDecisions.length)

  async function load(signal?: AbortSignal): Promise<void> {
    loading.value = true
    loadError.value = null
    try {
      data.value = await provider.value.loadWorkspace(signal)
      ready.value = true
    } catch (error) {
      loadError.value = error instanceof Error ? error.message : 'Unable to load workspace data.'
      ready.value = false
      throw error
    } finally {
      loading.value = false
    }
  }

  async function createRequest(input: CreateRequestInput) {
    const request = await provider.value.createRequest(input)
    if (provider.value.mode === 'demo') data.value = await provider.value.loadWorkspace()
    return request
  }

  async function retry() {
    data.value = await provider.value.retry()
    loadError.value = null
    ready.value = true
  }

  async function simulateReview(reviewId: string, action: 'Approve' | 'Reject' | 'Defer') {
    if (!provider.value.simulateReview) throw new ApiUnavailableError('Review response is not available from the active provider.')
    await provider.value.simulateReview(reviewId, action)
    data.value = await provider.value.loadWorkspace()
  }

  async function simulateFinalDecision(recommendationId: string, outcome: FinalHumanDecision['decision_outcome'], rationale: string) {
    if (!provider.value.simulateFinalDecision) throw new ApiUnavailableError('Final decision recording is not available from the active provider.')
    const decision = await provider.value.simulateFinalDecision(recommendationId, outcome, rationale)
    data.value = await provider.value.loadWorkspace()
    return decision
  }

  async function ingestEvidence(requestId: string, file: File) {
    if (!provider.value.ingestDemoEvidence) throw new ApiUnavailableError('Evidence ingestion is not available from the active provider.')
    const record = await provider.value.ingestDemoEvidence(requestId, file)
    data.value = await provider.value.loadWorkspace()
    return record
  }

  async function saveDemoMcdaRevision(proposalId: string, weights: Record<string, string>, scores: Record<string, string>, note: string) {
    if (!provider.value.saveDemoMcdaRevision) throw new ApiUnavailableError('MCDA revision submission is unavailable from the active provider.')
    const revision = await provider.value.saveDemoMcdaRevision(proposalId, weights, scores, note)
    data.value = await provider.value.loadWorkspace()
    return revision
  }

  function setMode(nextMode: AppMode): void {
    mode.value = nextMode
    provider.value = nextMode === 'demo' ? new DemoProvider() : new ConnectedProvider()
    data.value = emptyWorkspace()
    ready.value = false
    loadError.value = null
  }

  function findRequest(id: string) {
    return data.value.requests.find((request) => request.id === id)
  }

  function findContext(requestId: string) {
    return data.value.contexts.find((context) => context.decision_request_id === requestId && context.status === 'Active')
  }

  return {
    mode, data, loading, loadError, ready, pendingCount, activeWorkflowCount, completedCount,
    load, retry, createRequest, setMode, findRequest, findContext, simulateReview, simulateFinalDecision, ingestEvidence, saveDemoMcdaRevision,
  }
})