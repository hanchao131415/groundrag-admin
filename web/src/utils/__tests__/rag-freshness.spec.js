import { describe, expect, it } from 'vitest'

import { freshnessAlert, ragReadiness } from '../rag-freshness'

describe('RAG index freshness alert mapping', () => {
  it.each([
    ['current', 'success', 'current_title', 'current_detail'],
    ['stale', 'warning', 'stale_title', 'stale_detail'],
    ['building', 'info', 'building_title', 'building_detail'],
    ['failed', 'error', 'failed_title', 'failed_detail'],
    ['missing', 'warning', 'missing_title', 'missing_detail'],
  ])('maps %s to stable presentation keys', (state, type, title, detail) => {
    expect(freshnessAlert({ index_freshness: state })).toEqual({
      type,
      titleKey: `views.rag.freshness.${title}`,
      detailKey: `views.rag.freshness.${detail}`,
    })
  })

  it('falls back to the missing state for incomplete responses', () => {
    expect(freshnessAlert({}).titleKey).toBe('views.rag.freshness.missing_title')
  })
})

describe('RAG readiness presentation', () => {
  it('is fully ready only with a current loaded index', () => {
    expect(
      ragReadiness({ ready: true, index_loaded: true, index_freshness: 'current' }).state
    ).toBe('fully_ready')
  })

  it.each([
    [{ ready: true, index_loaded: true, index_freshness: 'stale' }, 'available_stale'],
    [{ ready: false, index_loaded: false, index_freshness: 'missing' }, 'index_missing'],
    [{ ready: false, index_loaded: false, index_freshness: 'building' }, 'warming'],
    [{ ready: false, index_loaded: false, index_freshness: 'failed' }, 'failed'],
  ])('maps incomplete status to an honest state', (status, state) => {
    expect(ragReadiness(status).state).toBe(state)
  })
})
