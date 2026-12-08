'use client';
import { useEffect, useState } from 'react';
import OrcaLogo from '@/components/OrcaLogo';
import { getShowcase } from '@/lib/api';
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
`;

export default function ShowcasePage() {
  const [state, setState] = useState('loading'); // loading | ok | off | error
  const [items, setItems] = useState([]);
  useEffect(() => {
    (async () => {
      const r = await getShowcase();
      if (r.ok && Array.isArray(r.data)) { setItems(r.data); setState('ok'); }
      else if (r.status === 404) setState('off');
      else setState('error');
    })();
  }, []);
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
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
