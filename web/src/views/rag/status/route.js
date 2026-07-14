export default {
  name: 'RagStatus',
  path: '/rag-status',
  component: () => import('@/layout/index.vue'),
  children: [
    {
      path: '',
      component: () => import('@/views/rag/status/index.vue'),
      name: 'RagStatusDefault',
      meta: {
        title: 'RAG 状态',
        icon: 'mdi:chart-bar',
        affix: false,
      },
    },
  ],
  meta: { order: 52 },
}
