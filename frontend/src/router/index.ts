import { createRouter, createWebHistory } from 'vue-router'
import OverviewPage from '../views/OverviewPage.vue'
import WorkspacePage from '../views/WorkspacePage.vue'
import RequestDetailPage from '../views/RequestDetailPage.vue'

export const navigation = [
  { label: 'Overview', path: '/', icon: 'layout' },
  { label: 'Decision requests', path: '/decisions', icon: 'briefcase' },
  { label: 'Evidence', path: '/evidence', icon: 'file' },
  { label: 'Risk analysis', path: '/risks', icon: 'shield' },
  { label: 'Alternatives', path: '/alternatives', icon: 'layers' },
  { label: 'MCDA evaluation', path: '/mcda', icon: 'scale' },
  { label: 'Recommendations', path: '/recommendations', icon: 'sparkles' },
  { label: 'Approvals', path: '/approvals', icon: 'check' },
  { label: 'Audit trail', path: '/audit', icon: 'history' },
  { label: 'Settings', path: '/settings', icon: 'settings' },
] as const

const titles: Record<string, string> = {
  '/': 'Overview', '/decisions': 'Decision requests', '/evidence': 'Evidence library',
  '/risks': 'Risk analysis', '/alternatives': 'Strategic alternatives', '/mcda': 'MCDA evaluation',
  '/recommendations': 'Recommendations', '/approvals': 'Human review', '/audit': 'Audit trail', '/settings': 'Workspace settings',
}

export const appRoutes = [
    { path: '/', name: 'overview', component: OverviewPage, meta: { title: titles['/'] } },
    { path: '/decisions', name: 'decisions', component: WorkspacePage, meta: { title: titles['/decisions'] } },
    { path: '/decisions/new', name: 'new-decision', component: WorkspacePage, meta: { title: 'Create decision request' } },
    { path: '/decisions/:requestId', name: 'request-detail', component: RequestDetailPage, meta: { title: 'Request detail' } },
    ...navigation.filter((item) => item.path !== '/' && item.path !== '/decisions').map((item) => ({
      path: item.path, name: item.path.slice(1), component: WorkspacePage, meta: { title: titles[item.path] },
    })),
    { path: '/:pathMatch(.*)*', redirect: '/' },
]

export const router = createRouter({
  history: createWebHistory(),
  routes: appRoutes,
  scrollBehavior: () => ({ top: 0 }),
})