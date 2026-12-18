<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Bell, ChevronDown, Menu, Search, Sparkles } from '@lucide/vue'
import { navigation } from '../router'
import { useWorkspaceStore } from '../stores/workspace'
import { apiBaseUrl } from '../api/client'

defineProps<{ title: string }>()
const emit = defineEmits<{ openMenu: [] }>()
const store = useWorkspaceStore()
const route = useRoute()
const router = useRouter()
const search = ref('')
const active = computed(() => navigation.find((item) => item.path === (route.path.startsWith('/decisions') ? '/decisions' : route.path)))
const results = computed(() => {
  const term = search.value.trim().toLowerCase()
  if (!term) return []
  return store.data.requests.filter((item) => `${item.title} ${item.id}`.toLowerCase().includes(term)).slice(0, 5)
})

function navigateToRequest(id: string) {
  search.value = ''
  router.push(`/decisions/${encodeURIComponent(id)}`)
}
</script>

<template>
  <header class="topbar">
    <button class="icon-button mobile-menu-button" aria-label="Open navigation" @click="emit('openMenu')"><Menu :size="20" /></button>
    <div class="breadcrumb"><span>Workspace</span><span class="breadcrumb-slash">/</span><strong>{{ active?.label ?? title }}</strong></div>
    <div class="topbar-actions">
      <div class="global-search clay-input-wrap">
        <Search :size="17" aria-hidden="true" />
        <input v-model="search" type="search" placeholder="Search decisions…" aria-label="Search decisions" />
        <kbd>⌘ K</kbd>
        <div v-if="results.length" class="search-results clay-panel">
          <button v-for="request in results" :key="request.id" class="search-result" @click="navigateToRequest(request.id)">
            <span class="search-result-icon"><Sparkles :size="15" /></span><span><strong>{{ request.title }}</strong><small>{{ request.id }}</small></span>
          </button>
        </div>
      </div>
      <button class="icon-button notification-button" aria-label="Notifications"><Bell :size="18" /><i></i></button>
      <span class="environment-chip" :class="store.mode"><span></span>{{ store.mode === 'demo' ? 'Pre-Prod mode' : 'Connected' }}</span>
      <button class="user-menu" aria-label="M Raihan profile"><span class="profile-avatar small">D</span><ChevronDown :size="14" /></button>
    </div>
    <span class="api-base-hint sr-only">{{ apiBaseUrl() }}</span>
  </header>
</template>