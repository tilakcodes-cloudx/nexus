'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import OrcaLogo from './OrcaLogo';
import { getUser, logout } from '../lib/auth';
import { API_BASE } from '../lib/api';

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

// Pages that need kubectl, Prometheus, fail2ban, Docker or Terraform on the host. The pilot
// backend runs in a pod with none of those, so they cannot work here. Direct URLs still resolve.
const PILOT_HIDDEN = new Set(['/infrastructure', '/containers', '/security', '/nodes', '/cost', '/drift']);

export default function Nav({ active }) {
  const path = usePathname();
  const [user, setUser] = useState(null);
  const [online, setOnline] = useState(null);

  useEffect(() => { setUser(getUser()); }, []);

  // whoami returns 200 only if the API is up AND tenant resolution (the database) works.
  // It says nothing about anything else.
  useEffect(() => {
    let off = false;
    const ping = async () => {
      try { const r = await fetch(`${API_BASE}/api/auth/whoami/`, { cache: 'no-store' }); if (!off) setOnline(r.ok); }
      catch { if (!off) setOnline(false); }
    };
    ping();
    const id = setInterval(ping, 30000);
    return () => { off = true; clearInterval(id); };
  }, []);

  const isSuper = user?.is_super_admin;
  const links = (isSuper ? ADMIN_LINKS : TENANT_LINKS).filter((l) => !PILOT_HIDDEN.has(l.href));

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
        {links.map((l, i) => (
          <Link
            key={l.label}
            href={l.href}
            className={active === l.label || path === l.href ? 'on' : ''}
          >
            <b>{String(i + 1).padStart(2, '0')}</b>
            {l.label}
          </Link>
        ))}
        {isSuper && (
          <Link href="/orca" className={active === 'Orca' ? 'on' : ''}>
            <b>{String(links.length + 1).padStart(2, '0')}</b>Orca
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
          <span className="d" style={online === false ? { background: '#ff6b7f', boxShadow: '0 0 8px #ff6b7f' } : undefined} />
          {online === null ? 'CHECKING' : online ? 'BACKEND REACHABLE' : 'BACKEND UNREACHABLE'}
        </div>
      </div>
    </div>
  );
}
