'use client';
import { useEffect, useState } from 'react';
import OrcaLogo from '@/components/OrcaLogo';
import { getShowcase, reportSite } from '@/lib/api';
import { STU_CSS } from '../submit/ui';

const EXTRA = `
.p-stu .in.wide{max-width:1100px}
.p-stu .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px;margin-top:22px}
.p-stu .sc{border:1px solid var(--line);background:var(--glass);border-radius:16px;padding:18px 20px;display:flex;flex-direction:column;gap:8px;backdrop-filter:blur(14px)}
.p-stu .sc h3{font-size:18px;font-weight:700}
.p-stu .sc .by{font-family:'JetBrains Mono';font-size:11px;letter-spacing:.06em;color:var(--dim)}
.p-stu .sc .ds{font-size:14px;line-height:1.6;color:#d4dbe8;flex:1;white-space:pre-wrap;word-break:break-word}
.p-stu .sc .chip{align-self:flex-start;font-family:'JetBrains Mono';font-size:10px;letter-spacing:.1em;padding:3px 9px;border-radius:999px;border:1px solid var(--line);color:var(--cyan)}
.p-stu .sc a.visit{align-self:flex-start;text-decoration:none;font-weight:700;font-size:13px;padding:9px 16px;border-radius:10px;color:#001018;background:linear-gradient(100deg,#22E0FF,#A855F7)}
.p-stu .empty{margin-top:26px;padding:40px;text-align:center;color:var(--dim);border:1px dashed var(--line);border-radius:16px}
.p-stu .sc button.rp{align-self:flex-start;background:none;border:0;color:var(--dim);font-size:12px;cursor:pointer;text-decoration:underline;padding:0}
.p-stu .sc .rf{display:flex;flex-direction:column;gap:8px;position:relative}
.p-stu .sc .rf textarea,.p-stu .sc .rf input{background:#0b1220;border:1px solid var(--line);border-radius:8px;color:#e6ecf5;padding:8px 10px;font-size:13px;font-family:inherit}
.p-stu .sc .rf .hp{position:absolute;left:-9999px;opacity:0;height:0}
.p-stu .sc .rf .row{display:flex;gap:14px;align-items:center}
.p-stu .sc .rf .msg{font-size:12px;color:var(--dim)}
`;

export default function ShowcasePage() {
  const [state, setState] = useState('loading'); // loading | ok | off | error
  const [items, setItems] = useState([]);
  const [rep, setRep] = useState(null); // site being reported
  const [reason, setReason] = useState('');
  const [contact, setContact] = useState('');
  const [hp, setHp] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    (async () => {
      const r = await getShowcase();
      if (r.ok && Array.isArray(r.data)) { setItems(r.data); setState('ok'); }
      else if (r.status === 404) setState('off');
      else setState('error');
    })();
  }, []);
  const send = async () => {
    if (busy) return;
    setBusy(true); setNote('');
    const r = await reportSite({ site: rep, reason, contact, website: hp });
    setBusy(false);
    if (r.ok) {
      setNote('Thank you. The admin will look at it.');
      setReason(''); setContact('');
      setTimeout(() => { setRep(null); setNote(''); }, 2500);
    } else {
      setNote((r.data && (r.data.reason || r.data.detail)) || 'Could not send. Try again in a minute.');
    }
  };

  return (
    <div className="p-stu">
      <style dangerouslySetInnerHTML={{ __html: STU_CSS + EXTRA }} />
      <div className="in wide">
        <div className="top"><OrcaLogo size={34} /><div><div className="t1">NEXUS // COLLEGE HOSTING</div><div className="t2">Student showcase</div></div></div>
        <h1>Student projects, live.</h1>
        <p className="lead">Projects built by students and hosted here. <a href="/submit">Submit yours</a> · <a href="/submit/rules">Hosting guide</a></p>
        {state === 'loading' && <div className="empty">Loading...</div>}
        {state === 'off' && <div className="empty">The showcase is not enabled on this site.</div>}
        {state === 'error' && <div className="empty">Could not load the projects. Try again in a minute.</div>}
        {state === 'ok' && items.length === 0 && <div className="empty">No projects are live yet.</div>}
        {state === 'ok' && items.length > 0 && (
          <div className="grid">
            {items.map((p) => (
              <div className="sc" key={p.live_url}>
                <h3>{p.title}</h3>
                <div className="by">{p.student_name}{p.department ? ' · ' + p.department : ''}</div>
                <div className="ds">{p.description}</div>
                {p.stack ? <span className="chip">{p.stack}</span> : null}
                <a className="visit" href={p.live_url} target="_blank" rel="noreferrer">Open site</a>
                {rep === p.site ? (
                  <div className="rf">
                    <textarea rows={3} maxLength={500} placeholder="What is wrong with this site? (10 to 500 characters)" value={reason} onChange={(e) => setReason(e.target.value)} />
                    <input maxLength={200} placeholder="Your email or phone (optional)" value={contact} onChange={(e) => setContact(e.target.value)} />
                    <input className="hp" tabIndex={-1} autoComplete="off" aria-hidden="true" value={hp} onChange={(e) => setHp(e.target.value)} />
                    <div className="row">
                      <button className="rp" onClick={send} disabled={busy}>Send report</button>
                      <button className="rp" onClick={() => { setRep(null); setNote(''); }}>Cancel</button>
                    </div>
                    {note ? <div className="msg">{note}</div> : null}
                  </div>
                ) : <button className="rp" onClick={() => { setRep(p.site); setNote(''); }}>Report this site</button>}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
