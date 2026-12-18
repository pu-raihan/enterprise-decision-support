import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import App from './App.vue'
import { appRoutes } from './router'
import { demoWorkspace } from './demo/data'

vi.mock('vue-chartjs', async () => {
  const { defineComponent, h } = await import('vue')
  const chart = (name: string) => defineComponent({ name, setup: () => () => h('div', { 'data-chart': name, 'aria-hidden': 'true' }) })
  return { Bar: chart('Bar'), Doughnut: chart('Doughnut') }
})

async function open(path: string) {
  const router = createRouter({ history: createMemoryHistory(), routes: appRoutes })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(App, { attachTo: document.body, global: { plugins: [createPinia(), router] } })
  await flushPromises()
  return wrapper
}

describe('decision support user journeys', () => {
  beforeEach(() => {
    vi.stubEnv('VITE_DATA_MODE', 'demo')
    vi.stubGlobal('confirm', vi.fn(() => true))
  })

  it('opens the overview with explicitly synthetic records and request summaries', async () => {
    const wrapper = await open('/')
    expect(wrapper.text()).toContain('Good morning, team')
    expect(wrapper.text()).toContain('Demonstration workspace')
    expect(wrapper.text()).toContain('Northstar market entry assessment')
    expect(wrapper.text()).toContain('Human review required')
    wrapper.unmount()
  })

  it('navigates through persistent workspace destinations', async () => {
    const wrapper = await open('/')
    await wrapper.get('a[href="/evidence"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Evidence library')
    await wrapper.get('a[href="/risks"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Risk analysis')
    await wrapper.get('a[href="/mcda"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Human approval is a required gate')
    expect(wrapper.text()).toContain('Missing values remain missing')
    expect(wrapper.text()).toContain('No approved calculation result')
    expect(wrapper.text()).toContain('Prepare Pre-Prod revision')
    wrapper.unmount()
  })

  it('shows a request detail with linked context and evidence provenance', async () => {
    const wrapper = await open(`/decisions/${demoWorkspace.requests[0]!.id}`)
    expect(wrapper.text()).toContain('Evaluate a potential Nordic market entry')
    expect(wrapper.text()).toContain('Regional market scan')
    expect(wrapper.text()).toContain('Synthetic data')
    expect(wrapper.text()).toContain('not authorized')
    expect(wrapper.text()).toContain('No enterprise action is')
    wrapper.unmount()
  })

  it('renders agent execution icons on the audit trail', async () => {
    const warn = vi.spyOn(console, 'warn')
    try {
      const wrapper = await open('/audit')
      expect(wrapper.text()).toContain('Agent execution records')
      expect(wrapper.text()).toContain('6 available records')
      for (const role of ['EnterpriseContextInterpreter', 'EvidenceProcessor', 'RiskAnalyzer', 'AlternativeAnalyzer', 'MCDAProposer', 'RecommendationAnalyzer']) {
        expect(wrapper.text()).toContain(role)
      }
      expect(wrapper.find('svg.lucide-git-branch').exists()).toBe(true)
      expect(warn.mock.calls.some((args) => args.some((arg) => String(arg).includes('Failed to resolve component: GitBranch')))).toBe(false)
      wrapper.unmount()
    } finally {
      warn.mockRestore()
    }
  })

  it('shows review and recommendation workspaces as separate from final decision', async () => {
    const wrapper = await open('/approvals')
    expect(wrapper.text()).toContain('Checkpoint responses are not authenticated')
    expect(wrapper.text()).toContain('MCDAApproval')
    expect(wrapper.text()).toContain('Approval unavailable · snapshot required')
    wrapper.unmount()
    const recommendationWrapper = await open('/recommendations')
    expect(recommendationWrapper.text()).toContain('agent-prepared output')
    expect(recommendationWrapper.text()).toContain('Record a final Pre-Prod decision')
    recommendationWrapper.unmount()
  })

  it('lets a demo reviewer edit proposal inputs without creating an approval or result', async () => {
    const wrapper = await open('/mcda')
    const store = (await import('./stores/workspace')).useWorkspaceStore()
    const original = JSON.parse(JSON.stringify(store.data.proposals[0]))
    await wrapper.get('.card-actions .clay-button.secondary').trigger('click')
    expect(wrapper.text()).toContain('Human revision preview · Pre-Prod only')
    const weights = wrapper.findAll('input[aria-label="Revised criterion weight"]')
    expect(weights).toHaveLength(2)
    await weights[0]!.setValue('0.50')
    await weights[1]!.setValue('0.50')
    const note = wrapper.find('.revision-note textarea')
    await note.setValue('Demo review; rebalanced weights for illustration.')
    await wrapper.get('.revision-actions .clay-button.primary').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Local demo revision')
    expect(store.data.proposals[0]).toEqual(original)
    expect(store.data.approvedMcdas).toEqual([])
    expect(store.data.results).toEqual([])
    wrapper.unmount()
  })

  it('surfaces connected API unavailability and never presents demo fallback', async () => {
    const wrapper = await open('/settings')
    const connected = wrapper.find('input[value="connected"]')
    await connected.setValue(true)
    await flushPromises()
    expect(wrapper.text()).toContain('Workspace data unavailable')
    expect(wrapper.text()).toContain('Demo data was not used as a fallback')
    expect(wrapper.text()).not.toContain('Northstar market entry assessment')
    wrapper.unmount()
  })

  it('opens the create request form and keeps market expansion out of the generic request shape', async () => {
    const wrapper = await open('/decisions')
    await wrapper.get('button.clay-button.primary').trigger('click')
    expect(document.body.textContent).toContain('Create decision request')
    expect(document.body.textContent).toContain('Market expansion')
    expect(document.body.textContent).not.toContain('market expansion revenue projection')
    wrapper.unmount()
  })

  it('adds a demo request without claiming backend persistence', async () => {
    const wrapper = await open('/decisions/new')
    expect(document.body.textContent).toContain('Create decision request')
    const formRoot = document.body.querySelector('.clay-modal')!
    const fields = formRoot.querySelectorAll('input')
    ;(fields[0] as HTMLInputElement).value = 'Test strategy request'
    fields[0]!.dispatchEvent(new Event('input', { bubbles: true }))
    ;(fields[1] as HTMLInputElement).value = 'Assess options'
    fields[1]!.dispatchEvent(new Event('input', { bubbles: true }))
    ;(fields[2] as HTMLInputElement).value = 'Improve resilience'
    fields[2]!.dispatchEvent(new Event('input', { bubbles: true }))
    ;(fields[3] as HTMLInputElement).value = 'Regional operations'
    fields[3]!.dispatchEvent(new Event('input', { bubbles: true }))
    const textarea = formRoot.querySelector('textarea')!
    ;(textarea as HTMLTextAreaElement).value = 'No unsupported data'
    textarea.dispatchEvent(new Event('input', { bubbles: true }))
    await flushPromises()
    formRoot.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    await flushPromises()
    expect(document.body.textContent).toContain('Test strategy request')
    expect(document.body.textContent).toContain('data is synthetic and is not fetched from a backend API')
    wrapper.unmount()
  })
})
