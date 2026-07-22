import { createPinia, setActivePinia } from 'pinia'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const { getRagStatus } = vi.hoisted(() => ({ getRagStatus: vi.fn() }))

vi.mock('@/api/rag', () => ({
  default: { getRagStatus },
}))

let useRagStatusStore

beforeEach(async () => {
  setActivePinia(createPinia())
  getRagStatus.mockReset()
  try {
    ;({ useRagStatusStore } = await import('@/store/modules/rag'))
  } catch {
    useRagStatusStore = undefined
  }
})

describe('shared RAG status store', () => {
  it('shares a refreshed backend status across all consumers', async () => {
    expect(useRagStatusStore).toBeTypeOf('function')
    getRagStatus.mockResolvedValue({ data: { ready: true, index_loaded: true } })
    const first = useRagStatusStore()
    const second = useRagStatusStore()

    await first.refresh()

    expect(second.status.ready).toBe(true)
    expect(second.status.index_loaded).toBe(true)
  })

  it('refreshes immediately when polling starts', async () => {
    expect(useRagStatusStore).toBeTypeOf('function')
    getRagStatus.mockResolvedValue({ data: { ready: true } })
    const store = useRagStatusStore()

    await store.startPolling()

    expect(getRagStatus).toHaveBeenCalledTimes(1)
    expect(store.ready).toBe(true)
    store.stopPolling()
  })

  it.each(['status', 'search', 'chat'])('%s page consumes the shared store', (page) => {
    const source = readFileSync(
      fileURLToPath(new URL(`../../views/rag/${page}/index.vue`, import.meta.url)),
      'utf8'
    )
    expect(source).toContain('useRagStatusStore')
  })
})
