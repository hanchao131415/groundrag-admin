import { defineStore } from 'pinia'

import ragApi from '@/api/rag'

const EMPTY_STATUS = Object.freeze({
  ready: false,
  index_loaded: false,
  chunk_count: 0,
  department_count: 0,
  embedding_model: '',
  errors: [],
  index_freshness: 'missing',
  needs_rebuild: true,
})

export const useRagStatusStore = defineStore('rag-status', {
  state: () => ({
    status: { ...EMPTY_STATUS },
    loading: false,
    pollTimer: null,
    lastError: '',
  }),
  getters: {
    ready: (state) => state.status.ready === true,
  },
  actions: {
    async refresh() {
      this.loading = true
      try {
        const response = await ragApi.getRagStatus()
        this.status = { ...EMPTY_STATUS, ...(response.data || {}) }
        this.lastError = ''
        return this.ready
      } catch (error) {
        this.status = { ...this.status, ready: false }
        this.lastError = error?.message || 'RAG_STATUS_UNAVAILABLE'
        return false
      } finally {
        this.loading = false
      }
    },
    startPolling() {
      if (this.pollTimer) return Promise.resolve(this.ready)
      this.pollTimer = setInterval(() => this.refresh(), 3000)
      const refreshPromise = this.refresh()
      refreshPromise.then((ready) => {
        if (ready) this.stopPolling()
      })
      return refreshPromise
    },
    stopPolling() {
      if (!this.pollTimer) return
      clearInterval(this.pollTimer)
      this.pollTimer = null
    },
  },
})
