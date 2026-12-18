import { describe, expect, it } from 'vitest'
import { DemoProvider } from './demoProvider'
import { ConnectedProvider } from './liveProvider'
import { ApiUnavailableError } from './provider'

describe('data providers', () => {
  it('loads domain-shaped synthetic records in demo mode', async () => {
    const provider = new DemoProvider()
    const data = await provider.loadWorkspace()
    expect(provider.mode).toBe('demo')
    expect(data.requests.length).toBeGreaterThan(0)
    expect(data.evidence.some((record) => record.evidence_type === 'SyntheticData')).toBe(true)
    expect(data.risks.every((risk) => risk.risk_score === undefined)).toBe(true)
  })

  it('includes one synthetic execution record for each backend agent role', async () => {
    const data = await new DemoProvider().loadWorkspace()
    expect(data.agents.map((agent) => agent.agent_role)).toEqual([
      'EnterpriseContextInterpreter', 'EvidenceProcessor', 'RiskAnalyzer',
      'AlternativeAnalyzer', 'MCDAProposer', 'RecommendationAnalyzer',
    ])
    expect(data.agents.every((agent) => data.workflows.some((workflow) => workflow.id === agent.workflow_execution_id))).toBe(true)
  })

  it('uses UUID-shaped unique identifiers for seeded domain entities', async () => {
    const data = await new DemoProvider().loadWorkspace()
    const identifiers = [
      ...data.requests, ...data.contexts, ...data.evidence, ...data.risks, ...data.alternatives,
      ...data.workflows, ...data.agents, ...data.approvals, ...data.proposals, ...data.recommendations,
      ...data.finalDecisions, ...data.pendingReviews, ...data.activity,
    ].map((entity) => entity.id)
    expect(identifiers.every((id) => /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(id))).toBe(true)
    expect(new Set(identifiers).size).toBe(identifiers.length)
  })

  it('creates only browser-local demo requests with explicit generic context', async () => {
    const provider = new DemoProvider()
    const request = await provider.createRequest({
      title: 'Illustrative choice', category_id: 'investment_selection', requested_decision_type: 'Select an option',
      created_by: 'M Raihan', context: { objective: 'Choose', scope: 'Sample scope', constraints: ['None supplied'], assumption_summary: null },
    })
    expect(request.status).toBe('Draft')
    expect(request.category_id).toBe('investment_selection')
    expect(request.id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i)
    expect((await provider.loadWorkspace()).contexts.some((item) => item.decision_request_id === request.id)).toBe(true)
  })

  it('never falls back to demo when connected HTTP routes are unavailable', async () => {
    const provider = new ConnectedProvider()
    await expect(provider.loadWorkspace()).rejects.toBeInstanceOf(ApiUnavailableError)
    await expect(provider.createRequest({} as never)).rejects.toThrow('no HTTP API route')
    await expect(provider.retry()).rejects.toBeInstanceOf(ApiUnavailableError)
  })

  it('models explicit local file handling as unauthorized user-submitted demo evidence', async () => {
    const provider = new DemoProvider()
    const data = await provider.loadWorkspace()
    const requestId = data.requests[0]!.id
    const file = new File(['Local sample content'], 'sample.txt', { type: 'text/plain' })
    const evidence = await provider.ingestDemoEvidence(requestId, file)
    expect(evidence.evidence_type).toBe('UserAssumption')
    expect(evidence.source_type).toBe('user_submission')
    expect(evidence.is_authorised).toBe(false)
    expect(evidence.authorisation_reference).toBeNull()
    expect(evidence.user_assumption_provenance?.attributed_to).toBe('M Raihan')
    expect((await provider.loadWorkspace()).evidence[0]?.id).toBe(evidence.id)
  })

  it('rejects unsupported demo upload types and oversized files', async () => {
    const provider = new DemoProvider()
    const requestId = (await provider.loadWorkspace()).requests[0]!.id
    await expect(provider.ingestDemoEvidence(requestId, new File(['x'], 'sample.exe'))).rejects.toThrow('Supported demo file extensions')
    await expect(provider.ingestDemoEvidence(requestId, new File(['x'.repeat(1_048_577)], 'large.txt'))).rejects.toThrow('1 MiB')
  })

  it('does not echo malformed source content in browser upload errors', async () => {
    const provider = new DemoProvider()
    const requestId = (await provider.loadWorkspace()).requests[0]!.id
    await expect(provider.ingestDemoEvidence(requestId, new File(['{"private":"SENSITIVE-MARKER"'], 'malformed.json')))
      .rejects.toThrow('contents were not displayed or uploaded')
  })

  it('keeps MCDA revision previews separate from proposals and approved results', async () => {
    const provider = new DemoProvider()
    const data = await provider.loadWorkspace()
    const proposal = data.proposals[0]!
    const weights = Object.fromEntries(proposal.criteria.map((criterion) => [criterion.id, criterion.weight]))
    const scores = Object.fromEntries(proposal.alternative_scores.map((score) => [score.id, score.proposed_score ?? '']))
    const revision = await provider.saveDemoMcdaRevision(proposal.id, weights, scores, 'Reviewed in the synthetic demo.')
    const updated = await provider.loadWorkspace()
    expect(revision.demo_only).toBe(true)
    expect(updated.demoMcdaRevisions).toContainEqual(revision)
    expect(updated.proposals[0]).toEqual(proposal)
    expect(updated.approvedMcdas).toEqual([])
    expect(updated.results).toEqual([])
  })
})
