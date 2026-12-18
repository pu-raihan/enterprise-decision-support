<script setup lang="ts">
withDefaults(defineProps<{ title?: string; subtitle?: string; inset?: boolean; flush?: boolean }>(), { inset: false, flush: false })
</script>

<template>
  <section class="clay-card" :class="{ 'clay-card-inset': inset, 'is-flush': flush }">
    <header v-if="title || $slots.actions" class="card-header">
      <div><h2 v-if="title">{{ title }}</h2><p v-if="subtitle">{{ subtitle }}</p></div>
      <div v-if="$slots.actions" class="card-actions"><slot name="actions" /></div>
    </header>
    <div class="card-content"><slot /></div>
  </section>
</template>