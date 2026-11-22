'use client';
import { useEffect, useState } from 'react';
import Nav from '@/components/Nav';
import { driftReport } from '@/lib/api';
import { useRequireSuperAdmin } from '@/lib/guards';

const box = { background: 'rgba(255,255,255,.03)', border: '1px solid rgba(255,255,255,.1)', borderRadius: 12, padding: 18, marginTop: 14 };

function List({ title, why, items, render }) {
  return (
    <div style={box}>
      <div style={{ fontWeight: 600 }}>{title} <span style={{ opacity: .6 }}>({items.length})</span></div>
      <div style={{ opacity: .65, fontSize: 13, margin: '4px 0 8px' }}>{why}</div>
      {items.length ? items.map((x, i) => <div key={i} className="mono" style={{ fontSize: 13 }}>{render(x)}</div>) : <div style={{ color: '#4ADE80', fontSize: 13 }}>none</div>}
    </div>
  );
}

export default function DriftPage() {
  useRequireSuperAdmin();
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => {
    let alive = true;
    (async () => {
      const r = await driftReport();
      if (!alive) return;
      if (!r.ok) return setErr(r.error || 'request failed');
      if (!r.data?.ok) return setErr(`${r.data?.stage || 'backend'}: ${r.data?.error || 'unknown'}`);
      setD(r.data);
    })();
    return () => { alive = false; };
  }, []);
  return (
    <div style={{ maxWidth: 980, margin: '0 auto', padding: '90px 24px 60px' }}>
      <Nav active="Drift" />
      <h2 style={{ marginTop: 40 }}>Drift: registry vs cluster</h2>
      <div style={{ opacity: .7, fontSize: 14 }}>Compares the tenants the platform believes exist (its database) with what is actually running in Kubernetes. Read-only.</div>
      {err && <div style={{ ...box, borderColor: '#F43F5E' }}><b>Cannot tell.</b> This is not a clean result: {err}</div>}
      {!err && !d && <div style={box}>checking…</div>}
      {d && (<>
        <div style={box}><b>{d.verdict}</b> <span style={{ opacity: .6 }}>checked {d.checked_at}</span><br />
          {d.registry.length} tenant(s) in the registry, {d.namespaces.length} tenant namespace(s) in the cluster.</div>
        <List title="In the registry, missing from the cluster" why="A tenant the platform thinks it deployed, with no namespace." items={d.only_in_registry} render={(x) => x} />
        <List title="In the cluster, missing from the registry" why="A namespace nobody registered: hand-made, or left over from a failed delete." items={d.only_in_cluster} render={(x) => x} />
        <List title="Registered and present, but pods not all Running" why="The namespace exists but the app is not healthy." items={d.unhealthy} render={(x) => `${x.tenant}: ${x.pod_phases.join(', ') || 'no pods'}`} />
      </>)}
    </div>
  );
}
