'use client';
import { useEffect, useRef, useState } from 'react';
import Nav from '@/components/Nav';
import LightningRing from '@/components/LightningRing';
import { containersList, containersExec } from '@/lib/api';
import { useRequireSuperAdmin } from '@/lib/guards';

const CSS = `
.p-con .grid{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-top:26px}
@media(max-width:960px){.p-con .grid{grid-template-columns:1fr}}
.p-con .banner{margin-top:14px;font-family:'JetBrains Mono';font-size:11px;padding:8px 12px;border-radius:8px;border:1px solid;display:inline-block}
.p-con .banner.live{color:#4ADE80;border-color:rgba(74,222,128,.3);background:rgba(74,222,128,.05)}
.p-con .banner.demo{color:#FBBF24;border-color:rgba(251,191,36,.3);background:rgba(251,191,36,.05)}

.p-con .panel{background:var(--panel);border:1px solid var(--line);border-radius:16px;backdrop-filter:blur(14px);box-shadow:0 20px 60px rgba(0,0,0,.4)}
.p-con .ph{display:flex;align-items:center;justify-content:space-between;padding:14px 16px;border-bottom:1px solid var(--line)}
.p-con .ph .t{font-family:'JetBrains Mono';font-size:10px;letter-spacing:.14em;color:var(--dim);text-transform:uppercase}.p-con .ph .t b{color:var(--cyan)}
.p-con .ph .cnt{font-family:'JetBrains Mono';font-size:11px;color:var(--cyan)}

.p-con .clist{padding:12px;max-height:560px;overflow:auto}
.p-con .ct{display:flex;align-items:center;gap:12px;padding:13px;border:1px solid var(--line);border-radius:12px;margin-bottom:10px;position:relative;overflow:hidden;
  animation:slidein .4s ease both;background:rgba(0,0,0,.2)}
.p-con .ct::before{content:'';position:absolute;left:0;top:0;bottom:0;width:3px;background:linear-gradient(180deg,#22E0FF,#A855F7)}
.p-con .ct:hover{border-color:rgba(34,224,255,.35)}
.p-con .ct .ico{width:40px;height:40px;border-radius:11px;flex:none;display:grid;place-items:center;font-size:18px;background:linear-gradient(145deg,rgba(34,224,255,.16),rgba(168,85,247,.1));border:1px solid rgba(255,255,255,.08)}
.p-con .ct .mid{flex:1;min-width:0}
.p-con .ct .nm{font-family:'JetBrains Mono';font-size:12.5px;font-weight:600;display:flex;align-items:center;gap:7px}
.p-con .ct .nm .dot{width:7px;height:7px;border-radius:50%;background:var(--green);box-shadow:0 0 8px var(--green);animation:pulse 2s infinite;flex:none}
.p-con .ct .img{font-family:'JetBrains Mono';font-size:10px;color:var(--dim);margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.p-con .ct .bars{display:flex;gap:12px;margin-top:7px}
.p-con .ct .bar{flex:1}
.p-con .ct .bar .bl{font-family:'JetBrains Mono';font-size:8px;color:var(--dim);letter-spacing:.1em}
.p-con .ct .bar .track{height:4px;border-radius:3px;background:rgba(255,255,255,.06);margin-top:3px;overflow:hidden}
.p-con .ct .bar .fill{height:100%;border-radius:3px;transition:width .6s}
.p-con .ct .bar.cpu .fill{background:linear-gradient(90deg,#22E0FF,#38bdf8)}
.p-con .ct .bar.mem .fill{background:linear-gradient(90deg,#A855F7,#c084fc)}
.p-con .ct .r{text-align:right;flex:none}
.p-con .ct .port{font-family:'JetBrains Mono';font-size:10px;color:#bfeaff;max-width:120px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.p-con .ct .st{font-family:'JetBrains Mono';font-size:9px;color:var(--green);margin-top:4px}

.p-con .term{display:flex;flex-direction:column;min-height:540px;overflow:hidden}
.p-con .tbar{display:flex;align-items:center;gap:10px;padding:12px 15px;border-bottom:1px solid var(--line);background:rgba(0,0,0,.35)}
.p-con .dots{display:flex;gap:6px}.p-con .dots i{width:11px;height:11px;border-radius:50%;display:block}
.p-con .dots i:nth-child(1){background:#FF5F57}.p-con .dots i:nth-child(2){background:#FEBC2E}.p-con .dots i:nth-child(3){background:#28C840}
.p-con .tbar .ttl{font-family:'JetBrains Mono';font-size:11px;color:var(--dim)}
.p-con .tbar .safe{margin-left:auto;font-family:'JetBrains Mono';font-size:9px;color:var(--green);border:1px solid rgba(74,222,128,.3);border-radius:100px;padding:3px 9px}
.p-con .tbody{flex:1;overflow:auto;padding:16px;font-family:'JetBrains Mono';font-size:12px;line-height:1.6;color:#cfe0f0}
.p-con .tbody .cmd{color:#fff;margin-top:6px}.p-con .tbody .cmd .p{color:var(--green)}.p-con .tbody .cmd .pp{color:var(--cyan)}
.p-con .tbody pre{white-space:pre;margin:2px 0 8px;overflow-x:auto;color:#9fe6c0}
.p-con .tbody .err{color:#ffc4cd}
.p-con .tbody .d{color:var(--dim)}
.p-con .tin{display:flex;align-items:center;gap:8px;padding:12px 16px;border-top:1px solid var(--line);font-family:'JetBrains Mono';font-size:12px}
.p-con .tin .p{color:var(--green)}.p-con .tin input{flex:1;background:none;border:none;outline:none;color:#fff;font-family:'JetBrains Mono';font-size:12px}
.p-con .chips{display:flex;gap:7px;flex-wrap:wrap;padding:0 16px 14px}
.p-con .chip{font-family:'JetBrains Mono';font-size:10.5px;color:var(--cyan);border:1px solid rgba(34,224,255,.28);border-radius:100px;padding:5px 12px;cursor:pointer;transition:.2s}
.p-con .chip:hover{background:rgba(34,224,255,.1)}

@keyframes slidein{from{opacity:0;transform:translateX(-14px)}to{opacity:1;transform:translateX(0)}}
`;

const ICON = (img) => {
  const s = (img || '').toLowerCase();
  if (s.includes('postgres')) return '\u{1F5C4}\uFE0F';
  if (s.includes('redis')) return '\u26A1';
  if (s.includes('nginx')) return '\u{1F310}';
  if (s.includes('prom')) return '\u{1F4CA}';
  if (s.includes('trivy')) return '\u{1F6E1}\uFE0F';
  if (s.includes('traefik')) return '\u{1F500}';
  if (s.includes('node') || s.includes('front')) return '\u{1F5A5}\uFE0F';
  return '\u{1F4E6}';
};
const pctNum = (s) => { const m = /([\d.]+)%/.exec(s || ''); return m ? Math.min(100, parseFloat(m[1])) : 0; };

export default function ContainersPage() {
  useRequireSuperAdmin();
  const [live, setLive] = useState(false);
  const [containers, setContainers] = useState([]);
  const run = useRef(() => {});

  useEffect(() => {
    const poll = async () => {
      const res = await containersList();
      if (res.ok && res.data) { setLive(res.data.ok); setContainers(res.data.containers || []); }
      else setLive(false);
    };
    poll();
    const iv = setInterval(poll, 4000);

    const tb = document.getElementById('con-tbody');
    const echo = (h) => { const d = document.createElement('div'); d.innerHTML = h; tb.appendChild(d); tb.scrollTop = tb.scrollHeight; };
    run.current = async (v) => {
      const cmd = (v || '').trim(); const inp = document.getElementById('con-input'); if (inp) inp.value = '';
      echo(`<div class="cmd"><span class="p">kubectl</span><span class="pp"></span>$ ${cmd.replace(/</g, '&lt;')}</div>`);
      if (!cmd) return;
      const res = await containersExec(cmd);
      const d = res.data || {};
      if (d.clear) { tb.innerHTML = ''; return; }
      const out = (d.output || res.error || 'no response');
      const cls = d.ok ? 'pre' : 'err';
      if (d.ok) { const pre = document.createElement('pre'); pre.textContent = out; tb.appendChild(pre); }
      else { const e = document.createElement('div'); e.className = 'err'; e.textContent = out; tb.appendChild(e); }
      tb.scrollTop = tb.scrollHeight;
    };

    return () => clearInterval(iv);
  }, []);

  return (
    <div className="p-con">
      <style dangerouslySetInnerHTML={{ __html: CSS }} />
      <LightningRing opacity={0.32} rings={36} seg={170} />
      <div className="veil" />
      <Nav active="Containers" />
      <div className="wrap">
        <div className="eyebrow"><b>04 /</b>CONTAINER TOPOLOGY</div>
        <h1 className="title">Real pods. Read-only shell.</h1>
        <p className="lead">Every card below is a pod from <code>kubectl get pods -A</code> on the cluster. Don't trust the UI \u2014 drop into the shell and ask the cluster yourself.</p>
        <div className={'banner ' + (live ? 'live' : 'demo')}>{live ? '\u25CF live \u00b7 real pods from kubectl' : '\u25CF waiting for backend /api/containers/list\u2026'}</div>

        <div className="grid">
          <div className="panel">
            <div className="ph"><div className="t">PODS \u00b7 <b>kubectl get pods -A</b></div><div className="cnt">{containers.length} live</div></div>
            <div className="clist">
              {containers.length === 0 && <div style={{ color: 'var(--dim)', fontFamily: 'JetBrains Mono', fontSize: 12, padding: 18 }}>No containers reported yet.</div>}
              {containers.map((c, i) => (
                <div className="ct" key={c.id || c.name} style={{ animationDelay: (i * 0.05) + 's' }}>
                  <div className="ico">{ICON(c.image)}</div>
                  <div className="mid">
                    <div className="nm"><span className="dot" />{c.name}</div>
                    <div className="img">{c.image}</div>
                    <div className="bars">
                      <div className="bar cpu"><div className="bl">CPU {c.cpu}{c.cpu_pct == null ? ' · no limit set' : ' · ' + c.cpu_pct + '% of limit'}</div><div className="track"><div className="fill" style={{ width: (c.cpu_pct || 0) + '%' }} /></div></div>
                      <div className="bar mem"><div className="bl">MEM {c.memuse}{c.mem_pct == null ? ' · no limit set' : ' · ' + c.mem_pct + '% of limit'}</div><div className="track"><div className="fill" style={{ width: (c.mem_pct || 0) + '%' }} /></div></div>
                    </div>
                  </div>
                  <div className="r"><div className="port">{c.ports}</div><div className="st">{c.status}</div></div>
                </div>
              ))}
            </div>
          </div>

          <div className="panel term">
            <div className="tbar"><div className="dots"><i /><i /><i /></div><div className="ttl">kubectl \u00b7 read-only</div><div className="safe">READ-ONLY</div></div>
            <div className="tbody" id="con-tbody">
              <div className="d">NEXUS Shell \u00b7 real commands, read-only safety.</div>
              <div className="d">Type <span style={{ color: '#22E0FF' }}>help</span> for allowed commands.</div>
            </div>
            <div className="tin"><span className="p">kubectl$</span>
              <input id="con-input" autoComplete="off" spellCheck="false" placeholder="kubectl get pods -A, kubectl top nodes, help" onKeyDown={(e) => { if (e.key === 'Enter') run.current(e.currentTarget.value); }} /></div>
            <div className="chips">
              {['kubectl get pods -A', 'kubectl get nodes', 'kubectl top nodes', 'kubectl get hpa -A', 'help'].map((c) => (
                <div className="chip" key={c} onClick={() => run.current(c)}>\u25B8 {c}</div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
