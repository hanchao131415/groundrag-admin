const PRESENTATION = {
  current: { type: 'success', titleKey: 'current_title', detailKey: 'current_detail' },
  stale: { type: 'warning', titleKey: 'stale_title', detailKey: 'stale_detail' },
  building: { type: 'info', titleKey: 'building_title', detailKey: 'building_detail' },
  failed: { type: 'error', titleKey: 'failed_title', detailKey: 'failed_detail' },
  missing: { type: 'warning', titleKey: 'missing_title', detailKey: 'missing_detail' },
}

export function freshnessAlert(status = {}) {
  const state = PRESENTATION[status.index_freshness] ? status.index_freshness : 'missing'
  const item = PRESENTATION[state]
  return {
    type: item.type,
    titleKey: `views.rag.freshness.${item.titleKey}`,
    detailKey: `views.rag.freshness.${item.detailKey}`,
  }
}

export function ragReadiness(status = {}) {
  let state = 'warming'
  let type = 'info'
  if (status.index_freshness === 'failed' || status.errors?.length) {
    state = 'failed'
    type = 'error'
  } else if (status.index_freshness === 'missing') {
    state = 'index_missing'
    type = 'warning'
  } else if (status.ready && status.index_loaded && status.index_freshness === 'current') {
    state = 'fully_ready'
    type = 'success'
  } else if (status.ready && status.index_loaded) {
    state = 'available_stale'
    type = 'warning'
  }
  return { state, type, labelKey: `views.rag.readiness.${state}` }
}
