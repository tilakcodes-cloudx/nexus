'use client';
import { useEffect, useRef, useState } from 'react';
import Nav from '@/components/Nav';
import LightningRing from '@/components/LightningRing';
import { infraMetrics, killPod, surgeTenant, scaleTenant } from '@/lib/api';
import { useRequireSuperAdmin } from '@/lib/guards';

const CSS = `
.p-inf .head{display:flex;align-items:flex-end;justify-content:space-between;gap:20px;flex-wrap:wrap}
.p-inf .toolbar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:18px;padding:13px 15px;background:var(--panel);border:1px solid var(--line);border-radius:14px;backdrop-filter:blur(14px)}
.p-inf .toolbar .grp{display:flex;gap:8px;align-items:center}
.p-inf .toolbar .sep{width:1px;height:26px;background:var(--line);margin:0 3px}
.p-inf .abtn{font-family:'Inter';font-weight:600;font-size:13px;padding:11px 16px;border-radius:10px;cursor:pointer;border:1px solid var(--line);background:var(--glass);color:#e6ebf3;display:inline-flex;align-items:center;gap:7px;transition:.25s;white-space:nowrap}
.p-inf .abtn:hover:not(:disabled){border-color:rgba(34,224,255,.4);transform:translateY(-2px)}
.p-inf .abtn.kill{border-color:rgba(244,63,94,.4);color:#ffc4cd}.p-inf .abtn.kill:hover{border-color:var(--red);background:rgba(244,63,94,.1)}
.p-inf .abtn.surge{background:linear-gradient(100deg,#22E0FF,#A855F7);color:#06121C;border:none;box-shadow:0 8px 24px rgba(120,220,255,.24)}
.p-inf .abtn.assign{background:linear-gradient(100deg,#4ADE80,#22E0FF);color:#06121C;border:none}
.p-inf select.tsel,.p-inf input.num{font-family:'JetBrains Mono';font-size:12px;color:#bfeaff;background:rgba(0,0,0,.4);border:1px solid var(--line);border-radius:9px;padding:10px 11px;outline:none}
.p-inf input.num{width:60px;text-align:center}
.p-inf .lbl{font-family:'JetBrains Mono';font-size:9px;letter-spacing:.14em;color:var(--dim);text-transform:uppercase}
.p-inf .banner{margin-top:14px;font-family:'JetBrains Mono';font-size:11px;padding:8px 12px;border-radius:8px;border:1px solid;display:inline-block}
.p-inf .banner.live{color:#4ADE80;border-color:rgba(74,222,128,.3);background:rgba(74,222,128,.05)}
.p-inf .banner.demo{color:#FBBF24;border-color:rgba(251,191,36,.3);background:rgba(251,191,36,.05)}

/* ===== LIVE TRAFFIC hero chart ===== */
.p-inf .traffic{margin-top:18px;background:linear-gradient(180deg,rgba(10,14,24,.7),rgba(10,14,24,.4));border:1px solid var(--line);border-radius:18px;padding:20px 22px;backdrop-filter:blur(14px);position:relative;overflow:hidden}
.p-inf .traffic .thead{display:flex;align-items:center;justify-content:space-between;margin-bottom:6px}
.p-inf .traffic .tt{font-family:'JetBrains Mono';font-size:11px;letter-spacing:.14em;color:var(--dim);text-transform:uppercase}
.p-inf .traffic .tt b{color:var(--amber);font-size:9px;border:1px solid rgba(251,191,36,.3);padding:2px 7px;border-radius:100px;margin-left:8px;letter-spacing:.1em}
.p-inf .traffic .rps{font-family:'JetBrains Mono';font-weight:700;font-size:30px;color:#22E0FF;transition:color .3s;letter-spacing:-.01em}
.p-inf .traffic .rps small{font-size:13px;color:var(--dim);font-weight:400;margin-left:4px}
.p-inf .traffic svg{width:100%;height:120px;display:block;margin-top:4px}

/* ===== stat strip ===== */
.p-inf .stats{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:16px}
@media(max-width:820px){.p-inf .stats{grid-template-columns:repeat(3,1fr)}}
.p-inf .stat{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:15px 16px;backdrop-filter:blur(14px);display:flex;align-items:center;justify-content:space-between}
.p-inf .stat .lab{font-family:'JetBrains Mono';font-size:9.5px;letter-spacing:.14em;color:var(--dim);text-transform:uppercase}
.p-inf .stat .val{font-weight:800;font-size:26px;letter-spacing:-.02em;transition:color .4s}
.p-inf .stat .val small{font-size:13px;color:var(--dim);font-weight:600}

/* ===== tenant clusters w/ orbs ===== */
.p-inf .clusters{margin-top:20px;display:grid;grid-template-columns:1fr 1fr;gap:18px}
@media(max-width:900px){.p-inf .clusters{grid-template-columns:1fr}}
.p-inf .cluster{background:radial-gradient(120% 120% at 50% 0%,rgba(34,224,255,.05),rgba(10,14,24,.5));border:1px solid var(--line);border-radius:18px;padding:20px;backdrop-filter:blur(14px);transition:.4s;position:relative;overflow:hidden}
.p-inf .cluster.surging{border-color:rgba(34,224,255,.55);box-shadow:0 0 40px rgba(34,224,255,.18)}
.p-inf .cluster .ch{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px}
.p-inf .cluster .cl{display:flex;align-items:center;gap:11px}
.p-inf .cluster .logo{width:38px;height:38px;border-radius:10px;display:grid;place-items:center;font-size:18px;flex:none;border:1px solid rgba(255,255,255,.12);background:rgba(34,224,255,.1)}
.p-inf .cluster .nm{font-weight:700;font-size:17px;text-transform:capitalize}
.p-inf .cluster .sub{font-family:'JetBrains Mono';font-size:10px;color:var(--dim);margin-top:1px}
.p-inf .cluster .cnt{font-family:'JetBrains Mono';font-size:12px;color:var(--cyan);font-weight:500}
.p-inf .hint{font-family:'JetBrains Mono';font-size:9px;color:var(--dim2);text-align:center;margin-top:2px}
.p-inf .orbfield{display:flex;flex-wrap:wrap;gap:20px;align-items:center;justify-content:center;min-height:150px;padding:20px 8px 8px}

.p-inf .orbwrap{width:56px;height:56px;position:relative;animation:float var(--dur) ease-in-out var(--delay) infinite}
.p-inf .orb{width:56px;height:56px;border-radius:50%;position:relative;cursor:pointer;
  background:radial-gradient(circle at 34% 30%,#d6faff,#22E0FF 46%,#0b6f8f 100%);
  box-shadow:0 0 22px rgba(34,224,255,.65),inset 0 0 14px rgba(255,255,255,.35);transition:transform .2s}
.p-inf .orb:hover{transform:scale(1.12)}
.p-inf .orb::before{content:'';position:absolute;inset:-7px;border-radius:50%;border:1px solid rgba(34,224,255,.45);animation:orbring 2.6s ease-out infinite}
.p-inf .orb .lbl2{position:absolute;left:50%;top:calc(100% + 6px);transform:translateX(-50%);font-family:'JetBrains Mono';font-size:8px;color:var(--dim);white-space:nowrap;pointer-events:none}
.p-inf .orb .kx{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);font-size:12px;opacity:0;transition:.2s;pointer-events:none;color:#fff;text-shadow:0 0 6px #000}
.p-inf .orb:hover .kx{opacity:1}
.p-inf .orb.born{animation:birthpop .7s cubic-bezier(.2,1.4,.4,1)}
.p-inf .orb.dying{animation:die .85s forwards;pointer-events:none;
  background:radial-gradient(circle at 34% 30%,#ffd0d6,#F43F5E 46%,#7a1224 100%);
  box-shadow:0 0 34px rgba(244,63,94,.9)}
.p-inf .shard{position:absolute;left:50%;top:50%;width:6px;height:6px;margin:-3px;border-radius:50%;background:#ff5d70;box-shadow:0 0 8px #F43F5E;transform:rotate(var(--a)) translateY(0);animation:shard .85s ease-out forwards}

@keyframes float{0%,100%{transform:translate(0,0)}25%{transform:translate(var(--dx),calc(var(--dy)*-1))}50%{transform:translate(calc(var(--dx)*-1),var(--dy))}75%{transform:translate(calc(var(--dx)*.6),calc(var(--dy)*.6))}}
@keyframes orbring{0%{transform:scale(.85);opacity:.7}100%{transform:scale(1.6);opacity:0}}
@keyframes birthpop{0%{transform:scale(0);filter:brightness(3.5)}55%{transform:scale(1.3);filter:brightness(2)}100%{transform:scale(1);filter:brightness(1)}}
@keyframes die{0%{transform:scale(1)}25%{transform:scale(1.35);filter:brightness(1.8)}100%{transform:scale(.15);opacity:0;filter:blur(5px)}}
@keyframes shard{to{transform:rotate(var(--a)) translateY(-46px);opacity:0}}

.p-inf .log{margin-top:20px;background:var(--panel);border:1px solid var(--line);border-radius:16px;backdrop-filter:blur(14px);display:flex;flex-direction:column;min-height:150px;max-height:200px}
.p-inf .log .lh{display:flex;align-items:center;justify-content:space-between;padding:12px 16px;border-bottom:1px solid var(--line)}
.p-inf .log .lh .t{font-family:'JetBrains Mono';font-size:10px;letter-spacing:.1em;color:var(--dim)}.p-inf .log .lh .t b{color:var(--cyan)}
.p-inf .log .lh .live{font-family:'JetBrains Mono';font-size:9px;color:var(--green);display:flex;align-items:center;gap:5px}
.p-inf .log .lh .live i{width:6px;height:6px;border-radius:50%;background:var(--green);box-shadow:0 0 8px var(--green);animation:pulse 1.4s infinite}
.p-inf .log .body{flex:1;overflow:auto;padding:12px 16px;font-family:'JetBrains Mono';font-size:11px;line-height:1.85;color:#9fb2c9}
.p-inf .log .body .l{animation:fadeIn .3s}.p-inf .log .g{color:var(--green)}.p-inf .log .c{color:var(--cyan)}.p-inf .log .v{color:var(--violet)}.p-inf .log .a{color:var(--amber)}.p-inf .log .r{color:var(--red)}.p-inf .log .d{color:var(--dim2)}
`;

const LOGOS = ['\u{1F3E2}','\u{1F6E1}\uFE0F','\u{1F680}','\u2699\uFE0F','\u{1F9EC}','\u{1F512}','\u{1F310}','\u26A1'];
const logoFor = (s) => LOGOS[(s.charCodeAt(0) + s.length) % LOGOS.length];
const hash = (s) => { let h = 0; for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) & 0xffff; return h; };
const orbStyle = (name) => {
  const h = hash(name);
  const dx = 6 + (h % 10), dy = 5 + ((h >> 3) % 9), dur = 5 + (h % 5), delay = (h % 20) / 10;
  return { '--dx': dx + 'px', '--dy': dy + 'px', '--dur': dur + 's', '--delay': delay + 's' };
};

export default function InfrastructurePage() {
  useRequireSuperAdmin();
  const [live, setLive] = useState(false);
  const [clusters, setClusters] = useState([]);
  const [tenantOptions, setTenantOptions] = useState([]);
  const [surgeTarget, setSurgeTarget] = useState('');
  const [assignTarget, setAssignTarget] = useState('');
  const [assignN, setAssignN] = useState(4);
  const api = useRef({});
  const surgingRef = useRef(null);
  const clusterRef = useRef({}); // schema -> { namespace, orbs:{name:{cpu,mem,phase}} }

  useEffect(() => {
    let firstRender = true;
    const log = (h) => { const b = document.getElementById('inf-log'); if (!b) return; if (b.firstChild?.classList?.contains('ph')) b.innerHTML = ''; const d = document.createElement('div'); d.className = 'l'; d.innerHTML = '<span class="d">' + new Date().toLocaleTimeString() + '</span> ' + h; b.appendChild(d); b.scrollTop = b.scrollHeight; };

    const syncState = () => {
      const arr = Object.entries(clusterRef.current).map(([schema, c]) => ({
        schema, namespace: c.namespace,
        orbs: Object.entries(c.orbs).map(([name, o]) => ({ name, ...o })),
      })).sort((a, b) => a.schema.localeCompare(b.schema));
      setClusters(arr);
    };

    const reconcile = (m) => {
      const tenants = m.tenants || [];
      const seenSchemas = new Set();
      tenants.forEach((t) => {
        seenSchemas.add(t.schema);
        const c = clusterRef.current[t.schema] || (clusterRef.current[t.schema] = { namespace: t.namespace, orbs: {} });
        c.namespace = t.namespace;
        const liveNames = new Set(t.pods.filter((p) => p.status !== 'Failed').map((p) => p.name));
        // add / update
        t.pods.forEach((p) => {
          if (p.status === 'Failed') return;
          const existing = c.orbs[p.name];
          if (!existing) {
            c.orbs[p.name] = { cpu: p.cpu, mem: p.mem, phase: firstRender ? 'live' : 'born' };
            if (!firstRender) setTimeout(() => { if (c.orbs[p.name]) { c.orbs[p.name].phase = 'live'; syncState(); } }, 700);
          } else if (existing.phase !== 'dying') {
            existing.cpu = p.cpu; existing.mem = p.mem;
          }
        });
        // remove missing (that we didn't already mark dying via click)
        Object.keys(c.orbs).forEach((name) => {
          if (!liveNames.has(name) && c.orbs[name].phase !== 'dying') {
            c.orbs[name].phase = 'dying';
            setTimeout(() => { if (c.orbs[name]) { delete c.orbs[name]; syncState(); } }, 850);
          }
        });
      });
      // drop clusters whose namespace vanished
      Object.keys(clusterRef.current).forEach((s) => { if (!seenSchemas.has(s)) delete clusterRef.current[s]; });
      firstRender = false;
      syncState();
    };

    const setv = (id, v) => { const e = document.getElementById(id); if (e) e.innerHTML = v; };
    let lastMetrics = { tenants: [] };
    const poll = async () => {
      const res = await infraMetrics();
      const m = (res.ok && res.data) ? res.data : { cpu_pct: 0, mem_pct: 0, pods_running: 0, nodes_ready: 0, tenants: [] };
      lastMetrics = m; setLive(res.ok);
      if (res.ok && m.tenants) setTenantOptions(m.tenants.map((t) => t.schema));
      setv('vCpu', Math.round(m.cpu_pct) + '<small>%</small>'); setv('vMem', Math.round(m.mem_pct) + '<small>%</small>'); setv('vPods', m.pods_running);
      const vc = document.getElementById('vCpu'); if (vc) vc.style.color = m.cpu_pct > 50 ? '#F43F5E' : '#22E0FF';
      reconcile(m);
    };
    poll();
    const iv = setInterval(poll, 3000);

    // ===== animated Requests/sec line (illustrative) =====
    let rps = 180, target = 180; const rhist = []; for (let i = 0; i < 60; i++) rhist.push(180);
    const drawRps = () => {
      const svg = document.getElementById('rpsChart'); if (!svg) return;
      const w = svg.clientWidth || 600, h = 120, mx = Math.max(...rhist, 1000) * 1.1;
      const pts = rhist.map((v, i) => `${(i / (rhist.length - 1)) * w},${h - (v / mx) * h}`).join(' ');
      const lastX = w, lastY = h - (rhist[rhist.length - 1] / mx) * h;
      svg.innerHTML = `<defs><linearGradient id="rpsf" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#22E0FF" stop-opacity=".45"/><stop offset="1" stop-color="#A855F7" stop-opacity="0"/></linearGradient><linearGradient id="rpsl" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#22E0FF"/><stop offset="1" stop-color="#A855F7"/></linearGradient></defs><polygon points="0,${h} ${pts} ${w},${h}" fill="url(#rpsf)"/><polyline points="${pts}" fill="none" stroke="url(#rpsl)" stroke-width="2.5"/><circle cx="${lastX}" cy="${lastY}" r="4" fill="#22E0FF"><animate attributeName="r" values="4;7;4" dur="1.2s" repeatCount="indefinite"/></circle>`;
    };
    const rpsTick = () => {
      rps += (target - rps) * 0.08 + (Math.random() - 0.5) * (target > 1000 ? 260 : 40);
      rps = Math.max(60, rps);
      rhist.push(rps); if (rhist.length > 60) rhist.shift();
      const el = document.getElementById('rpsVal'); if (el && el.childNodes[0]) { el.childNodes[0].nodeValue = Math.round(rps).toLocaleString(); el.style.color = rps > 1500 ? '#F43F5E' : '#22E0FF'; }
      drawRps();
    };
    const riv = setInterval(rpsTick, 200); rpsTick();

    const doKill = async (schema, ns, pod) => {
      const c = clusterRef.current[schema]; if (c && c.orbs[pod]) { c.orbs[pod].phase = 'dying'; syncState(); }
      log(`<span class="r">\u2715 kubectl delete pod</span> -n ${ns} <span class="c">${pod}</span>`);
      const res = await killPod(ns, pod);
      if (res.ok) { log('<span class="v">scheduler</span> detected missing replica \u00b7 recreating\u2026'); setTimeout(() => { poll(); log('<span class="g">\u2713 self-healed</span> \u00b7 Kubernetes rebuilt the pod <span class="d">\u2014 not me</span>'); }, 2400); }
      else { if (c && c.orbs[pod]) { c.orbs[pod].phase = 'live'; syncState(); } log('<span class="r">kill failed</span> \u00b7 ' + (res.error || 'error')); }
    };
    api.current.killOne = doKill;
    api.current.killRandom = () => {
      const all = [];
      Object.entries(clusterRef.current).forEach(([schema, c]) => Object.entries(c.orbs).forEach(([name, o]) => { if (o.phase !== 'dying') all.push({ schema, ns: c.namespace, name }); }));
      if (!all.length) { log('<span class="a">no pods to kill \u2014 deploy a tenant first</span>'); return; }
      const t = all[Math.floor(Math.random() * all.length)]; doKill(t.schema, t.ns, t.name);
    };
    api.current.surge = async (schema) => {
      if (!schema) { log('<span class="a">pick a tenant to surge first</span>'); return; }
      surgingRef.current = schema; syncState();
      target = 5200;
      log(`<span class="c">\u26A1 launching load generator</span> against <span class="v">${schema}</span>-svc \u00b7 real traffic + requests climbing`);
      const res = await surgeTenant(schema, 70);
      if (res.ok) { log('<span class="a">\u25B2 traffic flooding in</span> \u00b7 CPU rising \u2192 HPA will spawn pods (~30-60s)'); setTimeout(() => { surgingRef.current = null; target = 180; syncState(); log('<span class="g">\u2713 surge ended</span> \u00b7 requests fall \u00b7 HPA scales back to 2'); }, 75000); }
      else { surgingRef.current = null; target = 180; log('<span class="r">surge failed</span> \u00b7 ' + (res.error || 'error')); }
    };
    api.current.assign = async (schema, n) => {
      if (!schema) { log('<span class="a">pick a company to assign pods to</span>'); return; }
      log(`<span class="c">\u2795 assigning ${n} pods</span> to <span class="v">${schema}</span> \u00b7 raising capacity`);
      const res = await scaleTenant(schema, n);
      if (res.ok) { log(`<span class="g">\u2713 ${schema} now holds ${n} pods</span> \u00b7 capacity guaranteed`); setTimeout(poll, 700); }
      else { log('<span class="r">assign failed</span> \u00b7 ' + (res.error || (res.data && res.data.error) || 'error')); }
    };

    return () => { clearInterval(iv); clearInterval(riv); };
  }, []);

  return (
    <div className="p-inf">
      <style dangerouslySetInnerHTML={{ __html: CSS }} />
      <LightningRing opacity={0.3} rings={36} seg={170} />
      <div className="veil" />
      <Nav active="Infrastructure" />
      <div className="wrap">
        <div className="head"><div><div className="eyebrow"><b>03 /</b>INFRASTRUCTURE COMMAND CENTER</div><h1 className="title">Living cluster.</h1></div></div>

        <div className="toolbar">
          <div className="grp"><span className="lbl">Surge</span>
            <select className="tsel" value={surgeTarget} onChange={(e) => setSurgeTarget(e.target.value)}><option value="">tenant…</option>{tenantOptions.map((s) => <option key={s} value={s}>{s}</option>)}</select>
            <button className="abtn surge" onClick={() => api.current.surge?.(surgeTarget)}>\u26A1 Surge</button>
          </div>
          <div className="sep" />
          <div className="grp"><span className="lbl">Assign pods</span>
            <select className="tsel" value={assignTarget} onChange={(e) => setAssignTarget(e.target.value)}><option value="">company…</option>{tenantOptions.map((s) => <option key={s} value={s}>{s}</option>)}</select>
            <input className="num" type="number" min="1" max="20" value={assignN} onChange={(e) => setAssignN(Math.max(1, Math.min(20, +e.target.value || 1)))} />
            <button className="abtn assign" onClick={() => api.current.assign?.(assignTarget, assignN)}>\u2795 Assign</button>
          </div>
          <div className="sep" />
          <button className="abtn kill" onClick={() => api.current.killRandom?.()}>\u2715 Kill random pod</button>
        </div>

        <div className={'banner ' + (live ? 'live' : 'demo')}>{live ? '\u25CF live \u00b7 real cluster \u00b7 orbs are real pods' : '\u25CF demo mode \u00b7 backend not reachable yet'}</div>

        <div className="traffic">
          <div className="thead"><div className="tt">LIVE TRAFFIC \u00b7 requests / sec<b>SIMULATED</b></div><div className="rps" id="rpsVal">180<small>req/s</small></div></div>
          <svg id="rpsChart" preserveAspectRatio="none" />
        </div>

        <div className="stats">
          <div className="stat"><div className="lab">Cluster CPU</div><div className="val" id="vCpu" style={{ color: '#22E0FF' }}>0<small>%</small></div></div>
          <div className="stat"><div className="lab">Cluster Memory</div><div className="val" id="vMem" style={{ color: '#A855F7' }}>0<small>%</small></div></div>
          <div className="stat"><div className="lab">Pods running</div><div className="val" id="vPods" style={{ color: '#4ADE80' }}>0</div></div>
        </div>

        <div className="clusters">
          {clusters.length === 0 && <div style={{ color: 'var(--dim)', fontFamily: 'JetBrains Mono', fontSize: 12, padding: 20 }}>No tenants yet. Deploy one on the Tenants page.</div>}
          {clusters.map((c) => {
            const running = c.orbs.filter((o) => o.phase !== 'dying').length;
            return (
              <div className={'cluster' + (surgingRef.current === c.schema ? ' surging' : '')} key={c.schema}>
                <div className="ch"><div className="cl"><div className="logo">{logoFor(c.schema)}</div><div><div className="nm">{c.schema}</div><div className="sub">{c.namespace}</div></div></div><div className="cnt">{running} pod{running !== 1 ? 's' : ''}</div></div>
                <div className="orbfield">
                  {c.orbs.map((o) => (
                    <div className="orbwrap" style={orbStyle(o.name)} key={o.name}>
                      <div className={'orb ' + o.phase} onClick={() => o.phase !== 'dying' && api.current.killOne(c.schema, c.namespace, o.name)} title={o.name}>
                        <span className="kx">\u2715</span>
                        <span className="lbl2">{o.cpu !== '-' ? o.cpu : ''}</span>
                        {o.phase === 'dying' && [0, 1, 2, 3, 4, 5, 6, 7].map((i) => <span className="shard" key={i} style={{ '--a': i * 45 + 'deg' }} />)}
                      </div>
                    </div>
                  ))}
                </div>
                <div className="hint">tap an orb to kill it \u00b7 watch it self-heal</div>
              </div>
            );
          })}
        </div>

        <div className="log">
          <div className="lh"><div className="t">CLUSTER LOG // <b>kubectl + hpa + scheduler</b></div><div className="live"><i />LIVE</div></div>
          <div className="body" id="inf-log"><div className="l d ph">Real cluster \u00b7 surge, assign, or tap an orb to kill a pod.</div></div>
        </div>
      </div>
    </div>
  );
}
