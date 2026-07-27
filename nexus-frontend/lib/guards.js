'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { getUser } from './auth';

/**
 * Super-admin-only page guard.
 * Runs as a pure side-effect hook — it redirects a non-admin away but
 * does NOT conditionally return, so it never changes hook order on the
 * calling page. Always call it at the top of the component.
 */
export function useRequireSuperAdmin() {
  const router = useRouter();
  useEffect(() => {
    const u = getUser();
    if (!u) {
      router.replace('/login');
    } else if (!u.is_super_admin) {
      router.replace('/');
    }
  }, [router]);
}
