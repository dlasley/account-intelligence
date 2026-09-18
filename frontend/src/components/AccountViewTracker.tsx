'use client'

import { useEffect } from 'react'
import { track } from '@/lib/analytics'

type Props = {
  accountId: string
  overallHealthScore: number | null
}

/**
 * Fires the "Account Viewed" analytics event on mount.
 *
 * Exists as a separate Client Component because the account detail page is a
 * Server Component and cannot call analytics.track() directly.
 *
 * Identifies the account by UUID only. Slugs derive from the customer's email
 * domain, so a slug in an analytics payload names the customer to a third party.
 */
export default function AccountViewTracker({ accountId, overallHealthScore }: Props) {
  useEffect(() => {
    track('Account Viewed', {
      account_id: accountId,
      overall_health_score: overallHealthScore,
    })
    // Fire once on mount — dependencies are stable for the page lifetime
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return null
}
