import { request } from '@/utils'
import { getToken } from '@/utils/auth'

/**
 * 流式问答(SSE)。axios 不支持流式响应,用原生 fetch + ReadableStream 手动解析 SSE。
 *
 * @param {string} question
 * @param {number} topK
 * @returns {AsyncGenerator<{type: string, [key: string]: any}>} 逐事件 yield
 *   - {type: 'sources', sources: []}
 *   - {type: 'token', text: string}
 *   - {type: 'done', trace_id?, usage?, duration_ms?, answer?(缓存命中), cached?}
 *   - {type: 'error', detail: string}
 */
export async function* chatStream(question, topK = 3) {
  const res = await fetch('/api/v1/rag/chat/stream', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${getToken()}`,
    },
    body: JSON.stringify({ question, top_k: topK }),
  })

  if (!res.ok) {
    const detail = await res.text().catch(() => res.statusText)
    throw { response: { status: res.status, data: { detail } } }
  }

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    // SSE 以空行分隔消息;循环切出完整消息
    let sep
    while ((sep = buffer.indexOf('\n\n')) !== -1) {
      const raw = buffer.slice(0, sep)
      buffer = buffer.slice(sep + 2)
      const event = parseSse(raw)
      if (event) yield event
    }
  }
}

function parseSse(raw) {
  let type = null
  let dataStr = ''
  for (const line of raw.split('\n')) {
    if (line.startsWith('event:')) type = line.slice(6).trim()
    else if (line.startsWith('data:')) dataStr += line.slice(5).trim()
  }
  if (!type) return null
  try {
    return JSON.parse(dataStr)
  } catch {
    return { type, raw: dataStr }
  }
}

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
