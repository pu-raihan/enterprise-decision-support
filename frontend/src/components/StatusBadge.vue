<script setup lang="ts">
import { computed } from 'vue'
const props = defineProps<{ status: string }>()
const tone = computed(() => {
  const value = props.status.toLowerCase()
  if (['approved', 'approvedasrecommendation', 'completed', 'accepted', 'mitigated', 'final', 'current', 'calculated'].includes(value)) return 'success'
  if (['waitingapproval', 'underreview', 'awaitingreview', 'identified', 'pending', 'proposed', 'draft', 'deferred'].includes(value)) return 'warning'
  if (['failed', 'rejected', 'invalidated', 'cancelled', 'stopped'].includes(value)) return 'danger'
  if (['superseded', 'closed'].includes(value)) return 'muted'
  return 'info'
})
</script>

<template><span class="status-badge" :class="tone"><i></i>{{ status }}</span></template>