'use client';
import { useEffect, useRef, useState } from 'react';
import Nav from '@/components/Nav';
import LightningRing from '@/components/LightningRing';
import { nodesList, cordonNode, drainNode } from '@/lib/api';
import { useRequireSuperAdmin } from '@/lib/guards';

const CSS = `
.p-nod .banner{margin-top:14px;font-family:'JetBrains Mono';font-size:11px;padding:8px 12px;border-radius:8px;border:1px solid;display:inline-block}
.p-nod .banner.live{color:#4ADE80;border-color:rgba(74,222,128,.3);background:rgba(74,222,128,.05)}
.p-nod .banner.demo{color:#FBBF24;border-color:rgba(251,191,36,.3);background:rgba(251,191,36,.05)}
.p-nod .note{margin-top:14px;background:linear-gradient(100deg,rgba(34,224,255,.06),rgba(168,85,247,.05));border:1px solid rgba(34,224,255,.2);border-radius:14px;padding:16px 18px;display:flex;gap:14px;align-items:flex-start}
.p-nod .note .ic{font-size:20px;flex:none}
.p-nod .note .t{font-weight:600;font-size:14px;margin-bottom:4px}
.p-nod .note .p{color:var(--dim);font-size:12.5px;line-height:1.6}.p-nod .note .p b{color:#bfeaff;font-weight:500}

/* cluster boundary */
.p-nod .clusterwrap{margin-top:22px;position:relative;border:1.5px dashed rgba(34,224,255,.3);border-radius:20px;padding:22px 20px 26px}
.p-nod .clusterwrap::before{content:'KUBERNETES CLUSTER \u00b7 nexus';position:absolute;top:-9px;left:22px;background:#05070e;padding:0 10px;font-family:'JetBrains Mono';font-size:9px;letter-spacing:.16em;color:var(--cyan)}
.p-nod .nodegrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:18px}

.p-nod .node{background:radial-gradient(120% 120% at 50% 0%,rgba(34,224,255,.06),rgba(10,14,24,.55));border:1px solid var(--line);border-radius:18px;padding:20px;backdrop-filter:blur(14px);transition:.4s;position:relative;overflow:hidden}
.p-nod .node.cordoned{border-color:rgba(251,191,36,.5)}
.p-nod .node.notready{border-color:rgba(244,63,94,.5);opacity:.7}
.p-nod .node .top{display:flex;align-items:flex-start;justify-content:space-between;margin-bottom:14px}
.p-nod .node .dev{width:64px;height:56px;display:grid;place-items:center}
.p-nod .node .dev svg{width:100%;height:100%;filter:drop-shadow(0 0 14px rgba(34,224,255,.3))}
.p-nod .node .badge{font-family:'JetBrains Mono';font-size:9px;letter-spacing:.1em;padding:4px 9px;border-radius:100px;display:inline-flex;align-items:center;gap:5px}
.p-nod .node .badge i{width:5px;height:5px;border-radius:50%}
.p-nod .node .badge.ready{color:var(--green);border:1px solid rgba(74,222,128,.35)}.p-nod .node .badge.ready i{background:var(--green);box-shadow:0 0 6px var(--green)}
.p-nod .node .badge.cord{color:var(--amber);border:1px solid rgba(251,191,36,.4)}.p-nod .node .badge.cord i{background:var(--amber)}
.p-nod .node .badge.nr{color:var(--red);border:1px solid rgba(244,63,94,.4)}.p-nod .node .badge.nr i{background:var(--red)}
.p-nod .node .nm{font-weight:700;font-size:17px}
.p-nod .node .meta{font-family:'JetBrains Mono';font-size:10px;color:var(--dim);margin-top:2px}
.p-nod .kpis{display:flex;gap:18px;margin:14px 0}
.p-nod .kpi .k{font-family:'JetBrains Mono';font-size:9px;letter-spacing:.12em;color:var(--dim);text-transform:uppercase}
.p-nod .kpi .v{font-weight:700;font-size:16px;margin-top:2px}
.p-nod .podwrap{display:flex;flex-wrap:wrap;gap:9px;min-height:56px;margin:10px 0 14px}
.p-nod .orb{width:30px;height:30px;border-radius:50%;position:relative;
  background:radial-gradient(circle at 34% 30%,#d6faff,#22E0FF 46%,#0b6f8f 100%);box-shadow:0 0 12px rgba(34,224,255,.55);animation:bfloat var(--d,5s) ease-in-out infinite}
.p-nod .orb.pending{background:radial-gradient(circle at 34% 30%,#fff0c4,#FBBF24 46%,#7a5a0b 100%);box-shadow:0 0 12px rgba(251,191,36,.6)}
.p-nod .orb.born{animation:opop .6s cubic-bezier(.2,1.4,.4,1)}
.p-nod .orb.dying{animation:odie .7s forwards}
.p-nod .acts{display:flex;gap:9px;flex-wrap:wrap}
.p-nod .nbtn{font-family:'Inter';font-weight:600;font-size:12px;padding:9px 14px;border-radius:9px;cursor:pointer;border:1px solid var(--line);background:var(--glass);color:#e6ebf3;transition:.2s}
.p-nod .nbtn:hover:not(:disabled){transform:translateY(-2px)}
.p-nod .nbtn:disabled{opacity:.4;cursor:not-allowed}
.p-nod .nbtn.warn{border-color:rgba(251,191,36,.4);color:#ffe4a3}
.p-nod .nbtn.danger{border-color:rgba(244,63,94,.4);color:#ffc4cd}
.p-nod .nbtn.go{border-color:rgba(74,222,128,.4);color:#a3f5c0}

/* external attacker */
.p-nod .external{margin-top:20px;display:flex;align-items:center;gap:18px;flex-wrap:wrap}
.p-nod .extcard{background:var(--panel);border:1px solid rgba(244,63,94,.35);border-radius:16px;padding:16px 18px;display:flex;align-items:center;gap:14px;backdrop-filter:blur(14px)}
.p-nod .extcard .ph{width:46px;height:46px;border-radius:12px;display:grid;place-items:center;font-size:22px;background:radial-gradient(circle at 35% 30%,#3a4256,#161b28);border:1px solid rgba(244,63,94,.4)}
.p-nod .extcard .nm{font-weight:700;font-size:14px}
.p-nod .extcard .sub{font-family:'JetBrains Mono';font-size:10px;color:#ffc4cd;margin-top:2px}
.p-nod .extlink{font-family:'JetBrains Mono';font-size:10px;color:var(--dim);display:flex;align-items:center;gap:8px}
.p-nod .extlink .line{width:60px;height:2px;background:linear-gradient(90deg,rgba(244,63,94,.6),rgba(34,224,255,.4));position:relative}
.p-nod .extlink .line::after{content:'';position:absolute;top:-2px;left:0;width:6px;height:6px;border-radius:50%;background:var(--red);box-shadow:0 0 6px var(--red);animation:travel 2s linear infinite}

.p-nod .log{margin-top:20px;background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:14px 16px;font-family:'JetBrains Mono';font-size:11px;line-height:1.85;color:#9fb2c9;min-height:90px;max-height:170px;overflow:auto}
.p-nod .log .l{animation:fadeIn .25s}.p-nod .log .g{color:var(--green)}.p-nod .log .c{color:var(--cyan)}.p-nod .log .v{color:var(--violet)}.p-nod .log .a{color:var(--amber)}.p-nod .log .r{color:var(--red)}.p-nod .log .d{color:var(--dim2)}

@keyframes bfloat{0%,100%{transform:translateY(0)}50%{transform:translateY(-5px)}}
@keyframes opop{0%{transform:scale(0);filter:brightness(3)}55%{transform:scale(1.3)}100%{transform:scale(1)}}
@keyframes odie{0%{transform:scale(1)}30%{transform:scale(1.3);filter:brightness(1.6)}100%{transform:scale(.1);opacity:0;filter:blur(4px)}}
@keyframes travel{0%{left:0;opacity:1}100%{left:54px;opacity:0}}
`;

const DEV = {
  server: `<svg viewBox="0 0 64 64" fill="none"><rect x="10" y="8" width="44" height="14" rx="2" stroke="#22E0FF" stroke-width="2"/><rect x="10" y="26" width="44" height="14" rx="2" stroke="#22E0FF" stroke-width="2"/><rect x="10" y="44" width="44" height="12" rx="2" stroke="#22E0FF" stroke-width="2"/><circle cx="18" cy="15" r="2" fill="#22E0FF"/><circle cx="18" cy="33" r="2" fill="#22E0FF"/><circle cx="18" cy="50" r="2" fill="#4ADE80"/></svg>`,
  laptop: `<svg viewBox="0 0 64 64" fill="none"><rect x="12" y="12" width="40" height="26" rx="2" stroke="#22E0FF" stroke-width="2"/><rect x="16" y="16" width="32" height="18" rx="1" fill="#22E0FF" opacity=".12"/><path d="M6 48h52l-4-6H10z" stroke="#22E0FF" stroke-width="2" stroke-linejoin="round"/></svg>`,
};

export default function NodesPage() {
  useRequireSuperAdmin();
  const [live, setLive] = useState(false);
  const [nodes, setNodes] = useState([]);
  const [nodeCount, setNodeCount] = useState(0);
  const busy = useRef(false);
  const api = useRef({});

  useEffect(() => {
    const known = {};
    const log = (h) => { const b = document.getElementById('nod-log'); if (!b) return; if (b.firstChild?.classList?.contains('ph')) b.innerHTML = ''; const d = document.createElement('div'); d.className = 'l'; d.innerHTML = '<span class="d">' + new Date().toLocaleTimeString() + '</span> ' + h; b.appendChild(d); b.scrollTop = b.scrollHeight; };
    const poll = async () => {
      const res = await nodesList();
      if (res.ok && res.data) { setLive(true); setNodes(res.data.nodes || []); setNodeCount(res.data.node_count || 0); }
      else setLive(false);
    };
    poll();
    const iv = setInterval(poll, 3000);

    api.current.cordon = async (node, cordoned) => {
      if (busy.current) return; busy.current = true;
      const action = cordoned ? 'uncordon' : 'cordon';
      log(`<span class="${cordoned ? 'g' : 'a'}">kubectl ${action}</span> <span class="c">${node}</span>`);
      const res = await cordonNode(node, action);
      if (res.ok) log(`<span class="g">\u2713 ${node} ${action}ed</span>${cordoned ? '' : ' \u00b7 marked unschedulable (no new pods land here)'}`);
      else log('<span class="r">failed</span> \u00b7 ' + (res.error || 'error'));
      setTimeout(poll, 600); busy.current = false;
    };
    api.current.drain = async (node) => {
      if (busy.current) return; busy.current = true;
      if (nodeCount < 2) log('<span class="a">\u26A0 single-node cluster</span> \u00b7 pods will evict to <span class="a">Pending</span> (no other node). uncordon to recover.');
      log(`<span class="r">kubectl drain</span> <span class="c">${node}</span> --ignore-daemonsets --force`);
      const res = await drainNode(node);
      if (res.ok) log('<span class="v">evicting pods\u2026</span> ' + (nodeCount >= 2 ? 'scheduler will migrate them to another node' : 'they will wait as Pending until a node is available'));
      else log('<span class="r">drain failed</span> \u00b7 ' + (res.error || 'error'));
      busy.current = false;
    };
    return () => clearInterval(iv);
  }, [nodeCount]);

  return (
    <div className="p-nod">
      <style dangerouslySetInnerHTML={{ __html: CSS }} />
      <LightningRing opacity={0.32} rings={36} seg={170} />
      <div className="veil" />
      <Nav active="Nodes" />
      <div className="wrap">
        <div className="eyebrow"><b>06 /</b>PHYSICAL NODES</div>
        <h1 className="title">The real cluster.</h1>
        <p className="lead">Every node below is a real machine reported by <code>kubectl get nodes</code>. Node actions are switched off on this deployment: the database volume lives on one node, so draining it would take the platform down.</p>
        <div className={'banner ' + (live ? 'live' : 'demo')}>{live ? `\u25CF live \u00b7 ${nodeCount} real node${nodeCount !== 1 ? 's' : ''} from kubectl` : '\u25CF cannot read nodes: kubectl failed or the API refused the request'}</div>

        {nodeCount === 1 && (
          <div className="note"><div className="ic">🧠</div><div>
            <div className="t">Single-node cluster \u2014 here's the honest picture.</div>
            <div className="p">This runs on <b>one real node</b> (the server). Kubernetes' self-healing across machines needs <b>two or more nodes</b>: drain node A and the scheduler automatically recreates its pods on node B \u2014 zero downtime. With one node, draining evicts pods to <b>Pending</b> (nowhere to go) until you uncordon. The mechanism shown here is real; the migration target is what a second machine would add.</div>
          </div></div>
        )}

        <div className="clusterwrap">
          <div className="nodegrid">
            {nodes.length === 0 && <div style={{ color: 'var(--dim)', fontFamily: 'JetBrains Mono', fontSize: 12, padding: 10 }}>No nodes reported yet.</div>}
            {nodes.map((n, i) => {
              const state = !n.ready ? 'notready' : (n.cordoned ? 'cordoned' : '');
              const running = n.pods.filter((p) => p.status === 'Running').length;
              return (
                <div className={'node ' + state} key={n.name}>
                  <div className="top">
                    <div className="dev" dangerouslySetInnerHTML={{ __html: i === 0 ? DEV.server : DEV.laptop }} />
                    <div className={'badge ' + (!n.ready ? 'nr' : n.cordoned ? 'cord' : 'ready')}><i />{!n.ready ? 'NOTREADY' : n.cordoned ? 'CORDONED' : 'READY'}</div>
                  </div>
                  <div className="nm">{n.name}</div>
                  <div className="meta">{n.roles} \u00b7 {n.kubelet}</div>
                  <div className="kpis">
                    <div className="kpi"><div className="k">Pods</div><div className="v">{running}</div></div>
                    <div className="kpi"><div className="k">CPU</div><div className="v">{n.cpu_pct}%</div></div>
                    <div className="kpi"><div className="k">Mem</div><div className="v">{n.mem_pct}%</div></div>
                    <div className="kpi"><div className="k">Cores</div><div className="v">{n.cores}</div></div>
                  </div>
                  <div className="podwrap">
                    {n.pods.slice(0, 24).map((p) => <div className={'orb' + (p.status === 'Pending' ? ' pending' : '')} key={p.ns + p.name} style={{ '--d': (4 + (p.name.length % 4)) + 's' }} title={`${p.ns}/${p.name} \u00b7 ${p.status}`} />)}
                  </div>
                  <div className="acts">
                    <button className={'nbtn ' + (n.cordoned ? 'go' : 'warn')} onClick={() => api.current.cordon(n.name, n.cordoned)}>{n.cordoned ? '\u2713 Uncordon' : '\u23F8 Cordon'}</button>
                    <button className="nbtn danger" onClick={() => api.current.drain(n.name)}>\u2913 Drain</button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="external">
          <div className="extcard">
            <div className="ph">📱</div>
            <div><div className="nm">iPhone \u00b7 iSH</div><div className="sub">External \u00b7 Attacker (not a cluster node)</div></div>
          </div>
          <div className="extlink"><span className="line" />brute-force \u2192</div>
          <div className="extcard" style={{ borderColor: 'rgba(74,222,128,.35)' }}>
            <div className="ph" style={{ borderColor: 'rgba(74,222,128,.4)' }}>🛡️</div>
            <div><div className="nm">Honeypot :2222</div><div className="sub" style={{ color: '#a3f5c0' }}>fail2ban guards the perimeter</div></div>
          </div>
        </div>

        <div className="log" id="nod-log"><div className="l d ph">Real cluster \u00b7 cordon or drain a node to see Kubernetes react.</div></div>
      </div>
    </div>
  );
}
