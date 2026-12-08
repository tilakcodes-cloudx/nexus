'use client';

import { useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { login } from '../../lib/api';
import { saveAuth, isLoggedIn, getUser } from '../../lib/auth';

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  // Already logged in? Skip the form.
  useEffect(() => {
    if (isLoggedIn()) {
      const u = getUser();
      router.replace(u && u.is_super_admin ? '/' : '/my-site');
    }
  }, [router]);

  async function handleSubmit() {
    setError('');
    if (!username || !password) { setError('Enter username and password.'); return; }
    setBusy(true);
    const res = await login(username, password);
    setBusy(false);
    if (res.ok && res.data && res.data.access) {
      saveAuth(res.data);
      router.replace(res.data.is_super_admin ? '/' : '/my-site');
    } else {
      setError(res.data?.detail || 'Invalid credentials.');
    }
  }

  function onKey(e) { if (e.key === 'Enter') handleSubmit(); }

  return (
    <div style={{
      minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center',
      background: '#000', color: '#fff', fontFamily: 'Inter, sans-serif', padding: 20,
    }}>
      <div style={{
        width: '100%', maxWidth: 400, padding: 40, borderRadius: 16,
        background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.08)',
        boxShadow: '0 0 60px rgba(34,224,255,0.08)',
      }}>
        <div style={{ textAlign: 'center', marginBottom: 28 }}>
          <div style={{
            fontSize: 11, letterSpacing: 3, color: '#22E0FF', fontFamily: 'JetBrains Mono, monospace',
            textTransform: 'uppercase', marginBottom: 8,
          }}>NEXUS // ORCA 2.0</div>
          <h1 style={{ fontSize: 28, fontWeight: 800, margin: 0,
            background: 'linear-gradient(135deg,#22E0FF,#A855F7)', WebkitBackgroundClip: 'text',
            WebkitTextFillColor: 'transparent' }}>Sign in</h1>
          <p style={{ color: '#8a94a6', fontSize: 13, marginTop: 8 }}>
            Access the platform control plane.
          </p>
        </div>

        <label style={{ fontSize: 11, letterSpacing: 1.5, color: '#8a94a6', textTransform: 'uppercase' }}>Username</label>
        <input
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          onKeyDown={onKey}
          autoFocus
          style={inputStyle}
        />

        <label style={{ fontSize: 11, letterSpacing: 1.5, color: '#8a94a6', textTransform: 'uppercase', marginTop: 18, display: 'block' }}>Password</label>
        <input
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          onKeyDown={onKey}
          style={inputStyle}
        />

        {error && (
          <div style={{ color: '#ff6b7f', fontSize: 13, marginTop: 16, textAlign: 'center' }}>{error}</div>
        )}

        <button onClick={handleSubmit} disabled={busy} style={{
          width: '100%', marginTop: 24, padding: '14px 0', borderRadius: 10, border: 'none',
          fontSize: 15, fontWeight: 700, cursor: busy ? 'wait' : 'pointer', color: '#001018',
          background: 'linear-gradient(135deg,#22E0FF,#A855F7)', opacity: busy ? 0.7 : 1,
        }}>
          {busy ? 'Signing in…' : 'Sign in'}
        </button>

        <div style={{ textAlign: 'center', marginTop: 20, fontSize: 13, color: '#8a94a6' }}>
          Student? <a href="/submit" style={{ color: '#22E0FF' }}>Submit your project</a> · <a href="/showcase" style={{ color: '#22E0FF' }}>See the showcase</a>
        </div>
      </div>
    </div>
  );
}

const inputStyle = {
  width: '100%', marginTop: 6, padding: '12px 14px', borderRadius: 10,
  background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.1)',
  color: '#fff', fontSize: 15, outline: 'none', boxSizing: 'border-box',
};
