import { describe, it, expect } from 'vitest'
import { formatSize, formatMs, formatPercent, formatCost } from '../format'

describe('formatSize', () => {
  it('空值返回占位符', () => {
    expect(formatSize(0)).toBe('—')
    expect(formatSize(null)).toBe('—')
    expect(formatSize(undefined)).toBe('—')
  })

  it('小于 1KB 显示字节', () => {
    expect(formatSize(1)).toBe('1 B')
    expect(formatSize(512)).toBe('512 B')
    expect(formatSize(1023)).toBe('1023 B')
  })

  it('1KB 到 1MB 之间显示 KB', () => {
    expect(formatSize(1024)).toBe('1.0 KB')
    expect(formatSize(1536)).toBe('1.5 KB')
  })

  it('大于等于 1MB 显示 MB', () => {
    expect(formatSize(1024 * 1024)).toBe('1.0 MB')
    expect(formatSize(2.5 * 1024 * 1024)).toBe('2.5 MB')
  })
})

describe('formatMs', () => {
  it('小于 1 秒显示毫秒', () => {
    expect(formatMs(0)).toBe('0ms')
    expect(formatMs(500)).toBe('500ms')
    expect(formatMs(999)).toBe('999ms')
  })

  it('大于等于 1 秒显示秒(一位小数)', () => {
    expect(formatMs(1000)).toBe('1.0s')
    expect(formatMs(1500)).toBe('1.5s')
    expect(formatMs(3500)).toBe('3.5s')
  })

  it('空值返回占位符', () => {
    expect(formatMs(null)).toBe('-')
    expect(formatMs(undefined)).toBe('-')
  })
})

describe('formatPercent', () => {
  it('把 0-1 浮点转成百分比字符串', () => {
    expect(formatPercent(0.85)).toBe('85.0%')
    expect(formatPercent(1)).toBe('100.0%')
    expect(formatPercent(0)).toBe('0.0%')
  })

  it('支持自定义小数位', () => {
    expect(formatPercent(0.856, 2)).toBe('85.60%')
    expect(formatPercent(0.856, 0)).toBe('86%')
  })

  it('空值返回空字符串', () => {
    expect(formatPercent(null)).toBe('')
    expect(formatPercent(undefined)).toBe('')
  })
})

describe('formatCost', () => {
  it('格式化为 6 位小数美元', () => {
    expect(formatCost(0.00123456)).toBe('$0.001235')
    expect(formatCost(1.5)).toBe('$1.500000')
  })

  it('零或空值返回占位符', () => {
    expect(formatCost(0)).toBe('-')
    expect(formatCost(null)).toBe('-')
    expect(formatCost(undefined)).toBe('-')
  })
})
