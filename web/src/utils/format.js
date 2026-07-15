/**
 * 通用格式化工具(纯函数,无副作用,便于单元测试)。
 *
 * 之前这些函数散落在 documents/dashboard/traces/search 各 .vue 的 <script setup> 里,
 * 既有重复定义又不便测试。集中到此处统一维护与复用。
 */

/**
 * 将字节数格式化为人类可读的文件大小。
 * @param {number|null|undefined} bytes
 * @returns {string} 形如 "1.5 KB"、"2.3 MB";空值返回 "—"
 */
export function formatSize(bytes) {
  if (!bytes) return '—'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB'
}

/**
 * 将毫秒格式化为人类可读的耗时。
 * @param {number} ms
 * @returns {string} <1s 显示 "Nms",≥1s 显示 "N.Ns"
 */
export function formatMs(ms) {
  if (ms == null) return '-'
  return ms >= 1000 ? (ms / 1000).toFixed(1) + 's' : Math.round(ms) + 'ms'
}

/**
 * 将 0-1 的分数格式化为百分比字符串。
 * @param {number|null|undefined} score 0-1 之间的浮点数
 * @param {number} [digits=1] 小数位数
 * @returns {string} 形如 "85.0%";空值返回 ""
 */
export function formatPercent(score, digits = 1) {
  if (score == null) return ''
  return (score * 100).toFixed(digits) + '%'
}

/**
 * 将美元金额格式化为固定 6 位小数的成本字符串。
 * @param {number|null|undefined} cost
 * @returns {string} 形如 "$0.001234";空值返回 "-"
 */
export function formatCost(cost) {
  return cost ? '$' + cost.toFixed(6) : '-'
}
