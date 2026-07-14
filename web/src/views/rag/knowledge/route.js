export default {
  name: 'KnowledgeManagement',
  path: '/rag-knowledge',
  component: () => import('@/layout/index.vue'),
  children: [
    {
      path: '',
      component: () => import('@/views/rag/knowledge/index.vue'),
      name: 'KnowledgeManagementDefault',
      meta: {
        title: '知识库管理',
        icon: 'mdi:database-cog-outline',
        affix: false,
      },
    },
  ],
  meta: { order: 50 },
}
