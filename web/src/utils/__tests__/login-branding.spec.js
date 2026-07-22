import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

const loginSource = readFileSync(
  fileURLToPath(new URL('../../views/login/index.vue', import.meta.url)),
  'utf8'
)
const githubSource = readFileSync(
  fileURLToPath(
    new URL('../../layout/components/header/components/GithubSite.vue', import.meta.url)
  ),
  'utf8'
)

describe('login security and repository branding', () => {
  it('does not display or restore demo credentials', () => {
    expect(loginSource).not.toContain('placeholder="admin"')
    expect(loginSource).not.toContain('placeholder="123456"')
    expect(loginSource).not.toContain("lStorage.get('loginInfo')")
    expect(loginSource).toContain("lStorage.remove('loginInfo')")
    expect(loginSource).toContain('views.login.product_name')
    expect(loginSource).not.toContain("{{ $t('app_name') }}")
  })

  it('links the header GitHub icon to the GroundRAG Admin repository', () => {
    expect(githubSource).toContain('https://github.com/hanchao131415/groundrag-admin')
  })
})
