<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, RouterLink } from 'vue-router'
import { ArrowLeft, CalendarClock, FileText, GitBranch, Info, ShieldAlert } from '@lucide/vue'
import ClayCard from '../components/ClayCard.vue'
import PageHeader from '../components/PageHeader.vue'
import StatusBadge from '../components/StatusBadge.vue'
import HumanReviewIndicator from '../components/HumanReviewIndicator.vue'
import EvidenceProvenanceBadge from '../components/EvidenceProvenanceBadge.vue'
import EmptyState from '../components/EmptyState.vue'
import { useWorkspaceStore } from '../stores/workspace'
import { categoryLabel, formatDateTime } from '../utils/format'

const route = useRoute()
const store = useWorkspaceStore()
const request = computed(() => store.findRequest(String(route.params.requestId ?? '')))
const context = computed(() => request.value ? store.findContext(request.value.id) : undefined)
const evidence = computed(() => store.data.evidence.filter((item) => item.decision_request_id === request.value?.id))
const risks = computed(() => store.data.risks.filter((item) => item.decision_request_id === request.value?.id))
const alternatives = computed(() => store.data.alternatives.filter((item) => item.decision_request_id === request.value?.id))
const alternativeEvidenceCount = (alternativeId: string) => [...new Set(store.data.alternativeEvaluations.find((item) => item.alternative_id === alternativeId)?.assessments.flatMap((assessment) => assessment.evidence.map((record) => record.evidence_id)) ?? [])].length
const workflows = computed(() => store.data.workflows.filter((item) => item.decision_request_id === request.value?.id))
const recommendations = computed(() => store.data.recommendations.filter((item) => item.decision_request_id === request.value?.id))
</script>

<template>
  <div v-if="request" class="page-stack">
    <RouterLink to="/decisions" class="back-link"><ArrowLeft :size="15" /> Back to requests</RouterLink>
    <PageHeader eyebrow="DECISION REQUEST" :title="request.title" :description="request.requested_decision_type"><template #actions><StatusBadge :status="request.status" /></template></PageHeader>
    <div class="demo-banner clay-panel compact"><span class="demo-banner-mark"><Info :size="15" /></span><span><strong>Demo record</strong> · Detail data is synthetic and is not fetched from a backend API.</span></div>
    <section class="request-detail-grid">
      <ClayCard title="Decision context" subtitle="Generic request and active context only"><div class="detail-facts"><div><small>Request ID</small><strong>{{ request.id }}</strong></div><div><small>Category</small><strong>{{ categoryLabel(request.category_id) }}</strong></div><div><small>Created by</small><strong>{{ request.created_by }}</strong></div><div><small>Created</small><strong>{{ formatDateTime(request.created_at_utc) }}</strong></div></div><div v-if="context" class="context-content"><h3>Objective</h3><p>{{ context.objective }}</p><h3>Scope</h3><p>{{ context.scope }}</p><h3>Constraints</h3><ul><li v-for="constraint in context.constraints" :key="constraint">{{ constraint }}</li></ul><h3>Assumption summary</h3><p>{{ context.assumption_summary ?? 'No assumptions supplied.' }}</p><div class="context-footer">Context version {{ context.version }} <StatusBadge :status="context.status" /></div></div><EmptyState v-else title="No context available" description="The backend aggregate has no active context." /></ClayCard>
      <ClayCard title="Workflow trace" subtitle="Workflow status does not itself reveal an in-memory checkpoint"><div v-if="workflows.length" class="workflow-trace"><div v-for="workflow in workflows" :key="workflow.id" class="workflow-trace-row"><span class="workflow-icon"><GitBranch :size="17" /></span><div><strong>{{ workflow.id }}</strong><small>Version {{ workflow.workflow_version }} · {{ workflow.current_stage ?? 'Stage not set' }}</small><span v-if="workflow.error_summary" class="form-error">{{ workflow.error_summary }}</span></div><StatusBadge :status="workflow.status" /><span>{{ formatDateTime(workflow.started_at_utc) }}</span></div></div><EmptyState v-else title="No workflow started" description="Starting a workflow requires an explicit backend operation." /><div class="caution-note"><CalendarClock :size="15" /><span>M3.5 checkpoints are process-local. They are not resumed or inspected by this browser.</span></div></ClayCard>
    </section>
    <section class="request-detail-grid three-up"><ClayCard title="Evidence" :subtitle="`${evidence.length} linked records`"><div v-for="record in evidence" :key="record.id" class="detail-list-row"><FileText :size="16" /><div><strong>{{ record.source_name }}</strong><span>{{ record.source_reference }}</span><EvidenceProvenanceBadge :type="record.evidence_type" :authorised="record.is_authorised" /></div></div><EmptyState v-if="!evidence.length" title="No evidence" description="No evidence is attached to this request." /></ClayCard><ClayCard title="Risk records" :subtitle="`${risks.length} linked concerns`"><div v-for="risk in risks" :key="risk.id" class="detail-list-row"><ShieldAlert :size="16" /><div><strong>{{ risk.title }}</strong><span>{{ risk.probability_state }} probability · {{ risk.impact_state }} impact</span><StatusBadge :status="risk.status" /></div></div><EmptyState v-if="!risks.length" title="No risks" description="No risk record is attached." /></ClayCard><ClayCard title="Alternatives" :subtitle="`${alternatives.length} supplied options`"><div v-for="alternative in alternatives" :key="alternative.id" class="detail-list-row"><span class="alternative-mini">{{ alternative.name.slice(0, 1) }}</span><div><strong>{{ alternative.name }}</strong><span>{{ alternative.source_type }} · {{ alternativeEvidenceCount(alternative.id) }} evaluation evidence refs</span><StatusBadge :status="alternative.status" /></div></div><EmptyState v-if="!alternatives.length" title="No alternatives" description="Alternatives are caller-supplied; this UI does not generate them." /></ClayCard></section>
    <ClayCard title="Recommendations" subtitle="Prepared output is not the final human decision"><div v-for="recommendation in recommendations" :key="recommendation.id" class="recommendation-mini"><strong>{{ recommendation.summary }}</strong><p>{{ recommendation.limitations ?? recommendation.rationale }}</p><StatusBadge :status="recommendation.status" /></div><EmptyState v-if="!recommendations.length" title="No recommendation" description="No recommendation is currently linked to this request." /></ClayCard>
    <div class="action-disclaimer"><HumanReviewIndicator text="Human judgment and authorization remain outside this frontend demo. No enterprise action is executed." /></div>
  </div>
  <div v-else class="page-stack"><RouterLink to="/decisions" class="back-link"><ArrowLeft :size="15" /> Back to requests</RouterLink><EmptyState title="Request not found" description="The request is unavailable in the selected data provider." /></div>
</template>
