export default {
  name: 'RagTraces',
  path: '/rag-traces',
  component: () => import('@/layout/index.vue'),
  children: [
    {
      path: '',
      component: () => import('@/views/rag/traces/index.vue'),
      name: 'RagTracesDefault',
      meta: {
        title: '查询追踪',
        icon: 'mdi:timeline-text-outline',
        affix: false,
      },
    },
  ],
  meta: { order: 53 },
}
