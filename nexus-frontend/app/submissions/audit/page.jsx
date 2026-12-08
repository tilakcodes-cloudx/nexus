'use client';
import { useEffect, useState } from 'react';
import { useRequireSuperAdmin } from '@/lib/guards';
import { getAuditLog } from '@/lib/api';

const CSS = `
.p-audit{max-width:1100px;margin:0 auto;padding:24px 20px;color:#e6ecf5}
.p-audit h1{font-size:26px;margin:6px 0 4px}
.p-audit .sub{color:var(--dim,#8a96ab);font-size:14px;margin-bottom:14px}
.p-audit .bar{display:flex;gap:12px;align-items:center;margin:12px 0 16px;flex-wrap:wrap}
.p-audit .bar input{flex:1;min-width:220px;background:#0b1220;border:1px solid var(--line,#1e2a3d);border-radius:9px;color:#e6ecf5;padding:9px 12px;font-size:14px}
.p-audit .bar button{font-family:'JetBrains Mono',monospace;font-size:11px;letter-spacing:.08em;padding:9px 14px;border-radius:9px;border:1px solid var(--line,#1e2a3d);background:var(--glass,rgba(255,255,255,.04));color:var(--dim,#8a96ab);cursor:pointer}
.p-audit table{width:100%;border-collapse:collapse;font-size:13px}
.p-audit th,.p-audit td{text-align:left;padding:9px 10px;border-bottom:1px solid var(--line,#1e2a3d);vertical-align:top;word-break:break-word}
.p-audit th{font-family:'JetBrains Mono',monospace;font-size:11px;letter-spacing:.08em;color:var(--dim,#8a96ab)}
.p-audit .act{font-family:'JetBrains Mono',monospace;font-size:12px;color:var(--cyan,#22E0FF);white-space:nowrap}
.p-audit .when{white-space:nowrap;color:var(--dim,#8a96ab)}
.p-audit .empty{padding:36px;text-align:center;color:var(--dim,#8a96ab);border:1px dashed var(--line,#1e2a3d);border-radius:14px}
`;

export default function AuditPage() {
  useRequireSuperAdmin();
  const [rows, setRows] = useState(null);
  const [state, setState] = useState('loading'); // loading | ok | denied | error
  const [q, setQ] = useState('');
  useEffect(() => {
    (async () => {
      const r = await getAuditLog();
      if (r.ok && Array.isArray(r.data)) { setRows(r.data); setState('ok'); }
      else if (r.status === 403) setState('denied');
      else setState('error');
    })();
  }, []);
  const needle = q.trim().toLowerCase();
  const shown = (rows || []).filter((x) => !needle || [x.actor, x.action, x.target, x.detail].join(' ').toLowerCase().includes(needle));
  return (
    <div className="p-audit">
      <style dangerouslySetInnerHTML={{ __html: CSS }} />
      <h1>Audit log</h1>
      <div className="sub">Who did what, newest first. The last 200 actions. Entries cannot be edited or deleted.</div>
      <div className="bar">
        <input placeholder="Filter by person, action or site" value={q} onChange={(e) => setQ(e.target.value)} />
        <button onClick={() => { window.location.href = '/submissions'; }}>BACK TO SUBMISSIONS</button>
      </div>
      {state === 'loading' && <div className="empty">Loading...</div>}
      {state === 'denied' && <div className="empty">Only the platform admin can see the audit log.</div>}
      {state === 'error' && <div className="empty">Could not load the audit log. Try again in a minute.</div>}
      {state === 'ok' && rows.length === 0 && <div className="empty">No audit entries yet.</div>}
      {state === 'ok' && rows.length > 0 && shown.length === 0 && <div className="empty">Nothing matches that filter.</div>}
      {state === 'ok' && shown.length > 0 && (
        <table>
          <thead><tr><th>WHEN</th><th>WHO</th><th>ACTION</th><th>TARGET</th><th>NOTE</th></tr></thead>
          <tbody>
            {shown.map((x) => (
              <tr key={x.id}>
                <td className="when">{new Date(x.when).toLocaleString()}</td>
                <td>{x.actor}</td>
                <td className="act">{x.action}</td>
                <td>{x.target}</td>
                <td>{x.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
