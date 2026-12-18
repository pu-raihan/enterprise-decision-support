import { describe, expect, it } from 'vitest'
import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import StatusBadge from './StatusBadge.vue'
import EvidenceProvenanceBadge from './EvidenceProvenanceBadge.vue'
import CreateRequestModal from './CreateRequestModal.vue'
import ErrorState from './ErrorState.vue'
import { router } from '../router'

describe('shared accessible components', () => {
  it('communicates semantic states with text as well as color', () => {
    const badge = mount(StatusBadge, { props: { status: 'WaitingApproval' } })
    expect(badge.text()).toContain('WaitingApproval')
    expect(badge.classes()).toContain('warning')
  })

  it('distinguishes a synthetic source from an authorized retrieved fact', () => {
    const fact = mount(EvidenceProvenanceBadge, { props: { type: 'RetrievedFact', authorised: true } })
    const synthetic = mount(EvidenceProvenanceBadge, { props: { type: 'SyntheticData', authorised: false } })
    expect(fact.text()).toContain('authorization asserted')
    expect(synthetic.text()).toContain('Synthetic data')
    expect(synthetic.classes()).toContain('synthetic')
  })

  it('validates required request/context inputs before emitting a submit event', async () => {
    const wrapper = mount(CreateRequestModal, { props: { open: true }, attachTo: document.body })
    await nextTick()
    await document.body.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    await nextTick()
    expect(document.body.textContent).toContain('Complete the required request and context fields')
    expect(wrapper.emitted('submit')).toBeUndefined()
    wrapper.unmount()
  })

  it('emits only the generic DecisionRequest and DecisionContext input shape', async () => {
    const wrapper = mount(CreateRequestModal, { props: { open: true }, attachTo: document.body })
    const fields = document.body.querySelectorAll('input')
    ;(fields[0] as HTMLInputElement).value = 'Regional decision'
    fields[0]!.dispatchEvent(new Event('input', { bubbles: true }))
    const select = document.body.querySelector('select')!
    ;(select as HTMLSelectElement).value = 'investment_selection'
    select.dispatchEvent(new Event('change', { bubbles: true }))
    ;(fields[1] as HTMLInputElement).value = 'Choose an option'
    fields[1]!.dispatchEvent(new Event('input', { bubbles: true }))
    ;(fields[2] as HTMLInputElement).value = 'Improve sustainable growth'
    fields[2]!.dispatchEvent(new Event('input', { bubbles: true }))
    ;(fields[3] as HTMLInputElement).value = 'Northern region'
    fields[3]!.dispatchEvent(new Event('input', { bubbles: true }))
    const constraints = document.body.querySelectorAll('textarea')[0]!
    ;(constraints as HTMLTextAreaElement).value = 'Budget cap'
    constraints.dispatchEvent(new Event('input', { bubbles: true }))
    await nextTick()
    await document.body.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    await nextTick()
    const submitted = wrapper.emitted('submit')?.[0]?.[0] as Record<string, unknown> | undefined
    expect(submitted?.category_id).toBe('investment_selection')
    expect(submitted).not.toHaveProperty('market_expansion_details')
    expect(submitted).toHaveProperty('context.constraints')
    wrapper.unmount()
  })

  it('renders retryable provider errors and emits a retry event', async () => {
    const wrapper = mount(ErrorState, { props: { message: 'No API routes are available.', retryable: true } })
    expect(wrapper.attributes('role')).toBe('alert')
    expect(wrapper.text()).toContain('No API routes are available')
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('retry')).toHaveLength(1)
  })

  it('registers all requested navigation paths without duplicating decisions', () => {
    const paths = router.getRoutes().map((route) => route.path)
    for (const path of ['/', '/decisions', '/evidence', '/risks', '/alternatives', '/mcda', '/recommendations', '/approvals', '/audit', '/settings']) {
      expect(paths).toContain(path)
    }
    expect(paths).toContain('/decisions/:requestId')
  })
})
