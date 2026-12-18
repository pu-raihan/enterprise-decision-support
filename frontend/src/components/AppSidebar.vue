<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { Activity, BadgeCheck, BriefcaseBusiness, ChevronLeft, ChevronRight, CircleGauge, FileText, History, Layers3, Scale, Settings2, ShieldAlert, Sparkles } from '@lucide/vue'
import { navigation } from '../router'
import { useWorkspaceStore } from '../stores/workspace'

defineProps<{ collapsed: boolean; mobileOpen: boolean }>()
const emit = defineEmits<{ toggle: []; closeMobile: [] }>()
const route = useRoute()
const store = useWorkspaceStore()
const icons = [CircleGauge, BriefcaseBusiness, FileText, ShieldAlert, Layers3, Scale, Sparkles, BadgeCheck, History, Settings2]
const activePath = computed(() => route.path === '/' ? '/' : route.path.startsWith('/decisions') ? '/decisions' : route.path)
</script>

<template>
  <div v-if="mobileOpen" class="mobile-scrim" @click="emit('closeMobile')"></div>
  <aside class="app-sidebar clay-sidebar" :class="{ 'is-collapsed': collapsed, 'is-mobile-open': mobileOpen }" aria-label="Main navigation">
    <div class="sidebar-brand">
      <div class="brand-mark" aria-hidden="true"><Activity :size="21" :stroke-width="2.2" /></div>
      <div v-if="!collapsed" class="brand-copy"><strong>Northstar</strong><span>Decision intelligence</span></div>
      <button class="icon-button sidebar-collapse" :aria-label="collapsed ? 'Expand sidebar' : 'Collapse sidebar'" @click="emit('toggle')">
        <ChevronRight v-if="collapsed" :size="16" /><ChevronLeft v-else :size="16" />
      </button>
    </div>
    <div v-if="!collapsed" class="sidebar-caption">WORKSPACE</div>
    <nav class="sidebar-nav">
      <RouterLink v-for="(item, index) in navigation" :key="item.path" :to="item.path" class="nav-link"
        :class="{ 'is-active': activePath === item.path }" :title="collapsed ? item.label : undefined" @click="emit('closeMobile')">
        <component :is="icons[index]" :size="18" :stroke-width="1.8" />
        <span v-if="!collapsed">{{ item.label }}</span>
        <span v-if="item.path === '/approvals' && !collapsed" class="nav-count">{{ store.pendingCount }}</span>
      </RouterLink>
    </nav>
    <div class="sidebar-bottom">
      <div v-if="!collapsed" class="security-note"><span class="security-dot"></span><span>Human-governed workspace</span></div>
      <div class="sidebar-profile" :class="{ 'profile-collapsed': collapsed }">
        <div class="profile-avatar">D</div><div v-if="!collapsed" class="profile-copy"><strong>M Raihan</strong><span>Decision team</span></div>
        <span v-if="!collapsed" class="profile-demo">DEMO</span>
      </div>
    </div>
  </aside>
</template>