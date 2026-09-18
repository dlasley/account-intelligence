import { describe, expect, it } from 'vitest'
import { routePattern } from '@/lib/analytics'

describe('routePattern', () => {
  it('collapses an account slug to its route pattern', () => {
    expect(routePattern('/accounts/acme-corp')).toBe('/accounts/[slug]')
  })

  it('collapses both admin dynamic segments', () => {
    expect(routePattern('/admin/workspaces/lattice-build/accounts')).toBe(
      '/admin/workspaces/[slug]/accounts',
    )
    expect(routePattern('/admin/workspaces/lattice-build/accounts/acme-corp')).toBe(
      '/admin/workspaces/[slug]/accounts/[accountSlug]',
    )
  })

  it('leaves static routes unchanged', () => {
    expect(routePattern('/accounts')).toBe('/accounts')
    expect(routePattern('/login')).toBe('/login')
    expect(routePattern('/admin')).toBe('/admin')
  })
})
