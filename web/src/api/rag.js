import { request } from '@/utils'

export default {
  // Knowledge bases
  getKnowledgeBases: (params = {}) => request.get('/rag/knowledge-bases', { params }),
  getKnowledgeBase: (params = {}) => request.get(`/rag/knowledge-bases/${params.id}`, { params }),
  createKnowledgeBase: (data = {}) => request.post('/rag/knowledge-bases', data),
  updateKnowledgeBase: (data = {}) => request.put(`/rag/knowledge-bases/${data.id}`, data),
  deleteKnowledgeBase: (params = {}) => request.delete(`/rag/knowledge-bases/${params.id}`, { params }),

  // Documents
  getDocuments: (params = {}) => request.get('/rag/documents', { params }),
  getDocument: (params = {}) => request.get(`/rag/documents/${params.id}`, { params }),
  createDocument: (data = {}) => request.post('/rag/documents', data),
  updateDocument: (data = {}) => request.put(`/rag/documents/${data.id}`, data),
  deleteDocument: (params = {}) => request.delete(`/rag/documents/${params.id}`, { params }),
  uploadDocument: (formData) => request.post('/rag/documents/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  }),

  // Search and chat
  search: (data = {}) => request.post('/rag/search', data),
  chat: (data = {}) => request.post('/rag/chat', data),

  // Status
  getRagStatus: () => request.get('/rag/status'),

  // Traces
  getTraces: (params = {}) => request.get('/rag/traces', { params }),
  getTraceDetail: (params = {}) => request.get(`/rag/traces/${params.trace_id}`),
  getTraceStats: () => request.get('/rag/traces/stats'),

  // Stats dashboard
  getDashboard: () => request.get('/rag/stats/dashboard'),

  // Index building
  buildIndex: () => request.post('/rag/index/build'),
  getIndexInfo: () => request.get('/rag/index/info'),
}
