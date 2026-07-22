import { describe, it, expect } from 'vitest'
import cn from '~/i18n/messages/cn.json'
import en from '~/i18n/messages/en.json'

/**
 * 收集嵌套对象的所有叶子键路径,如 { a: { b: 1 } } → ['a.b']
 */
function leafPaths(obj, prefix = '') {
  const paths = []
  for (const key of Object.keys(obj)) {
    const path = prefix ? `${prefix}.${key}` : key
    if (obj[key] !== null && typeof obj[key] === 'object' && !Array.isArray(obj[key])) {
      paths.push(...leafPaths(obj[key], path))
    } else {
      paths.push(path)
    }
  }
  return paths.sort()
}

describe('i18n 中英文消息一致性', () => {
  it('cn.json 与 en.json 的键集合完全一致(防止加了中文忘了英文,或反之)', () => {
    const cnPaths = leafPaths(cn)
    const enPaths = leafPaths(en)

    const onlyInCn = cnPaths.filter((p) => !enPaths.includes(p))
    const onlyInEn = enPaths.filter((p) => !cnPaths.includes(p))

    expect(onlyInCn, `仅中文有的键(英文缺失): ${onlyInCn.join(', ')}`).toEqual([])
    expect(onlyInEn, `仅英文有的键(中文缺失): ${onlyInEn.join(', ')}`).toEqual([])
  })

  it('lang 键存在且能标识语言本身', () => {
    expect(cn.lang).toBeTruthy()
    expect(en.lang).toBeTruthy()
  })

  it('所有消息值都是字符串(避免渲染时 [object Object])', () => {
    function assertStringValues(obj, path = '') {
      for (const key of Object.keys(obj)) {
        const p = path ? `${path}.${key}` : key
        if (obj[key] !== null && typeof obj[key] === 'object' && !Array.isArray(obj[key])) {
          assertStringValues(obj[key], p)
        } else {
          expect(typeof obj[key], `键 ${p} 的值应为字符串`).toBe('string')
        }
      }
    }
    assertStringValues(cn)
    assertStringValues(en)
  })
})
