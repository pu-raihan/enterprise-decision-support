<script setup lang="ts">
defineProps<{ message: string; retryable?: boolean }>()
const emit = defineEmits<{ retry: [] }>()
</script>

<template><div class="error-state" role="alert"><div class="error-mark">!</div><div><strong>Workspace data unavailable</strong><p>{{ message }}</p><button v-if="retryable" class="text-action" @click="emit('retry')">Try again</button></div></div></template>