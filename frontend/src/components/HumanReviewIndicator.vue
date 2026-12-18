<script setup lang="ts">
import { UserRoundCheck } from '@lucide/vue'
defineProps<{ text?: string }>()
</script>

<template><div class="human-review-indicator"><span class="review-icon"><UserRoundCheck :size="16" /></span><span>{{ text ?? 'Human review required' }}</span></div></template>