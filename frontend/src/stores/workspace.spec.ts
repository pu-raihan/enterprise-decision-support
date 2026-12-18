import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useWorkspaceStore } from './workspace'

describe('workspace store', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('loads the selected demo provider and derives dashboard metrics', async () => {
    const store = useWorkspaceStore()
    await store.load()
    expect(store.mode).toBe('demo')
    expect(store.ready).toBe(true)
    expect(store.activeWorkflowCount).toBeGreaterThan(0)
    expect(store.pendingCount).toBe(2)
    expect(store.completedCount).toBe(1)
  })

  it('sets an error in connected mode without preserving demo records', async () => {
    const store = useWorkspaceStore()
    await store.load()
    store.setMode('connected')
    expect(store.data.requests).toHaveLength(0)
    await expect(store.load()).rejects.toThrow('backend does not expose an HTTP API')
    expect(store.ready).toBe(false)
    expect(store.loadError).toContain('Demo data was not used as a fallback')
    expect(store.data.requests).toHaveLength(0)
  })

  it('supports retrying demo data after switching providers explicitly', async () => {
    const store = useWorkspaceStore()
    store.setMode('connected')
    await expect(store.load()).rejects.toThrow()
    store.setMode('demo')
    await store.retry()
    expect(store.ready).toBe(true)
    expect(store.data.requests.length).toBeGreaterThan(0)
  })

  it('surfaces provider errors and never reports a failed demo action as persisted', async () => {
    const store = useWorkspaceStore()
    await store.load()
    await expect(store.simulateFinalDecision('unknown', 'Approved', 'A reason longer than eight chars')).rejects.toThrow('Recommendation was not found')
    expect(store.data.finalDecisions).toHaveLength(1)
  })
})
