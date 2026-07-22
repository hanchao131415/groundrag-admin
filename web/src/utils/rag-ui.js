export function shouldSubmitChatShortcut(event) {
  return event.key === 'Enter' && Boolean(event.ctrlKey || event.metaKey) && !event.isComposing
}

export function normalizeTraceSources(trace) {
  if (!Array.isArray(trace?.sources)) return []
  return trace.sources.map((source) => ({
    source: source?.source || '',
    department: source?.department || '',
    score: source?.score == null ? null : Number(source.score),
    excerpt: source?.excerpt || '',
  }))
}
