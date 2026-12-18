<script setup lang="ts">
import { computed } from 'vue'
import { Bar, Doughnut } from 'vue-chartjs'
import { ArcElement, BarElement, CategoryScale, Chart as ChartJS, Legend, LinearScale, Tooltip } from 'chart.js'
import { ArrowDownRight, ArrowRight, ArrowUpRight, Clock3, FileCheck2, GitBranch, ShieldCheck, Sparkles } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import ClayCard from '../components/ClayCard.vue'
import PageHeader from '../components/PageHeader.vue'
import StatusBadge from '../components/StatusBadge.vue'
import HumanReviewIndicator from '../components/HumanReviewIndicator.vue'
import { useWorkspaceStore } from '../stores/workspace'
import { formatDate, requestInitials } from '../utils/format'

ChartJS.register(ArcElement, BarElement, CategoryScale, LinearScale, Tooltip, Legend)
const store = useWorkspaceStore()
const requests = computed(() => store.data.requests.slice(0, 4))
const donutData = computed(() => ({
  labels: ['In review', 'Active', 'Completed'],
  datasets: [{ data: [store.pendingCount, store.data.requests.filter((item) => item.status === 'Active').length, store.completedCount], backgroundColor: ['#c5a35b', '#93a99a', '#b6c3cb'], borderWidth: 0, hoverOffset: 4 }],
}))
const donutOptions = { responsive: true, maintainAspectRatio: false, radius: '88%', cutout: '73%', plugins: { legend: { display: false }, tooltip: { backgroundColor: '#252a30', padding: 10, cornerRadius: 8 } } }
const categoryKeys = ['market_expansion', 'investment_selection', 'supplier_selection', 'operational_optimisation']
const barData = computed(() => ({ labels: ['Market', 'Investment', 'Supplier', 'Operations'], datasets: [{ label: 'Requests', data: categoryKeys.map((category) => store.data.requests.filter((item) => item.category_id === category).length), borderRadius: 7, backgroundColor: ['#93a99a', '#b6c3cb', '#c5a35b', '#c8cec7'], maxBarThickness: 27 }] }))
const barOptions = { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { backgroundColor: '#252a30', padding: 10, cornerRadius: 8 } }, scales: { x: { grid: { display: false }, border: { display: false }, ticks: { color: '#808783', font: { family: 'Inter', size: 10 } } }, y: { grid: { color: 'rgba(80, 90, 85, .08)' }, border: { display: false, dash: [4, 4] }, ticks: { color: '#808783', stepSize: 2, font: { family: 'Inter', size: 10 } } } } }
const recentActivity = computed(() => store.data.activity.slice(0, 4))
</script>

<template>
  <div class="page-stack">
    <PageHeader eyebrow="THURSDAY, DECEMBER 18, 2026" title="Good morning, team" description="A considered view of your decisions, reviews, and supporting evidence.">
      <template #actions><RouterLink to="/decisions/new" class="clay-button primary"><Sparkles :size="16" /> New decision</RouterLink></template>
    </PageHeader>

    <div class="demo-banner clay-panel"><span class="demo-banner-mark"><Sparkles :size="15" /></span><span><strong>Demonstration workspace</strong> · Every record shown here is synthetic. Actions stay in this browser session and are not persisted to a backend.</span><RouterLink to="/settings" class="banner-link">About demo <ArrowRight :size="14" /></RouterLink></div>

    <section class="metric-grid" aria-label="Workspace summary">
      <article class="metric-card clay-card"><div class="metric-top"><span>Total requests</span><span class="metric-icon sage"><FileCheck2 :size="17" /></span></div><strong class="metric-value">{{ store.data.requests.length }}</strong><div class="metric-foot"><span class="metric-trend positive"><ArrowUpRight :size="14" /> {{ store.data.requests.filter((item) => item.status === 'Active').length }} active</span><span>across all categories</span></div></article>
      <article class="metric-card clay-card"><div class="metric-top"><span>Active workflows</span><span class="metric-icon blue"><GitBranch :size="17" /></span></div><strong class="metric-value">{{ store.activeWorkflowCount }}</strong><div class="metric-foot"><span class="metric-trend neutral"><Clock3 :size="13" /> In progress</span><span>running or awaiting review</span></div></article>
      <article class="metric-card clay-card"><div class="metric-top"><span>Pending human reviews</span><span class="metric-icon amber"><ShieldCheck :size="17" /></span></div><strong class="metric-value">{{ store.pendingCount }}</strong><div class="metric-foot"><span class="metric-trend attention"><ArrowDownRight :size="14" /> Needs attention</span><RouterLink to="/approvals">Open queue <ArrowRight :size="12" /></RouterLink></div></article>
      <article class="metric-card clay-card"><div class="metric-top"><span>Final decisions</span><span class="metric-icon slate"><FileCheck2 :size="17" /></span></div><strong class="metric-value">{{ store.completedCount }}</strong><div class="metric-foot"><span class="metric-trend neutral">Explicitly recorded</span><span>no automated execution</span></div></article>
    </section>

    <section class="dashboard-grid">
      <ClayCard title="Decision portfolio" subtitle="Request count by registered decision category" class="activity-chart-card">
        <template #actions><span class="subtle-select">All requests <ArrowRight :size="13" /></span></template>
        <div class="chart-wrap bar-chart"><Bar :data="barData" :options="barOptions" aria-label="Decision requests by category" /></div>
      </ClayCard>
      <ClayCard title="Workflow overview" subtitle="Current request status">
        <div class="workflow-overview">
          <div class="donut-wrap"><Doughnut :data="donutData" :options="donutOptions" aria-label="Workflow status chart" /><div class="donut-center"><strong>{{ store.data.requests.length }}</strong><span>requests</span></div></div>
          <div class="legend-list"><div><i class="legend-dot amber-dot"></i><span>In review</span><strong>{{ store.pendingCount }}</strong></div><div><i class="legend-dot sage-dot"></i><span>Active</span><strong>{{ store.data.requests.filter((item) => item.status === 'Active').length }}</strong></div><div><i class="legend-dot blue-dot"></i><span>Completed</span><strong>{{ store.completedCount }}</strong></div></div>
        </div>
        <div class="review-callout"><HumanReviewIndicator text="Human review required · human judgment remains in control" /></div>
      </ClayCard>
    </section>

    <section class="dashboard-grid lower-grid">
      <ClayCard title="Recent decision requests" subtitle="A concise view of your latest work" class="requests-card">
        <template #actions><RouterLink to="/decisions" class="text-action">View all <ArrowRight :size="14" /></RouterLink></template>
        <div class="request-list">
          <RouterLink v-for="request in requests" :key="request.id" :to="`/decisions/${request.id}`" class="request-row">
            <div class="request-initials">{{ requestInitials(request.title) }}</div><div class="request-main"><strong>{{ request.title }}</strong><span>{{ request.id }} <i>·</i> {{ request.category_id.replaceAll('_', ' ') }}</span></div><StatusBadge :status="request.status" /><ArrowRight class="row-arrow" :size="15" />
          </RouterLink>
        </div>
      </ClayCard>
      <ClayCard title="Review queue" subtitle="Explicit decisions waiting for a person">
        <template #actions><RouterLink to="/approvals" class="text-action">Open queue <ArrowRight :size="14" /></RouterLink></template>
        <div class="review-list">
          <RouterLink v-for="review in store.data.pendingReviews.filter((item) => item.status === 'Pending').slice(0, 3)" :key="review.id" :to="'/approvals'" class="review-row">
            <span class="review-marker"><Clock3 :size="15" /></span><div><strong>{{ review.checkpoint.replaceAll(/([A-Z])/g, ' $1').trim() }}</strong><p>{{ store.findRequest(review.decision_request_id)?.title }}</p><small>{{ review.reason }}</small></div><ArrowRight :size="15" />
          </RouterLink>
        </div>
      </ClayCard>
    </section>

    <section class="dashboard-grid bottom-grid">
      <ClayCard title="Risk overview" subtitle="Evidence-linked concerns; no severity score inferred">
        <template #actions><RouterLink to="/risks" class="text-action">Explore risks <ArrowRight :size="14" /></RouterLink></template>
        <div class="risk-summary-list"><div v-for="risk in store.data.risks.slice(0, 3)" :key="risk.id" class="risk-summary-row"><span class="risk-dot"></span><div><strong>{{ risk.title }}</strong><span>{{ risk.category }} <i>·</i> {{ risk.evidence_ids?.length ?? 0 }} evidence reference(s)</span></div><StatusBadge :status="risk.status" /></div></div>
      </ClayCard>
      <ClayCard title="Recent activity" subtitle="Demo events from this workspace">
        <template #actions><RouterLink to="/audit" class="text-action">Audit view <ArrowRight :size="14" /></RouterLink></template>
        <div class="timeline-list"><div v-for="entry in recentActivity" :key="entry.id" class="timeline-entry"><span class="timeline-marker" :class="entry.kind"></span><div><strong>{{ entry.title }}</strong><span>{{ entry.detail }}</span></div><time>{{ formatDate(entry.timestamp) }}</time></div></div>
      </ClayCard>
    </section>
  </div>
</template>
