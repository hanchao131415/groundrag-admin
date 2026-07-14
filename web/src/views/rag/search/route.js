export default {
  name: 'KnowledgeSearch',
  path: '/rag-search',
  component: () => import('@/layout/index.vue'),
  children: [
    {
      path: '',
      component: () => import('@/views/rag/search/index.vue'),
      name: 'KnowledgeSearchDefault',
      meta: {
        title: '知识搜索',
        icon: 'mdi:file-search-outline',
        affix: false,
      },
    },
  ],
  meta: { order: 51 },
}
