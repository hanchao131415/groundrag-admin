import { describe, expect, it } from 'vitest'

import { normalizeTraceSources, shouldSubmitChatShortcut } from '../rag-ui'

describe('RAG UI helpers', () => {
  it('submits only Ctrl/Cmd+Enter outside IME composition', () => {
    expect(shouldSubmitChatShortcut({ key: 'Enter', ctrlKey: true })).toBe(true)
    expect(shouldSubmitChatShortcut({ key: 'Enter', metaKey: true })).toBe(true)
    expect(shouldSubmitChatShortcut({ key: 'Enter' })).toBe(false)
    expect(shouldSubmitChatShortcut({ key: 'Enter', ctrlKey: true, isComposing: true })).toBe(false)
  })

  it('normalizes trace sources and supports legacy traces', () => {
    expect(normalizeTraceSources({})).toEqual([])
    expect(
      normalizeTraceSources({
        sources: [{ source: 'manual.md', department: 'IT', score: '0.91', excerpt: null }],
      })
    ).toEqual([{ source: 'manual.md', department: 'IT', score: 0.91, excerpt: '' }])
  })
})
