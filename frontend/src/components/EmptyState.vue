<script setup lang="ts">
import { Inbox } from '@lucide/vue'
withDefaults(defineProps<{ title: string; description: string }>(), {})
</script>

<template><div class="empty-state"><div class="empty-icon"><Inbox :size="21" /></div><strong>{{ title }}</strong><p>{{ description }}</p><slot /></div></template>