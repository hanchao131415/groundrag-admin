import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { beforeAll, describe, expect, it } from 'vitest'

const chatSource = readFileSync(
  fileURLToPath(new URL('../../views/rag/chat/index.vue', import.meta.url)),
  'utf8'
)

let shouldShowEmptyChatResult

beforeAll(async () => {
  try {
    ;({ shouldShowEmptyChatResult } = await import('@/utils/rag-chat'))
  } catch {
    shouldShowEmptyChatResult = undefined
  }
})

describe('RAG chat terminal state', () => {
  it('does not show an empty-result notice after a stream error', () => {
    expect(shouldShowEmptyChatResult).toBeTypeOf('function')
    expect(shouldShowEmptyChatResult({ failed: true, answer: '', sourceCount: 0 })).toBe(false)
  })

  it('shows an empty-result notice for a successful empty response', () => {
    expect(shouldShowEmptyChatResult({ failed: false, answer: '', sourceCount: 0 })).toBe(true)
  })

  it('keeps sources collapsed and shows an active progress indicator while waiting', () => {
    expect(chatSource).toContain('<NCollapse')
    expect(chatSource).toContain('display-arrow')
    expect(chatSource).toContain('waiting-flow')
  })
})
