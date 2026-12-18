<script setup lang="ts">
import { computed } from 'vue'
import type { EvidenceType } from '../types/domain'
const props = defineProps<{ type: EvidenceType; authorised: boolean }>()
const label = computed(() => ({ RetrievedFact: 'Retrieved fact', SyntheticData: 'Synthetic data', UserAssumption: 'User assumption', CalculatedValue: 'Calculated value', GeneratedInterpretation: 'Generated interpretation' }[props.type]))
const tone = computed(() => props.type === 'RetrievedFact' && props.authorised ? 'success' : props.type === 'SyntheticData' ? 'synthetic' : props.type === 'UserAssumption' ? 'warning' : 'info')
</script>

<template><span class="provenance-badge" :class="tone"><i></i>{{ label }}<small v-if="type === 'RetrievedFact'">{{ authorised ? ' · authorization asserted' : ' · not authorized' }}</small><small v-else-if="!authorised"> · not authorized</small></span></template>