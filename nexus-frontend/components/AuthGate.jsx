'use client';

import { useEffect, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { isLoggedIn } from '../lib/auth';

// Pages that don't require a login.
const PUBLIC_PATHS = ['/login', '/'];
// The student submission pages are public: students never log in.
const isPublicPath = (p) => PUBLIC_PATHS.includes(p) || p === '/submit' || (p || '').startsWith('/submit/') || p === '/showcase';

export default function AuthGate({ children }) {
  const router = useRouter();
  const pathname = usePathname();
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    const isPublic = isPublicPath(pathname);
    if (!isLoggedIn() && !isPublic) {
      router.replace('/login');
    } else {
      setChecked(true);
    }
  }, [pathname, router]);

  // On public pages, render immediately.
  if (isPublicPath(pathname)) return children;

  // On protected pages, render only after the auth check clears,
  // so we never flash protected content to a logged-out visitor.
  if (!checked) {
    return (
      <div style={{
        minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center',
        background: '#000', color: '#22E0FF', fontFamily: 'JetBrains Mono, monospace',
        letterSpacing: 2, fontSize: 13,
      }}>
        AUTHENTICATING…
      </div>
    );
  }

  return children;
}
