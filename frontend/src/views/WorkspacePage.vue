<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowRight, BadgeCheck, CalendarClock, ChevronDown, CircleAlert, FileUp, Filter, GitBranch, Info, Plus, Search, ShieldCheck, SlidersHorizontal, X } from '@lucide/vue'
import PageHeader from '../components/PageHeader.vue'
import ClayCard from '../components/ClayCard.vue'
import StatusBadge from '../components/StatusBadge.vue'
import EvidenceProvenanceBadge from '../components/EvidenceProvenanceBadge.vue'
import HumanReviewIndicator from '../components/HumanReviewIndicator.vue'
import EmptyState from '../components/EmptyState.vue'
import CreateRequestModal from '../components/CreateRequestModal.vue'
import { useWorkspaceStore } from '../stores/workspace'
import { categoryLabel, formatDate, formatDateTime, shortId } from '../utils/format'
import type { ApprovalRecord, EvidenceRecord, FinalHumanDecision, RiskRecord, StrategicAlternative } from '../types/domain'

const route = useRoute()
const router = useRouter()
const store = useWorkspaceStore()
const search = ref('')
const statusFilter = ref('All statuses')
const categoryFilter = ref('All categories')
const sortBy = ref<'newest' | 'oldest' | 'title'>('newest')
const evidenceTypeFilter = ref('All evidence types')
const riskStatusFilter = ref('All risk statuses')
const selected = ref<EvidenceRecord | RiskRecord | StrategicAlternative | ApprovalRecord | null>(null)
const showCreate = ref(route.name === 'new-decision')
const uploadFile = ref<File | null>(null)
const uploadRequest = ref('')
const uploadMessage = ref('')
const uploadError = ref('')
const uploadBusy = ref(false)
const modalError = ref('')
const decisionOutcome = ref<FinalHumanDecision['decision_outcome']>('Approved')
const decisionRationale = ref('')
const decisionRecommendationId = ref('')
const decisionMessage = ref('')
const editingProposalId = ref<string | null>(null)
const revisionWeights = reactive<Record<string, string>>({})
const revisionScores = reactive<Record<string, string>>({})
const revisionNote = ref('')
const revisionError = ref('')
const revisionSaved = ref('')
const current = computed(() => String(route.name ?? 'decisions'))
const page = computed(() => current.value)
const heading = computed(() => ({
  'new-decision': ['Create decision request', 'Define a generic decision request and its initial context.'],
  decisions: ['Decision requests', 'A structured register of human-governed decisions.'],
  evidence: ['Evidence library', 'Trace source, authorization, type, and integrity without conflating them.'],
  risks: ['Risk analysis', 'Evidence-linked concerns. No unsupported likelihood, impact, or severity scores.'],
  alternatives: ['Strategic alternatives', 'Compare supplied options; this system does not autonomously invent strategies.'],
  mcda: ['MCDA evaluation', 'Review the proposal and approved inputs. Ranking is displayed only when a backend result exists.'],
  recommendations: ['Recommendation review', 'Keep agent-prepared recommendations separate from final human decisions.'],
  approvals: ['Human review queue', 'Explicit checkpoints require a person. Navigation or incomplete submissions never imply approval.'],
  audit: ['Audit trail', 'Inspect the records available in this data provider; demo events are synthetic.'],
  settings: ['Workspace settings', 'Data mode, capability boundaries, and demonstration controls.'],
} as Record<string, string[]>)[page.value] ?? ['Workspace', 'Review decision information.'])
const searched = (value: string) => value.toLowerCase().includes(search.value.trim().toLowerCase())
const filteredRequests = computed(() => store.data.requests.filter((item) => {
  const matchesSearch = searched(`${item.title} ${item.id} ${item.requested_decision_type}`)
  const matchesStatus = statusFilter.value === 'All statuses' || item.status === statusFilter.value
  const matchesCategory = categoryFilter.value === 'All categories' || item.category_id === categoryFilter.value
  return matchesSearch && matchesStatus && matchesCategory
}).sort((left, right) => sortBy.value === 'title' ? left.title.localeCompare(right.title) : sortBy.value === 'oldest' ? left.created_at_utc.localeCompare(right.created_at_utc) : right.created_at_utc.localeCompare(left.created_at_utc)))
const filteredEvidence = computed(() => store.data.evidence.filter((item) => (evidenceTypeFilter.value === 'All evidence types' || item.evidence_type === evidenceTypeFilter.value) && searched(`${item.id} ${item.source_name} ${item.source_reference} ${item.evidence_type} ${item.decision_request_id}`)))
const filteredRisks = computed(() => store.data.risks.filter((item) => (riskStatusFilter.value === 'All risk statuses' || item.status === riskStatusFilter.value) && searched(`${item.id} ${item.title} ${item.category} ${item.description}`)))
const filteredAlternatives = computed(() => store.data.alternatives.filter((item) => searched(`${item.id} ${item.name} ${item.description} ${item.source_type}`)))
const alternativeEvaluationFor = (alternativeId: string) => store.data.alternativeEvaluations.find((item) => item.alternative_id === alternativeId)
const evaluationEvidenceIds = (alternativeId: string) => [...new Set(alternativeEvaluationFor(alternativeId)?.assessments.flatMap((assessment) => assessment.evidence.map((record) => record.evidence_id)) ?? [])]
const filteredReviews = computed(() => store.data.pendingReviews.filter((item) => item.status === 'Pending' && searched(`${item.checkpoint} ${item.reason} ${item.decision_request_id}`)))
const filteredApprovals = computed(() => store.data.approvals.filter((item) => searched(`${item.id} ${item.checkpoint} ${item.action} ${item.reviewer_id} ${item.target_entity_type}`)))
const filteredActivity = computed(() => store.data.activity.filter((item) => searched(`${item.title} ${item.detail} ${item.kind}`)))
const filteredRecommendations = computed(() => store.data.recommendations.filter((item) => searched(`${item.summary} ${item.rationale} ${item.id} ${item.status}`)))
const filteredProposals = computed(() => store.data.proposals.filter((item) => searched(`${item.id} ${item.decision_request_id} ${item.status}`)))
const pageSize = 6
const currentPage = ref(1)
const pages = computed(() => Math.max(1, Math.ceil(filteredRequests.value.length / pageSize)))
const pagedRequests = computed(() => filteredRequests.value.slice((currentPage.value - 1) * pageSize, currentPage.value * pageSize))
watch([search, statusFilter, categoryFilter], () => { currentPage.value = 1 })
watch(() => route.path, () => { selected.value = null; search.value = '' })
watch(() => route.name, (name) => { if (name === 'new-decision') showCreate.value = true })
watch(() => store.data.requests, (requests) => {
  if (!requests.some((request) => request.id === uploadRequest.value)) uploadRequest.value = requests[0]?.id ?? ''
}, { immediate: true })

function openUploadPicker(event: Event) {
  const target = event.target as HTMLInputElement
  uploadFile.value = target.files?.[0] ?? null
  uploadMessage.value = ''
  uploadError.value = ''
}

async function ingestDemoFile() {
  uploadError.value = ''
  uploadMessage.value = ''
  if (!uploadFile.value) { uploadError.value = 'Choose a local file first.'; return }
  uploadBusy.value = true
  try {
    const record = await store.ingestEvidence(uploadRequest.value, uploadFile.value)
    uploadMessage.value = `Added ${record.source_name} to demo data as an unauthorised UserAssumption. It was not uploaded or persisted.`
    uploadFile.value = null
  } catch (error) {
    uploadError.value = error instanceof Error ? error.message : 'Evidence ingestion is unavailable.'
  } finally { uploadBusy.value = false }
}

async function actOnReview(id: string, action: 'Approve' | 'Reject' | 'Defer') {
  const verb = action === 'Approve' ? 'approve' : action === 'Reject' ? 'reject' : 'defer'
  if (!window.confirm(`Confirm demo-only ${verb} response? This will not be sent to a backend.`)) return
  try { await store.simulateReview(id, action) } catch (error) { modalError.value = error instanceof Error ? error.message : 'Review action failed.' }
}

async function recordFinalDecision() {
  decisionMessage.value = ''
  modalError.value = ''
  if (!decisionRecommendationId.value || decisionRationale.value.trim().length < 8) {
    modalError.value = 'Select a recommendation and provide a rationale of at least 8 characters.'
    return
  }
  if (!window.confirm('Confirm this demo-only final decision record? This does not execute an enterprise action.')) return
  try {
    await store.simulateFinalDecision(decisionRecommendationId.value, decisionOutcome.value, decisionRationale.value)
    decisionMessage.value = 'Demo decision record added to this browser session. No backend was updated and no action was executed.'
    decisionRationale.value = ''
  } catch (error) { modalError.value = error instanceof Error ? error.message : 'Decision record could not be created.' }
}

function beginDemoRevision(proposalId: string) {
  const proposal = store.data.proposals.find((item) => item.id === proposalId)
  if (!proposal) return
  for (const key of Object.keys(revisionWeights)) delete revisionWeights[key]
  for (const key of Object.keys(revisionScores)) delete revisionScores[key]
  for (const criterion of proposal.criteria) revisionWeights[criterion.id] = criterion.weight
  for (const score of proposal.alternative_scores) revisionScores[score.id] = score.proposed_score ?? ''
  revisionNote.value = ''
  revisionError.value = ''
  revisionSaved.value = ''
  editingProposalId.value = proposalId
}

async function saveDemoRevision(proposalId: string) {
  revisionError.value = ''
  revisionSaved.value = ''
  const proposal = store.data.proposals.find((item) => item.id === proposalId)
  if (!proposal) return
  const weights = proposal.criteria.map((criterion) => Number(revisionWeights[criterion.id]))
  if (weights.some((weight) => !Number.isFinite(weight) || weight < 0 || weight > 1)) {
    revisionError.value = 'Each demo weight must be a finite value between 0 and 1.'
    return
  }
  if (Math.abs(weights.reduce((sum, weight) => sum + weight, 0) - 1) > 1e-9) {
    revisionError.value = 'The demo revision weights must sum to exactly 1.00.'
    return
  }
  for (const score of proposal.alternative_scores) {
    const value = revisionScores[score.id]?.trim() ?? ''
    if (!value) continue
    const numeric = Number(value)
    const criterion = proposal.criteria.find((item) => item.id === score.criterion_id)
    if (!Number.isFinite(numeric) || !criterion || numeric < Number(criterion.fixed_minimum) || numeric > Number(criterion.fixed_maximum)) {
      revisionError.value = 'A supplied demo score must be within its criterion fixed scale; leave unknown scores blank.'
      return
    }
  }
  if (!revisionNote.value.trim()) {
    revisionError.value = 'Add a reviewer note explaining these demo-only changes.'
    return
  }
  try {
    const saved = await store.saveDemoMcdaRevision(proposalId, { ...revisionWeights }, { ...revisionScores }, revisionNote.value)
    revisionSaved.value = `Local demo revision ${saved.id} saved. It is not a backend HumanMCDARevision and is not approved.`
    editingProposalId.value = null
  } catch (error) {
    revisionError.value = error instanceof Error ? error.message : 'Unable to save the demo revision.'
  }
}

function decisionRequestCreated(request: { id: string }) {
  showCreate.value = false
  router.push(`/decisions/${encodeURIComponent(request.id)}`)
}

function closeCreateRequest() {
  showCreate.value = false
  if (route.name === 'new-decision') void router.push('/decisions')
}
</script>

<template>
  <div class="page-stack">
    <PageHeader :eyebrow="page === 'settings' ? 'PREFERENCES' : 'DECISION WORKSPACE'" :title="heading[0]" :description="heading[1]">
      <template v-if="page === 'decisions'" #actions><button class="clay-button primary" @click="showCreate = true"><Plus :size="16" /> New request</button></template>
    </PageHeader>

    <div v-if="store.mode === 'demo'" class="demo-banner clay-panel compact"><span class="demo-banner-mark"><Info :size="15" /></span><span><strong>Demo dataset</strong> · Data and actions are synthetic and local to this session.</span></div>

    <template v-if="page === 'decisions' || page === 'new-decision'">
      <ClayCard v-if="page === 'decisions'" title="Request register" :subtitle="`${filteredRequests.length} requests · filter and search the demo dataset`">
        <div class="toolbar-row"><label class="search-field clay-input-wrap"><Search :size="16" /><input v-model="search" type="search" aria-label="Search requests" placeholder="Search by title, ID or objective" /></label><label class="select-field"><Filter :size="15" /><select v-model="statusFilter" aria-label="Filter by status"><option>All statuses</option><option>Draft</option><option>Active</option><option>WaitingApproval</option><option>Completed</option><option>Cancelled</option><option>Superseded</option></select><ChevronDown :size="14" /></label><label class="select-field"><SlidersHorizontal :size="15" /><select v-model="categoryFilter" aria-label="Filter by category"><option>All categories</option><option value="market_expansion">market_expansion</option><option value="investment_selection">investment_selection</option><option value="supplier_selection">supplier_selection</option><option value="operational_optimisation">operational_optimisation</option></select><ChevronDown :size="14" /></label><label class="select-field sort-field"><ArrowRight :size="14" /><select v-model="sortBy" aria-label="Sort requests"><option value="newest">Newest</option><option value="oldest">Oldest</option><option value="title">Title A–Z</option></select><ChevronDown :size="14" /></label></div>
        <div class="table-shell"><table class="data-table"><thead><tr><th>Decision request</th><th>Category</th><th>Status</th><th>Created</th><th><span class="sr-only">Open</span></th></tr></thead><tbody><tr v-for="request in pagedRequests" :key="request.id" class="clickable-row" @click="router.push(`/decisions/${request.id}`)"><td><div class="table-primary"><span class="request-initials">{{ request.title.split(' ').slice(0, 2).map((part) => part[0]).join('').toUpperCase() }}</span><span><strong>{{ request.title }}</strong><small>{{ request.id }} · {{ request.requested_decision_type }}</small></span></div></td><td><span class="category-text">{{ categoryLabel(request.category_id) }}</span></td><td><StatusBadge :status="request.status" /></td><td>{{ formatDate(request.created_at_utc) }}</td><td><ArrowRight :size="15" class="row-arrow" /></td></tr><tr v-if="pagedRequests.length === 0"><td colspan="5"><EmptyState title="No matching requests" description="Try another search or clear the current filters." /></td></tr></tbody></table></div>
        <div class="pagination"><span>Page {{ currentPage }} of {{ pages }}</span><div><button class="clay-button secondary small" :disabled="currentPage <= 1" @click="currentPage--">Previous</button><button class="clay-button secondary small" :disabled="currentPage >= pages" @click="currentPage++">Next</button></div></div>
      </ClayCard>
      <CreateRequestModal :open="showCreate" @close="closeCreateRequest" @submit="async (input) => { try { const result = await store.createRequest(input); decisionRequestCreated(result) } catch (error) { modalError = error instanceof Error ? error.message : 'Unable to create request.' } }" />
      <p v-if="modalError" class="form-error" role="alert">{{ modalError }}</p>
    </template>

  <ClayCard v-if="page === 'recommendations'" title="Record a final Pre-Prod decision" subtitle="Requires an existing demo recommendation and recommendation-review approval; Pre-Prod only"><div class="final-decision-form"><label>Recommendation<select v-model="decisionRecommendationId" class="clay-input"><option value="">Choose a recommendation</option><option v-for="recommendation in store.data.recommendations.filter((item) => item.status === 'ApprovedAsRecommendation' || item.recommendation_approval_id)" :key="recommendation.id" :value="recommendation.id">{{ recommendation.summary }}</option></select></label><label>Outcome<select v-model="decisionOutcome" class="clay-input"><option>Approved</option><option>ApprovedWithConditions</option><option>Deferred</option><option>Rejected</option><option>Escalated</option></select></label><label>Decision rationale<textarea v-model="decisionRationale" class="clay-input textarea" minlength="8" placeholder="Explain the explicit human decision" /></label><button class="clay-button primary" :disabled="store.mode !== 'demo'" @click="recordFinalDecision">Record Pre-Prod decision</button><p v-if="decisionMessage" class="inline-success" role="status">{{ decisionMessage }}</p><p v-if="modalError" class="form-error" role="alert">{{ modalError }}</p><p class="form-footnote">This only updates synthetic local state. No backend API or enterprise action is invoked.</p></div></ClayCard>

    <template v-if="page === 'evidence'">
      <section class="workspace-split">
        <ClayCard title="Evidence records" :subtitle="`${filteredEvidence.length} records · provenance retained as supplied`" class="grow-card">
          <div class="toolbar-row"><label class="search-field clay-input-wrap"><Search :size="16" /><input v-model="search" type="search" aria-label="Search evidence" placeholder="Search source, type, request or reference" /></label><label class="select-field"><Filter :size="15" /><select v-model="evidenceTypeFilter" aria-label="Filter evidence type"><option>All evidence types</option><option>RetrievedFact</option><option>SyntheticData</option><option>UserAssumption</option><option>CalculatedValue</option><option>GeneratedInterpretation</option></select><ChevronDown :size="14" /></label></div>
          <div class="evidence-grid">
            <button v-for="record in filteredEvidence" :key="record.id" class="evidence-card clay-card-inset" @click="selected = record">
              <div class="evidence-card-top"><EvidenceProvenanceBadge :type="record.evidence_type" :authorised="record.is_authorised" /><span class="tiny-status">{{ record.status }}</span></div>
              <strong>{{ record.source_name }}</strong><span class="evidence-source">{{ record.source_reference }}</span>
              <div class="evidence-card-meta"><span>{{ record.source_type }}</span><span>{{ formatDate(record.retrieved_at_utc || record.created_at_utc) }}</span></div>
              <small>Integrity: <b>format validated · not independently verified</b></small>
            </button>
            <EmptyState v-if="!filteredEvidence.length" title="No evidence records" description="Evidence appears here after an authorized source integration adds it to a request." />
          </div>
        </ClayCard>
        <ClayCard title="Local evidence · demo" subtitle="Read in this browser only; not the server-side local adapter">
          <div class="upload-intro"><span class="upload-icon"><FileUp :size="19" /></span><p>Supported formats: <b>.txt, .md, .json, .csv</b><br />The demo treats the chosen file as a user assumption: unauthorized and not persisted.</p></div>
          <label class="field-label">Decision request<select v-model="uploadRequest" class="clay-input"><option v-for="request in store.data.requests" :key="request.id" :value="request.id">{{ request.title }}</option></select></label>
          <label class="file-drop"><input type="file" accept=".txt,.md,.json,.csv,text/plain,text/markdown,application/json,text/csv" @change="openUploadPicker" /><span class="upload-icon"><FileUp :size="18" /></span><strong>{{ uploadFile?.name ?? 'Choose a local file' }}</strong><small>Max 1 MiB · stays in this browser session</small></label>
          <button class="clay-button primary full-button" :disabled="uploadBusy || store.mode !== 'demo'" @click="ingestDemoFile">{{ uploadBusy ? 'Reading…' : 'Simulate demo ingestion' }}</button>
          <p v-if="uploadMessage" class="inline-success" role="status">{{ uploadMessage }}</p><p v-if="uploadError" class="form-error" role="alert">{{ uploadError }}</p>
          <div class="caution-note"><ShieldCheck :size="16" /><span>A configured source does not establish authorization. No ERP, CRM, cloud, or regulatory connector is available.</span></div>
        </ClayCard>
      </section>
      <div v-if="selected && 'content_hash' in selected" class="detail-drawer-backdrop" @click.self="selected = null"><aside class="detail-drawer clay-panel"><button class="icon-button drawer-close" aria-label="Close evidence details" @click="selected = null"><X :size="18" /></button><p class="eyebrow">EVIDENCE DETAIL</p><h2>{{ selected.source_name }}</h2><EvidenceProvenanceBadge :type="selected.evidence_type" :authorised="selected.is_authorised" /><dl class="detail-list"><dt>Evidence ID</dt><dd>{{ selected.id }}</dd><dt>Source reference</dt><dd>{{ selected.source_reference }}</dd><dt>Owner</dt><dd>{{ selected.source_owner }}</dd><dt>Authorization reference</dt><dd>{{ selected.authorisation_reference ?? 'Not supplied' }}</dd><dt>Content hash</dt><dd class="hash-text">{{ selected.content_hash }}</dd><dt>Created</dt><dd>{{ formatDateTime(selected.created_at_utc) }}</dd><dt>Payload</dt><dd><pre>{{ JSON.stringify(selected.payload, null, 2) }}</pre></dd></dl></aside></div>
    </template>

    <template v-if="page === 'risks'">
      <div class="risk-caveat clay-panel"><CircleAlert :size="17" /><span>States and evidence limitations are shown as supplied. No numeric likelihood, impact or severity is inferred by this interface.</span></div>
      <ClayCard title="Risk and evidence concerns" :subtitle="`${filteredRisks.length} records · select a row for traceability`">
        <div class="toolbar-row"><label class="search-field clay-input-wrap"><Search :size="16" /><input v-model="search" type="search" aria-label="Search risks" placeholder="Search risk, category or evidence context" /></label><label class="select-field"><Filter :size="15" /><select v-model="riskStatusFilter" aria-label="Filter risk status"><option>All risk statuses</option><option>Identified</option><option>UnderReview</option><option>Assessed</option><option>Accepted</option><option>Mitigated</option><option>Closed</option><option>Superseded</option></select><ChevronDown :size="14" /></label></div>
        <div class="risk-list"><button v-for="risk in filteredRisks" :key="risk.id" class="risk-row" @click="selected = risk"><span class="risk-symbol"><CircleAlert :size="17" /></span><span class="risk-main"><strong>{{ risk.title }}</strong><small>{{ risk.description }}</small><span class="risk-meta">{{ risk.category }} <i>·</i> probability {{ risk.probability_state }} <i>·</i> impact {{ risk.impact_state }}</span></span><span class="risk-evidence">{{ risk.evidence_ids?.length ?? 0 }} evidence refs</span><StatusBadge :status="risk.status" /><ArrowRight :size="15" class="row-arrow" /></button><EmptyState v-if="!filteredRisks.length" title="No risk records found" description="Risk records are created from supplied evidence and analysis; no scores are invented here." /></div>
      </ClayCard>
      <div v-if="selected && 'category' in selected" class="detail-drawer-backdrop" @click.self="selected = null"><aside class="detail-drawer clay-panel"><button class="icon-button drawer-close" aria-label="Close risk details" @click="selected = null"><X :size="18" /></button><p class="eyebrow">RISK DETAIL</p><h2>{{ selected.title }}</h2><StatusBadge :status="selected.status" /><p class="drawer-description">{{ selected.description }}</p><div class="state-pair"><div><small>Probability</small><strong>{{ selected.probability_state }}{{ selected.probability_assessment ? ` · ${selected.probability_assessment}` : '' }}</strong></div><div><small>Impact</small><strong>{{ selected.impact_state }}{{ selected.impact_assessment ? ` · ${selected.impact_assessment}` : '' }}</strong></div></div><h3>Assessment basis</h3><p>{{ selected.assessment_basis }}</p><h3>Evidence references</h3><div v-for="id in selected.evidence_ids ?? []" :key="id" class="reference-row"><FileUp :size="15" />{{ id }}</div><HumanReviewIndicator text="Human assessment may be required" /></aside></div>
    </template>

    <template v-if="page === 'alternatives'">
      <div class="info-callout clay-panel"><Info :size="16" /><span><b>Capability boundary:</b> the alternative agent evaluates caller-supplied candidates. This workspace does not autonomously invent strategic options or verify feasibility.</span></div>
      <label class="search-field clay-input-wrap full-search"><Search :size="16" /><input v-model="search" type="search" aria-label="Search alternatives" placeholder="Search options, provenance or decision" /></label>
      <div class="alternative-grid"><article v-for="(alternative, index) in filteredAlternatives" :key="alternative.id" class="alternative-card clay-card"><div class="alternative-number">OPTION 0{{ index + 1 }}</div><div class="alternative-card-head"><h2>{{ alternative.name }}</h2><StatusBadge :status="alternative.status" /></div><p>{{ alternative.description }}</p><div class="alternative-meta"><div><small>Origin</small><strong>{{ alternative.source_type === 'HumanProposed' ? 'Human supplied' : alternative.source_type }}</strong></div><div><small>Provenance</small><strong>{{ alternative.source_execution_id ? `Agent execution ${shortId(alternative.source_execution_id)}` : 'No execution reference' }}</strong></div></div><div class="alternative-detail-block"><h3>Qualitative assessments</h3><template v-if="alternativeEvaluationFor(alternative.id)?.assessments.length"><div v-for="assessment in alternativeEvaluationFor(alternative.id)?.assessments" :key="assessment.aspect" class="assessment-detail"><strong>{{ assessment.aspect }} · {{ assessment.basis }}</strong><p>{{ assessment.assessment }}</p><small v-for="uncertainty in assessment.uncertainties" :key="uncertainty">{{ uncertainty }}</small></div></template><p v-else class="evaluation-empty">No assessments supplied.</p></div><div class="alternative-detail-block"><h3>Constraints · compliance is not inferred</h3><div v-for="constraint in alternativeEvaluationFor(alternative.id)?.constraints ?? []" :key="`${constraint.context_id}-${constraint.constraint}`" class="constraint-line"><span>{{ constraint.constraint }}</span><StatusBadge :status="constraint.compliance" /></div><p v-if="!alternativeEvaluationFor(alternative.id)?.constraints.length" class="evaluation-empty">No constraints supplied.</p></div><div class="alternative-detail-block"><h3>Uncertainties</h3><ul><li v-for="uncertainty in alternativeEvaluationFor(alternative.id)?.uncertainties ?? []" :key="uncertainty">{{ uncertainty }}</li><li v-if="!alternativeEvaluationFor(alternative.id)?.uncertainties.length">No evaluation uncertainties supplied.</li></ul></div><div class="evidence-chips"><span v-for="id in evaluationEvidenceIds(alternative.id)" :key="id"><FileUp :size="13" />{{ shortId(id) }}</span><span v-if="!evaluationEvidenceIds(alternative.id).length">No evidence references</span></div></article><EmptyState v-if="!filteredAlternatives.length" title="No alternatives found" description="Supplied alternatives will appear here. No autonomous generation is performed." /></div>
    </template>

    <template v-if="page === 'mcda'">
      <div class="mcda-gate clay-panel"><span class="gate-icon"><BadgeCheck :size="18" /></span><div><strong>Human approval is a required gate</strong><p>Proposal inputs are not approved until a valid snapshot and canonical approval binding are accepted by the backend.</p></div><StatusBadge :status="store.data.approvedMcdas.length ? 'Approved' : 'Awaiting approval'" /></div>
      <section v-for="proposal in filteredProposals" :key="proposal.id" class="page-stack compact-stack">
        <ClayCard title="Agent proposal" :subtitle="`${proposal.id} · ${proposal.calculation_method} · ${proposal.normalization_method}`"><template #actions><StatusBadge :status="proposal.status" /><button class="clay-button secondary small" @click="editingProposalId === proposal.id ? editingProposalId = null : beginDemoRevision(proposal.id)">{{ editingProposalId === proposal.id ? 'Close demo editor' : 'Prepare Pre-Prod revision' }}</button></template>
          <div class="proposal-summary"><div><small>Criteria</small><strong>{{ proposal.criteria.length }}</strong></div><div><small>Alternatives</small><strong>{{ new Set(proposal.alternative_scores.map((score) => score.alternative_id)).size }}</strong></div><div><small>Proposed weight total</small><strong class="tabular">{{ proposal.proposed_weight_sum ?? proposal.criteria.reduce((sum, item) => sum + Number(item.weight), 0).toFixed(2) }}</strong></div><div><small>Missing scores</small><strong class="missing-count">{{ proposal.alternative_scores.filter((score) => score.score_status === 'Missing').length }}</strong></div></div>
          <div class="table-shell inset-table"><table class="data-table mcda-table"><thead><tr><th>Criterion</th><th>Direction</th><th>Weight</th><th>Scale</th><th>Alternative</th><th>Proposed score</th><th>Evidence</th></tr></thead><tbody><tr v-for="criterion in proposal.criteria" :key="criterion.id"><td><strong>{{ criterion.name }}</strong><small>{{ criterion.description }}</small></td><td>{{ criterion.direction }}</td><td class="tabular">{{ criterion.weight }}</td><td>{{ criterion.fixed_minimum }}–{{ criterion.fixed_maximum }} · {{ criterion.scale }}</td><td colspan="3"><div v-for="score in proposal.alternative_scores.filter((item) => item.criterion_id === criterion.id)" :key="score.id" class="score-line"><span>{{ store.data.alternatives.find((item) => item.id === score.alternative_id)?.name ?? score.alternative_id }}</span><span :class="score.score_status === 'Missing' ? 'score-missing' : 'tabular'">{{ score.proposed_score ?? 'Missing' }}</span><span>{{ score.evidence_ids?.length ?? 0 }} refs</span></div></td></tr></tbody></table></div>
          <div class="mcda-footnote"><Info :size="15" /> Missing values remain missing. The browser does not calculate rankings or redistribute criterion weights.</div>
        </ClayCard>
        <ClayCard v-if="editingProposalId === proposal.id" title="Human revision preview · Pre-Prod only" subtitle="Changes are kept separately from the proposed inputs. No HumanMCDARevision is submitted to the backend.">
          <div class="revision-grid"><label v-for="criterion in proposal.criteria" :key="criterion.id" class="revision-field">{{ criterion.name }} · weight<input v-model="revisionWeights[criterion.id]" class="clay-input tabular" inputmode="decimal" aria-label="Revised criterion weight" /></label></div>
          <div class="table-shell inset-table revision-score-table"><table class="data-table"><thead><tr><th>Alternative</th><th>Criterion</th><th>Proposed</th><th>Human revision</th></tr></thead><tbody><tr v-for="score in proposal.alternative_scores" :key="score.id"><td>{{ store.data.alternatives.find((item) => item.id === score.alternative_id)?.name ?? score.alternative_id }}</td><td>{{ proposal.criteria.find((item) => item.id === score.criterion_id)?.name ?? score.criterion_id }}</td><td>{{ score.proposed_score ?? 'Missing' }}</td><td><input v-model="revisionScores[score.id]" class="clay-input revision-score-input" inputmode="decimal" :aria-label="`Revision score for ${store.data.alternatives.find((item) => item.id === score.alternative_id)?.name ?? score.alternative_id}`" placeholder="Leave blank if unknown" /></td></tr></tbody></table></div>
          <label class="revision-note">Reviewer note<textarea v-model="revisionNote" class="clay-input textarea" placeholder="Explain the demo-only edits" /></label>
          <p v-if="revisionError" class="form-error" role="alert">{{ revisionError }}</p>
          <p v-if="revisionSaved" class="inline-success" role="status">{{ revisionSaved }}</p>
          <div class="revision-actions"><button class="clay-button secondary" @click="editingProposalId = null">Cancel</button><button class="clay-button primary" @click="saveDemoRevision(proposal.id)">Save Pre-Prod revision</button></div>
        </ClayCard>
      </section>
      <ClayCard title="Human revisions" subtitle="Local edits are labeled demo-only and never treated as approved snapshots."><div v-if="store.data.demoMcdaRevisions.length" class="revision-history"><article v-for="revision in store.data.demoMcdaRevisions" :key="revision.id" class="revision-history-row"><StatusBadge status="Demo revision" /><strong>{{ revision.proposal_id }}</strong><span>{{ revision.note }}</span><small>{{ revision.reviewer_label }} · {{ formatDateTime(revision.created_at_utc) }} · not approved</small></article></div><EmptyState v-else title="No revision previews" description="Use Prepare Pre-Prod revision to inspect how reviewer edits would be captured. Saving does not create an approved MCDA snapshot." /></ClayCard>
      <p v-if="revisionSaved" class="inline-success" role="status">{{ revisionSaved }}</p>
      <ClayCard title="Approved snapshots and deterministic results" subtitle="Only backend-calculated results from approved snapshots belong here."><div v-if="store.data.approvedMcdas.length && store.data.results.length" class="results-list"><div v-for="result in store.data.results" :key="result.id" class="result-block"><div class="result-heading"><div><strong>{{ store.data.approvedMcdas.find((item) => item.id === result.approved_mcda_id)?.id ?? result.approved_mcda_id }}</strong><small>Input hash · {{ shortId(result.input_hash) }}</small></div><StatusBadge :status="result.ranking_status" /></div><div v-for="rank in result.alternative_ranking" :key="rank.alternative_id" class="result-row"><strong>{{ rank.rank ?? '—' }}</strong><span>{{ store.data.alternatives.find((item) => item.id === rank.alternative_id)?.name ?? rank.alternative_id }}</span><b>{{ rank.weighted_score ?? 'No score' }}</b><StatusBadge :status="rank.status" /></div></div></div><EmptyState v-else title="No approved calculation result" description="No result is calculated in the browser. Results appear only when provided by a backend calculation from a canonically bound approved snapshot." /></ClayCard>
    </template>

    <template v-if="page === 'recommendations'">
      <div class="info-callout clay-panel"><BadgeCheck :size="16" /><span>A recommendation is an agent-prepared output. Review approval and final human decision are separate records.</span></div>
      <div class="page-stack compact-stack"><article v-for="recommendation in filteredRecommendations" :key="recommendation.id" class="recommendation-card clay-card"><div class="recommendation-top"><div><p class="eyebrow">{{ recommendation.id }} · {{ store.findRequest(recommendation.decision_request_id)?.title }}</p><h2>{{ recommendation.summary }}</h2></div><StatusBadge :status="recommendation.status" /></div><div class="recommendation-body"><div><h3>Rationale</h3><p>{{ recommendation.rationale }}</p></div><div><h3>Supporting references</h3><div class="reference-pills"><span v-for="id in recommendation.evidence_ids ?? []" :key="id"><FileUp :size="13" />{{ id }}</span><span v-for="id in recommendation.risk_ids ?? []" :key="id"><CircleAlert :size="13" />{{ id }}</span></div></div></div><div class="limitations-note"><Info :size="15" /><span>{{ recommendation.limitations ?? 'No limitations supplied.' }}</span></div><div class="review-separation"><span>Recommendation review</span><ArrowRight :size="14" /><span>Final human decision</span><StatusBadge :status="store.data.finalDecisions.some((item) => item.recommendation_id === recommendation.id) ? 'Final decision recorded' : 'Separate step'" /></div></article><EmptyState v-if="!filteredRecommendations.length" title="No recommendations" description="Recommendations are not fabricated when no backend output is available." /></div>
      <ClayCard title="Final human decisions" subtitle="Recorded separately and never initiated by an agent"><div v-if="store.data.finalDecisions.length" class="decision-list"><div v-for="decision in store.data.finalDecisions" :key="decision.id" class="decision-row"><BadgeCheck :size="17" /><div><strong>{{ decision.decision_outcome }}</strong><span>{{ decision.rationale }}</span><small>{{ decision.reviewer_id }} · {{ formatDateTime(decision.decided_at_utc) }}</small></div><StatusBadge :status="decision.status" /></div></div><EmptyState v-else title="No final decision records" description="The backend API does not expose final-decision recording to this frontend." /></ClayCard>
    </template>

    <template v-if="page === 'approvals'">
      <div class="risk-caveat clay-panel"><ShieldCheck :size="17" /><span>Checkpoint responses are not authenticated in this prototype. Demo actions are session-local and never represent a persisted human approval.</span></div>
      <label class="search-field clay-input-wrap full-search"><Search :size="16" /><input v-model="search" type="search" aria-label="Search checkpoints" placeholder="Search request or checkpoint" /></label>
      <section class="review-queue"><article v-for="review in filteredReviews" :key="review.id" class="review-card clay-card"><div class="review-card-top"><span class="checkpoint-mark"><CalendarClock :size="18" /></span><div class="review-title"><p class="eyebrow">{{ review.checkpoint.replaceAll(/([A-Z])/g, ' $1').trim() }} · {{ review.workflow_execution_id }}</p><h2>{{ store.findRequest(review.decision_request_id)?.title ?? review.decision_request_id }}</h2></div><StatusBadge status="Pending" /></div><p class="review-reason">{{ review.reason }}</p><div class="review-context"><span>Decision request <strong>{{ review.decision_request_id }}</strong></span><span>Workflow <strong>{{ review.workflow_execution_id }}</strong></span></div><div class="review-card-footer"><HumanReviewIndicator text="Explicit response required" /><div class="review-actions"><template v-if="review.checkpoint === 'MCDAApproval'"><button class="clay-button secondary small" @click="actOnReview(review.id, 'Defer')">Defer</button><button class="clay-button danger-outline small" @click="actOnReview(review.id, 'Reject')">Reject</button><span class="approval-unavailable" title="Requires a valid revision, approved snapshot, and canonical binding">Approval unavailable · snapshot required</span></template><template v-else-if="review.checkpoint === 'FinalRecommendationReview'"><button class="clay-button secondary small" @click="actOnReview(review.id, 'Defer')">Defer</button><button class="clay-button danger-outline small" @click="actOnReview(review.id, 'Reject')">Reject</button><button class="clay-button primary small" @click="actOnReview(review.id, 'Approve')">Pre-Prod approve</button></template><template v-else><button class="clay-button danger-outline small" @click="actOnReview(review.id, 'Reject')">Reject</button><button class="clay-button primary small" @click="actOnReview(review.id, 'Approve')">Pre-Prod approve</button></template></div></div><p class="demo-action-disclaimer">Demo controls update local sample state only; no checkpoint response or approval reaches the backend.</p></article><EmptyState v-if="!filteredReviews.length" title="No pending review checkpoints" description="This view reflects only checkpoints included in the currently selected provider data." /></section>
      <ClayCard title="Recorded approval records" subtitle="Demo records are clearly identified and are not authenticated">
        <div class="table-shell"><table class="data-table"><thead><tr><th>Checkpoint</th><th>Action</th><th>Reviewer</th><th>Target</th><th>Timestamp</th><th>Status</th></tr></thead><tbody><tr v-for="approval in filteredApprovals" :key="approval.id"><td>{{ approval.checkpoint }}</td><td><StatusBadge :status="approval.action" /></td><td>{{ approval.reviewer_id }}</td><td>{{ approval.target_entity_type }} · {{ shortId(approval.target_entity_id) }}</td><td>{{ formatDateTime(approval.timestamp_utc) }}</td><td><StatusBadge :status="approval.status" /></td></tr></tbody></table></div>
      </ClayCard>
    </template>

    <template v-if="page === 'audit'">
      <div class="risk-caveat clay-panel"><Info :size="16" /><span>The backend currently has no HTTP audit-event feed. This list is synthetic demo activity, not a durable audit record. Tool-call payloads are not available.</span></div>
      <ClayCard title="Available activity" subtitle="Demo timeline · read-only presentation"><label class="search-field clay-input-wrap full-search"><Search :size="16" /><input v-model="search" type="search" aria-label="Search activity" placeholder="Search event or record" /></label><div class="audit-timeline"><div v-for="entry in filteredActivity" :key="entry.id" class="audit-entry"><span class="audit-node" :class="entry.kind"><span></span></span><div class="audit-entry-content"><div class="audit-entry-top"><strong>{{ entry.title }}</strong><time>{{ formatDateTime(entry.timestamp) }}</time></div><p>{{ entry.detail }}</p><small>{{ entry.kind }} · demo data · not independently verified</small></div></div><EmptyState v-if="!filteredActivity.length" title="No matching activity" description="No records are available in this view." /></div></ClayCard>
      <ClayCard title="Workflow executions" subtitle="WorkflowExecution records available from the selected provider"><div class="table-shell"><table class="data-table"><thead><tr><th>Workflow</th><th>Decision request</th><th>Version</th><th>Stage</th><th>Status</th><th>Started</th></tr></thead><tbody><tr v-for="workflow in store.data.workflows" :key="workflow.id"><td class="hash-text">{{ shortId(workflow.id) }}</td><td>{{ store.findRequest(workflow.decision_request_id)?.title ?? shortId(workflow.decision_request_id) }}</td><td>{{ workflow.workflow_version }}</td><td>{{ workflow.current_stage ?? 'Not set' }}</td><td><StatusBadge :status="workflow.status" /></td><td>{{ formatDateTime(workflow.started_at_utc) }}</td></tr></tbody></table></div><EmptyState v-if="!store.data.workflows.length" title="No workflow execution records" description="No workflow records were returned by the selected provider." /></ClayCard>
      <section class="request-detail-grid"><ClayCard title="Agent execution records" :subtitle="`${store.data.agents.length} available records`"><div v-for="agent in store.data.agents" :key="agent.id" class="detail-list-row"><GitBranch :size="15" /><div><strong>{{ agent.agent_role }}</strong><span>{{ agent.task_scope }} · {{ agent.workflow_execution_id }}</span><StatusBadge :status="agent.status" /><small>{{ formatDateTime(agent.started_at_utc) }}{{ agent.output_summary ? ` · ${agent.output_summary}` : '' }}</small></div></div><EmptyState v-if="!store.data.agents.length" title="No agent execution records" description="The backend currently does not return agent traces through HTTP." /></ClayCard><ClayCard title="Tool-call events" :subtitle="`${store.data.toolCalls.length} available records`"><div v-for="tool in store.data.toolCalls" :key="tool.id" class="detail-list-row"><FileUp :size="15" /><div><strong>{{ tool.tool_name }} · {{ tool.tool_version }}</strong><span>{{ tool.status }} · {{ shortId(tool.input_hash) }}</span><small>{{ formatDateTime(tool.started_at_utc) }} · {{ tool.output_reference ?? 'No output reference' }}</small></div></div><EmptyState v-if="!store.data.toolCalls.length" title="No tool-call events" description="No tool-call records are available in the selected provider." /></ClayCard></section>
      <ClayCard title="Audit data availability" subtitle="What this prototype can and cannot display"><div class="availability-grid"><div><StatusBadge status="Available in aggregate" /><strong>Approvals & final decisions</strong><p>Records exposed by the selected provider.</p></div><div><StatusBadge status="Incomplete" /><strong>Agent execution trace</strong><p>Execution outputs are not fully recorded as durable events.</p></div><div><StatusBadge status="Not persisted" /><strong>Graph checkpoints</strong><p>M3.5 checkpoints remain in process memory.</p></div><div><StatusBadge status="No API" /><strong>Tool-call events</strong><p>No HTTP endpoint or event feed is implemented.</p></div></div></ClayCard>
    </template>

    <template v-if="page === 'settings'"><section class="settings-grid"><ClayCard title="Data provider" subtitle="Choose explicitly; API failures never fall back to demo data"><div class="provider-choice"><label class="provider-option" :class="{ selected: store.mode === 'demo' }"><input type="radio" name="mode" value="demo" :checked="store.mode === 'demo'" @change="store.setMode('demo'); store.load()" /><span><strong>Demo workspace</strong><small>Synthetic data, local in-memory changes, no backend connection.</small></span><StatusBadge status="Available" /></label><label class="provider-option" :class="{ selected: store.mode === 'connected' }"><input type="radio" name="mode" value="connected" :checked="store.mode === 'connected'" @change="store.setMode('connected'); store.load().catch(() => undefined)" /><span><strong>Connected API</strong><small>Backend HTTP API is not implemented. Selecting this mode shows an explicit error and clears demo data.</small></span><StatusBadge status="Unavailable" /></label></div></ClayCard><ClayCard title="Governance boundaries" subtitle="The interface reflects current backend capabilities"><ul class="settings-list"><li>No authentication or reviewer identity verification.</li><li>Workflow checkpoints use in-process memory.</li><li>MCDA calculations are backend-only; none are run in this browser.</li><li>Evidence sources are not automatically considered authorized.</li><li>No enterprise action is triggered by a final decision record.</li><li>Only the backend-configured local adapter reads permitted server-side files.</li></ul></ClayCard><ClayCard title="Local evidence ingestion" subtitle="Demo browser picker is not the server-side adapter"><p class="settings-copy">Backend ingestion requires configured adapters and explicit item references under a permitted server-side root. This browser cannot access server paths and no upload endpoint exists.</p><div class="supported-format-row"><span>.txt</span><span>.md</span><span>.json</span><span>.csv</span></div></ClayCard></section></template>
  </div>
</template>
