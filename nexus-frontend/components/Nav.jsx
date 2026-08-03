'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import OrcaLogo from './OrcaLogo';
import { getUser, logout } from '../lib/auth';

// Platform-wide links — SUPER-ADMIN ONLY.
const ADMIN_LINKS = [
  { n: '01', label: 'Deploy', href: '/tenants' },
  { n: '02', label: 'Tenants', href: '/tenants' },
  { n: '03', label: 'Infrastructure', href: '/infrastructure' },
  { n: '04', label: 'Containers', href: '/containers' },
  { n: '05', label: 'Security', href: '/security' },
  { n: '06', label: 'Nodes', href: '/nodes' },
  { n: '07', label: 'Cost', href: '/cost' },
  { n: '08', label: 'Drift', href: '/drift' },
];

// Tenant-user links — only their own world.
const TENANT_LINKS = [
  { n: '01', label: 'My Site', href: '/my-site' },
];

export default function Nav({ active }) {
  const path = usePathname();
  const [user, setUser] = useState(null);

  useEffect(() => { setUser(getUser()); }, []);

  const isSuper = user?.is_super_admin;
  const links = isSuper ? ADMIN_LINKS : TENANT_LINKS;

  return (
    <div className="nav">
      <Link href="/" className="brand" style={{ textDecoration: 'none' }}>
        <OrcaLogo size={34} />
        <div>
          <div className="t1">NEXUS // ORCA 2.0</div>
          <div className="t2">CLOUD PLATFORM</div>
        </div>
      </Link>

      <div className="navlinks">
        {links.map((l) => (
          <Link
            key={l.label}
            href={l.href}
            className={active === l.label || path === l.href ? 'on' : ''}
          >
            <b>{l.n}</b>
            {l.label}
          </Link>
        ))}
        {isSuper && (
          <Link href="/orca" className={active === 'Orca' ? 'on' : ''}>
            <b>08</b>Orca
          </Link>
        )}
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
        {user && (
          <div style={{ fontFamily: 'JetBrains Mono, monospace', fontSize: 11, color: '#8a94a6', textAlign: 'right' }}>
            <div style={{ color: '#22E0FF' }}>{user.username}</div>
            <div style={{ fontSize: 9, letterSpacing: 1 }}>
              {isSuper ? 'SUPER ADMIN' : (user.tenant || '').toUpperCase()}
            </div>
          </div>
        )}
        <button
          onClick={logout}
          style={{
            background: 'rgba(255,255,255,0.05)', border: '1px solid rgba(255,255,255,0.12)',
            color: '#ff6b7f', fontFamily: 'JetBrains Mono, monospace', fontSize: 10,
            letterSpacing: 1, padding: '6px 12px', borderRadius: 6, cursor: 'pointer',
            textTransform: 'uppercase',
          }}
        >
          Logout
        </button>
        <div className="status">
          <span className="d" />
          SYSTEMS ONLINE
        </div>
      </div>
    </div>
  );
}
