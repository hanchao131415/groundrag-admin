export default {
  name: 'DocumentManagement',
  path: '/rag-documents',
  component: () => import('@/layout/index.vue'),
  children: [
    {
      path: '',
      component: () => import('@/views/rag/documents/index.vue'),
      name: 'DocumentManagementDefault',
      meta: {
        title: '文档管理',
        icon: 'mdi:file-document-outline',
        affix: false,
      },
    },
  ],
  meta: { order: 49 },
}
