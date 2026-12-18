<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import AppSidebar from './components/AppSidebar.vue'
import AppTopbar from './components/AppTopbar.vue'
import ErrorState from './components/ErrorState.vue'
import LoadingState from './components/LoadingState.vue'
import { useWorkspaceStore } from './stores/workspace'

const store = useWorkspaceStore()
const route = useRoute()
const collapsed = ref(false)
const mobileOpen = ref(false)
const title = computed(() => String(route.meta.title ?? 'Overview'))

onMounted(() => { if (!store.ready) void store.load().catch(() => undefined) })

async function retryWorkspace() {
  try { await store.retry() } catch { /* Store exposes the explicit provider error in its error state. */ }
}
</script>

<template>
  <div class="app-frame" :class="{ 'sidebar-collapsed': collapsed }">
    <AppSidebar :collapsed="collapsed" :mobile-open="mobileOpen" @toggle="collapsed = !collapsed" @close-mobile="mobileOpen = false" />
    <div class="app-column">
      <AppTopbar :title="title" @open-menu="mobileOpen = true" />
      <main class="main-content" id="main-content">
        <LoadingState v-if="store.loading && !store.ready" />
        <template v-else>
          <ErrorState v-if="store.loadError" :message="store.loadError" :retryable="true" @retry="retryWorkspace" />
          <RouterView />
        </template>
      </main>
      <footer class="app-footer"><span>Decision support, with people in control.</span><span>{{ store.mode === 'demo' ? 'Synthetic demo data · browser session only' : 'Connected mode · API unavailable' }}</span></footer>
    </div>
  </div>
</template>
