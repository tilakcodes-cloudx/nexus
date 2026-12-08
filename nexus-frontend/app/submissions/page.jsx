'use client';
import { useEffect, useState } from 'react';
import Nav from '@/components/Nav';
import LightningRing from '@/components/LightningRing';
import { listSubmissions, reviewSubmission, linkSubmission, listTenants, startBuild, getBuild, createTenant, deleteTenant, renewSubmission, resolveReport } from '@/lib/api';
import { getUser } from '@/lib/auth';
import { useRequireSuperAdmin } from '@/lib/guards';

const CSS = `
.p-subs h1.title{font-size:44px;font-weight:800;background:linear-gradient(110deg,#fff,#9fd8ff 55%,#f0abfc);-webkit-background-clip:text;background-clip:text;color:transparent;margin:6px 0 4px}
.p-subs .sub{color:var(--dim);font-size:14px;margin-bottom:18px}
.p-subs .tabs{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0 18px}
.p-subs .tabs button{font-family:'JetBrains Mono';font-size:11px;letter-spacing:.08em;padding:8px 14px;border-radius:9px;border:1px solid var(--line);background:var(--glass);color:var(--dim);cursor:pointer}
.p-subs .tabs button.on{color:#001018;background:linear-gradient(100deg,#22E0FF,#A855F7);border-color:transparent;font-weight:700}
.p-subs .item{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:18px 20px;margin-bottom:14px;backdrop-filter:blur(14px)}
.p-subs .item .hd{display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap;align-items:flex-start}
.p-subs .item h3{font-size:18px;font-weight:700}
.p-subs .badge{font-family:'JetBrains Mono';font-size:10px;letter-spacing:.12em;padding:4px 10px;border-radius:999px;border:1px solid currentColor;text-transform:uppercase}
.p-subs .meta{font-size:13px;line-height:1.8;color:#c4ccdb;margin-top:10px;word-break:break-word}
.p-subs .meta b{font-family:'JetBrains Mono';font-size:10px;letter-spacing:.12em;text-transform:uppercase;color:var(--dim);display:inline-block;min-width:150px}
.p-subs .desc{margin-top:10px;font-size:14px;line-height:1.6;color:#e4e9f2;white-space:pre-wrap}
.p-subs .warn{margin-top:10px;font-size:12px;color:#f6e7bb}
.p-subs .note{margin-top:10px;border-left:3px solid var(--amber);padding:8px 12px;font-size:13px;color:#f6e7bb;background:rgba(251,191,36,.06);white-space:pre-wrap}
.p-subs textarea,.p-subs input.t{width:100%;margin-top:12px;background:rgba(0,0,0,.35);border:1px solid var(--line);border-radius:10px;padding:10px 12px;color:#fff;font-family:'Inter';font-size:13px;outline:none}
.p-subs textarea{min-height:60px;resize:vertical}
.p-subs .acts{display:flex;gap:10px;flex-wrap:wrap;margin-top:12px}
.p-subs .b{font-weight:700;font-size:13px;padding:10px 18px;border-radius:10px;border:none;cursor:pointer;color:#001018}
.p-subs .b:disabled{opacity:.55;cursor:not-allowed}
.p-subs .b.ok{background:linear-gradient(100deg,#4ADE80,#22E0FF)}
.p-subs .b.warn2{background:linear-gradient(100deg,#FBBF24,#F472B6)}
.p-subs .b.bad{background:linear-gradient(100deg,#F43F5E,#F472B6);color:#fff}
.p-subs .b.ghost{background:rgba(255,255,255,.06);color:#c4ccdb;border:1px solid var(--line)}
.p-subs .hostbox{margin-top:12px;border:1px dashed rgba(34,224,255,.35);border-radius:12px;padding:12px 14px;font-size:13px;line-height:1.6;color:#c4ccdb}
.p-subs .hostbox code{color:var(--cyan)}
.p-subs .msg{margin:0 0 12px;font-family:'JetBrains Mono';font-size:12px;color:var(--amber)}
.p-subs .hstat{margin-top:4px;font-family:'JetBrains Mono';font-size:12px;line-height:1.6;white-space:pre-wrap;word-break:break-word}
.p-subs .empty{padding:40px;text-align:center;color:var(--dim);border:1px dashed var(--line);border-radius:16px}
`;
const TABS = [['submitted', 'Waiting'], ['needs_changes', 'Changes requested'], ['approved', 'Approved'], ['live', 'Live'], ['rejected', 'Rejected'], ['archived', 'Archived'], ['all', 'All']];
const COLOR = { submitted: 'var(--amber)', needs_changes: 'var(--pink)', approved: 'var(--cyan)', live: 'var(--green)', rejected: 'var(--red)', archived: 'var(--dim)' };
const slug = (t) => (t || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 28);

const tailLog = (log) => {
  let t = String(log || '').replace(/[\u001b\u009b]\[[0-9;]*[A-Za-z]/g, '');
  if (t.length > 900) { t = t.slice(-900); const nl = t.indexOf('\n'); if (nl >= 0) t = t.slice(nl + 1); }
  return t.trim();
};
const plainErr = (d) => {
  if (!d) return 'No details returned.';
  if (typeof d === 'string') return d.slice(0, 1200);
  const parts = Object.entries(d).map(([k, v]) => (Array.isArray(v) ? v.join(' ') : (v && typeof v === 'object') ? JSON.stringify(v) : String(v)));
  return parts.join('\n').slice(0, 1200);
};

export default function SubmissionsPage() {
  useRequireSuperAdmin();
  const [filter, setFilter] = useState('submitted');
  const [items, setItems] = useState(null);
  const [state, setState] = useState('loading'); // loading | ok | off | denied | error
  const [notes, setNotes] = useState({});
  const [schemas, setSchemas] = useState({});
  const [busy, setBusy] = useState(null);
  const [msg, setMsg] = useState('');
  const [ports, setPorts] = useState({});
  const [hs, setHs] = useState({});
  const [confirmDown, setConfirmDown] = useState(null);

  const load = async (f = filter) => {
    const r = await listSubmissions(f === 'all' ? '' : f);
    if (r.ok) { setItems(r.data); setState('ok'); }
    else if (r.status === 404) setState('off');
    else if (r.status === 403) setState('denied');
    else setState('error');
  };
  useEffect(() => { setMsg(''); load(filter); }, [filter]);

  const say = (r, okText) => setMsg(r.ok ? okText : ((r.data && (r.data.detail || JSON.stringify(r.data))) || 'Failed.'));
  const act = async (id, action) => {
    setBusy(id); setMsg('');
    const r = await reviewSubmission(id, action, notes[id] || '');
    setBusy(null); say(r, 'Saved.');
    if (r.ok) load(filter);
  };
  const markLive = async (s) => {
    const name = (schemas[s.id] ?? (s.requested_subdomain || slug(s.title))).trim();
    setBusy(s.id); setMsg('');
    const r = await linkSubmission(s.id, name);
    setBusy(null); say(r, 'Marked live.');
    if (r.ok) load(filter);
  };

  const renew = async (s) => {
    setBusy(s.id); setMsg('');
    const r = await renewSubmission(s.id);
    setBusy(null);
    setMsg(r.ok ? 'Renewed.' : plainErr(r.data));
    if (r.ok) load(filter);
  };

  const dismissReport = async (r) => {
    setMsg('');
    const x = await resolveReport(r.id, 'dismiss');
    setMsg(x.ok ? 'Report dismissed.' : plainErr(x.data));
    if (x.ok) load(filter);
  };

  const takeDown = async (s) => {
    setBusy(s.id); setMsg(''); setConfirmDown(null);
    try {
      const lt = await listTenants();
      const rows = lt.ok && Array.isArray(lt.data) ? lt.data : null;
      if (!rows) { setMsg('Could not read the list of sites, so nothing was changed. Try again.'); return; }
      const t = rows.find((x) => (x.schema_name || x.schema) === s.tenant_schema);
      if (t) {
        const d = await deleteTenant(t.id);
        if (!d.ok) { setMsg('Could not remove the site: ' + plainErr(d.data || d.error) + ' The entry was left as it is.'); return; }
      }
      const r = await reviewSubmission(s.id, 'archive', 'Taken down by the admin.');
      if (!r.ok) { setMsg('The site was removed, but archiving the entry failed: ' + plainErr(r.data) + ' Press Archive.'); load(filter); return; }
      setMsg('"' + s.tenant_schema + '" was taken down and the entry archived.');
      load(filter);
    } finally { setBusy(null); }
  };

  const hostIt = async (s) => {
    const name = (schemas[s.id] ?? (s.requested_subdomain || slug(s.title))).trim().toLowerCase();
    const portRaw = String(ports[s.id] ?? (s.port || '')).trim();
    const port = /^\d+$/.test(portRaw) ? parseInt(portRaw, 10) : NaN;
    const stat = (text, kind) => setHs((p) => ({ ...p, [s.id]: { text, kind } }));
    setMsg('');
    if (!/^[a-z][a-z0-9]{1,29}$/.test(name)) { stat('Site name: 2-30 lowercase letters or digits, starting with a letter.', 'bad'); return; }
    if (!(port >= 1024 && port <= 65535)) { stat('Enter the port the app listens on (1024-65535). Check the Dockerfile or the README.', 'bad'); return; }
    setBusy(s.id);
    try {
      stat('Checking the site name...', 'run');
      const lt = await listTenants();
      const rows = lt.ok ? (Array.isArray(lt.data) ? lt.data : (lt.data && Array.isArray(lt.data.results) ? lt.data.results : null)) : null;
      if (!rows) { stat('Could not read the list of sites, so nothing was started. Try again.', 'bad'); return; }
      if (rows.some((t) => (t.schema_name || t.schema) === name)) { stat('"' + name + '" is already a site on this platform. Hosting under it would overwrite that site. Choose another name.', 'bad'); return; }

      stat('Building from the repository (usually 1-3 minutes)...', 'run');
      const st = await startBuild({ git_url: s.git_url, ref: s.git_ref || '', subdomain: name });
      if (!st.ok) { stat('Could not start the build: ' + ((st.data && st.data.detail) || ('HTTP ' + st.status)), 'bad'); return; }
      let image = '';
      for (let n = 0; n < 150; n++) {
        await new Promise((r) => setTimeout(r, 4000));
        const g = await getBuild(st.data.id);
        if (!g.ok) { stat('Lost track of the build: ' + ((g.data && g.data.detail) || ('HTTP ' + g.status)), 'bad'); return; }
        if (g.data.state === 'succeeded') { image = g.data.image || ''; break; }
        if (g.data.state === 'failed') { stat('Build failed.\n' + tailLog(g.data.log), 'bad'); return; }
        stat('Building (' + ((n + 1) * 4) + 's)...', 'run');
      }
      if (!image) { stat('The build finished without an image, or took too long. Nothing was deployed.', 'bad'); return; }

      stat('Deploying...', 'run');
      const u = getUser() || {};
      const host = window.location.hostname.replace(/^app\./, '');
      const ct = await createTenant({ name: (s.title || name).slice(0, 60), admin_email: u.email || ('admin@' + host), theme_color: '#22E0FF', subdomain: name, image, container_port: port, health_path: '/', env: {}, database: false, volume_gb: 0, volume_path: '/data', services: [] });
      if (!ct.ok) { stat('Deploy refused: ' + plainErr(ct.data || ct.error) + '\nThe repository was built fine. Fix the cause and press Host again.', 'bad'); return; }
      const lk = await linkSubmission(s.id, name);
      if (!lk.ok) { stat('Deployed as "' + name + '" but recording it failed: ' + ((lk.data && lk.data.detail) || ('HTTP ' + lk.status)) + '\nPress Mark live with this same name.', 'bad'); return; }
      setHs((p) => { const q = { ...p }; delete q[s.id]; return q; });
      setMsg('"' + name + '" is deployed and marked live. Its pod can take a minute to start.');
      load(filter);
    } finally { setBusy(null); }
  };

  return (
    <div className="p-subs">
      <style dangerouslySetInnerHTML={{ __html: CSS }} />
      <LightningRing opacity={0.3} rings={36} seg={170} />
      <div className="veil" />
      <Nav active="Submissions" />
      <div className="wrap">
        <div className="eyebrow"><b>09 /</b>COLLEGE PROJECT SUBMISSIONS</div>
        <h1 className="title">Review queue.</h1>
        <div className="sub">Students propose projects; nothing is hosted until you approve it and host it.</div>
        <div className="tabs">{TABS.map(([k, l]) => <button key={k} className={filter === k ? 'on' : ''} onClick={() => setFilter(k)}>{l}</button>)}<button onClick={() => { window.location.href = '/submissions/audit'; }}>AUDIT LOG</button></div>
        {msg ? <div className="msg">{msg}</div> : null}

        {state === 'loading' && <div className="empty">Loading...</div>}
        {state === 'off' && <div className="empty">Submissions are switched off on this install. Set NEXUS_SUBMISSIONS=on on the backend to enable them.</div>}
        {state === 'denied' && <div className="empty">Admin only.</div>}
        {state === 'error' && <div className="empty">Could not load the queue. This is not a report that it is empty.</div>}
        {state === 'ok' && items && items.length === 0 && <div className="empty">Nothing here.</div>}
        {state === 'ok' && (items || []).map((s) => (
          <div className="item" key={s.id}>
            <div className="hd">
              <div><h3>{s.title}</h3><div className="meta" style={{ marginTop: 4 }}>{s.student_name} · {s.roll_no} · {s.department}{s.guide ? ` · guide: ${s.guide}` : ''}</div></div>
              <span className="badge" style={{ color: COLOR[s.status] || 'var(--dim)' }}>{s.status.replace('_', ' ')}</span>
            </div>
            <div className="desc">{s.description}</div>
            <div className="meta">
              <div><b>Email</b>{s.email}</div>
              <div><b>Repository</b><a href={s.git_url} target="_blank" rel="noreferrer" style={{ color: 'var(--cyan)' }}>{s.git_url}</a>{s.git_ref ? ` (${s.git_ref})` : ''}</div>
              <div><b>Dockerfile</b>{s.dockerfile_found === true ? 'found' : s.dockerfile_found === false ? 'missing' : 'not verified'}{s.port ? `, port ${s.port}` : ', port unknown'}</div>
              {s.stack ? <div><b>Stack</b>{s.stack}</div> : null}
              {s.requested_subdomain ? <div><b>Wants site name</b>{s.requested_subdomain}</div> : null}
              <div><b>Submitted</b>{new Date(s.created_at).toLocaleString()}</div>
              {s.reviewed_by ? <div><b>Reviewed by</b>{s.reviewed_by}</div> : null}
              {s.status === 'live' && s.expires_at ? <div><b>Expires</b>{new Date(s.expires_at).toLocaleDateString()} ({s.days_left} days left)</div> : null}
              {(s.reports || []).length ? (
                <div style={{ gridColumn: '1 / -1' }}>
                  <b>Reports ({s.reports.length})</b>
                  {s.reports.map((r) => (
                    <div key={r.id} style={{ marginTop: 6 }}>
                      {r.reason}{r.contact ? ' (' + r.contact + ')' : ''}{' '}
                      <button className="b ghost" onClick={() => dismissReport(r)}>Dismiss</button>
                    </div>
                  ))}
                </div>
              ) : null}
            </div>
            {s.notes ? <div className="warn">{s.notes}</div> : null}
            {s.review_note ? <div className="note">{s.review_note}</div> : null}

            {(s.status === 'submitted' || s.status === 'needs_changes') && (
              <>
                <textarea placeholder="Note to the student (required for Request changes and Reject)" value={notes[s.id] || ''} onChange={(e) => setNotes({ ...notes, [s.id]: e.target.value })} />
                <div className="acts">
                  <button className="b ok" disabled={busy === s.id} onClick={() => act(s.id, 'approve')}>Approve</button>
                  <button className="b warn2" disabled={busy === s.id} onClick={() => act(s.id, 'changes')}>Request changes</button>
                  <button className="b bad" disabled={busy === s.id} onClick={() => act(s.id, 'reject')}>Reject</button>
                </div>
              </>
            )}
            {s.status === 'approved' && (
              <div className="hostbox">
                One click builds <code>{s.git_url}</code>, deploys it as its own isolated site and marks it live. Set the port the app listens on{s.port ? '' : ' (the Dockerfile has no EXPOSE line)'} and the site name.
                <input className="t" placeholder="port the app listens on, for example 8080" value={ports[s.id] ?? (s.port || '')} onChange={(e) => setPorts({ ...ports, [s.id]: e.target.value })} />
                <input className="t" placeholder="site name used when deploying" value={schemas[s.id] ?? (s.requested_subdomain || slug(s.title))} onChange={(e) => setSchemas({ ...schemas, [s.id]: e.target.value })} />
                <div className="acts">
                  {hs[s.id] ? <div className="hstat" style={{ flexBasis: '100%', color: hs[s.id].kind === 'bad' ? '#ffb4bf' : hs[s.id].kind === 'ok' ? '#86efac' : '#fbbf24' }}>{hs[s.id].text}</div> : null}
                  <button className="b ok" disabled={busy === s.id} onClick={() => hostIt(s)}>{busy === s.id ? 'Working...' : 'Host this project'}</button>
                  <button className="b ghost" disabled={busy === s.id} onClick={() => markLive(s)}>Mark live (already hosted)</button>
                  <button className="b ghost" disabled={busy === s.id} onClick={() => act(s.id, 'archive')}>Archive</button>
                </div>
              </div>
            )}
            {s.status === 'live' && (
              <div className="acts">
                {s.site_exists === false ? <div className="hstat" style={{ flexBasis: '100%', color: '#ffb4bf' }}>This site no longer exists on the platform. Archive this entry.</div> : (s.live_url ? <a className="b ok" style={{ textDecoration: 'none' }} href={s.live_url} target="_blank" rel="noreferrer">Open site</a> : null)}
                {s.site_exists !== false ? (confirmDown === s.id
                  ? <><span className="hstat" style={{ flexBasis: '100%', color: '#ffb4bf' }}>This deletes the site and any data it stored. The student entry is archived.</span><button className="b bad" disabled={busy === s.id} onClick={() => takeDown(s)}>Yes, take it down</button><button className="b ghost" onClick={() => setConfirmDown(null)}>Cancel</button></>
                  : <button className="b bad" disabled={busy === s.id} onClick={() => setConfirmDown(s.id)}>Take down site</button>) : null}
                {s.site_exists !== false ? <button className="b ghost" disabled={busy === s.id} onClick={() => renew(s)}>Renew</button> : null}
                <button className="b ghost" disabled={busy === s.id} onClick={() => act(s.id, 'archive')}>Archive</button>
              </div>
            )}
            {s.status === 'rejected' && <div className="acts"><button className="b ghost" disabled={busy === s.id} onClick={() => act(s.id, 'archive')}>Archive</button></div>}
          </div>
        ))}
      </div>
    </div>
  );
}
