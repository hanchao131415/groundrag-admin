export default {
  name: 'RagDashboard',
  path: '/rag-dashboard',
  component: () => import('@/layout/index.vue'),
  children: [{
    path: '', component: () => import('@/views/rag/dashboard/index.vue'),
    name: 'RagDashboardDefault',
    meta: { title: '统计仪表板', icon: 'mdi:view-dashboard-outline', affix: true },
  }],
  meta: { order: 47 },
}
