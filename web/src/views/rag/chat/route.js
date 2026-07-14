export default {
  name: 'RagChat',
  path: '/rag-chat',
  component: () => import('@/layout/index.vue'),
  children: [
    {
      path: '',
      component: () => import('@/views/rag/chat/index.vue'),
      name: 'RagChatDefault',
      meta: {
        title: '智能问答',
        icon: 'mdi:robot-outline',
        affix: false,
      },
    },
  ],
  meta: { order: 48 },
}
