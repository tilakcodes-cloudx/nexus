'use client';
import { useEffect, useRef, useState } from 'react';
import Nav from '@/components/Nav';
import LightningRing from '@/components/LightningRing';
import { listTenants, createTenant, deleteTenant, infraMetrics, getTenantLogs, startBuild, getBuild } from '@/lib/api';
import { useRequireSuperAdmin } from '@/lib/guards';

const CSS = `
.p-ten .grid{display:grid;grid-template-columns:380px 1fr;gap:20px;margin-top:34px}
@media(max-width:900px){.p-ten .grid{grid-template-columns:1fr}}
.p-ten .form{padding:24px}
.p-ten .field{margin-bottom:16px}
.p-ten .field label{display:block;font-family:'JetBrains Mono';font-size:10px;letter-spacing:.14em;color:var(--dim);text-transform:uppercase;margin-bottom:8px}
.p-ten .field input,.p-ten .field textarea{width:100%;background:rgba(0,0,0,.35);border:1px solid var(--line);border-radius:9px;padding:12px 13px;color:var(--hi);font-family:'Inter';font-size:14px;outline:none;transition:.25s;resize:vertical}
.p-ten .field textarea{font-family:'JetBrains Mono';font-size:12px;line-height:1.5;min-height:78px}
.p-ten .field input:focus,.p-ten .field textarea:focus{border-color:rgba(34,224,255,.5);box-shadow:0 0 0 3px rgba(34,224,255,.1)}
.p-ten .field .mono{font-family:'JetBrains Mono';color:#bfeaff}
.p-ten .swatchrow{display:flex;align-items:center;gap:10px}
.p-ten .swatch{width:44px;height:38px;border-radius:8px;border:1px solid var(--line);flex:none}
.p-ten .logopick{display:flex;gap:7px;flex-wrap:wrap}
.p-ten .logopick .e{width:38px;height:38px;border-radius:9px;border:1px solid var(--line);background:rgba(0,0,0,.3);display:grid;place-items:center;font-size:18px;cursor:pointer;transition:.2s}
.p-ten .logopick .e.sel{border-color:var(--cyan);box-shadow:0 0 12px rgba(34,224,255,.4)}
.p-ten .deploy{width:100%;margin-top:8px;font-family:'Inter';font-weight:700;font-size:14px;color:#06121C;background:linear-gradient(100deg,#22E0FF,#A855F7);border:none;border-radius:11px;padding:15px;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:10px;transition:.25s;box-shadow:0 10px 30px rgba(120,220,255,.24)}
.p-ten .deploy:hover:not(:disabled){transform:translateY(-2px);box-shadow:0 16px 42px rgba(168,85,247,.34)}
.p-ten .deploy:disabled{opacity:.6;cursor:not-allowed}
.p-ten .term{display:flex;flex-direction:column;min-height:420px;overflow:hidden}
.p-ten .term-bar{display:flex;align-items:center;gap:10px;padding:12px 15px;border-bottom:1px solid var(--line);background:rgba(0,0,0,.3)}
.p-ten .dots{display:flex;gap:6px}.p-ten .dots i{width:11px;height:11px;border-radius:50%;display:block}
.p-ten .dots i:nth-child(1){background:#FF5F57}.p-ten .dots i:nth-child(2){background:#FEBC2E}.p-ten .dots i:nth-child(3){background:#28C840}
.p-ten .term-title{font-family:'JetBrains Mono';font-size:11px;color:var(--dim)}
.p-ten .term-body{display:grid;grid-template-columns:1fr 1fr;flex:1}@media(max-width:620px){.p-ten .term-body{grid-template-columns:1fr}}
.p-ten .steps{padding:18px;border-right:1px solid var(--line)}
.p-ten .step{display:flex;align-items:center;gap:10px;font-family:'JetBrains Mono';font-size:11.5px;color:var(--dim2);padding:5px 0;transition:color .3s}
.p-ten .step .ic{width:15px;height:15px;border-radius:50%;border:1.5px solid var(--dim2);flex:none;display:grid;place-items:center;font-size:8px;transition:.3s}
.p-ten .step.run{color:#cfe8ff}.p-ten .step.run .ic{border-color:var(--cyan);box-shadow:0 0 12px rgba(34,224,255,.5)}
.p-ten .step.done{color:#dfe5ef}.p-ten .step.done .ic{border-color:var(--green);background:var(--green);color:#04120A}
.p-ten .spinner{width:10px;height:10px;border:1.5px solid rgba(34,224,255,.3);border-top-color:var(--cyan);border-radius:50%;animation:spin .7s linear infinite}
.p-ten .console{padding:18px;font-family:'JetBrains Mono';font-size:11px;line-height:1.75;color:#9fb2c9;overflow:auto}
.p-ten .console .l{animation:fadeIn .3s}.p-ten .console .g{color:var(--green)}.p-ten .console .c{color:var(--cyan)}.p-ten .console .v{color:var(--violet)}.p-ten .console .d{color:var(--dim2)}
.p-ten .regHead{display:flex;align-items:center;justify-content:space-between;margin:44px 0 18px}
.p-ten .regempty{padding:30px 22px;border:1px dashed var(--line);border-radius:14px;font-family:'JetBrains Mono';font-size:12px;color:var(--dim);line-height:1.7;text-align:center}
.p-ten .regempty b{color:#c8d6e8;font-family:'Inter';font-size:14px}
.p-ten .regfail{padding:22px;border:1px solid rgba(244,63,94,.35);border-radius:14px;background:rgba(244,63,94,.05);font-family:'JetBrains Mono';font-size:12px;color:#ffc4cd;line-height:1.7}
.p-ten .regempty .why,.p-ten .regfail .why{margin-top:8px;font-size:10.5px;color:var(--dim2);line-height:1.6}
.p-ten .regHead .t{font-family:'JetBrains Mono';font-size:11px;letter-spacing:.24em;color:var(--dim);text-transform:uppercase}.p-ten .regHead .t b{color:var(--cyan)}
.p-ten .regHead .count{font-family:'JetBrains Mono';font-size:11px;color:var(--dim)}
.p-ten .tenants{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:16px}
.p-ten .tcard{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px;backdrop-filter:blur(14px);position:relative;overflow:hidden;transition:transform .3s,border-color .3s;cursor:pointer}
.p-ten .tcard:hover{transform:translateY(-4px);border-color:rgba(34,224,255,.35)}
.p-ten .tcard .top{display:flex;align-items:center;gap:12px;margin-bottom:14px}
.p-ten .tcard .logo{width:42px;height:42px;border-radius:11px;display:grid;place-items:center;font-size:21px;flex:none;border:1px solid rgba(255,255,255,.12)}
.p-ten .tcard .nm{font-weight:700;font-size:15px}.p-ten .tcard .sub{font-family:'JetBrains Mono';font-size:10.5px;color:var(--dim);margin-top:2px}
.p-ten .tcard .meta{display:flex;gap:14px;font-family:'JetBrains Mono';font-size:10px;color:var(--dim);margin-bottom:14px}
.p-ten .tcard .meta b{color:#cfe8ff;font-weight:500}
.p-ten .tcard .st{display:inline-flex;align-items:center;gap:6px;font-family:'JetBrains Mono';font-size:9.5px;letter-spacing:.1em;text-transform:uppercase}
/* Dot inherits the label's colour via currentColor, so the two can never
   disagree — a state added to STATUS_UI without a colour rule shows grey text
   AND a grey dot, rather than grey text beside a stale green dot. */
.p-ten .tcard .st i{width:6px;height:6px;border-radius:50%;background:currentColor;box-shadow:0 0 8px currentColor;flex:none}
.p-ten .tcard .st.ok{color:var(--green)}
.p-ten .tcard .st.prov{color:#FEBC2E}
.p-ten .tcard .st.prov i{animation:stPulse 1s ease-in-out infinite}
/* Unknown is deliberately unlit: no glow, so it reads as absence of
   information rather than as a dim health state. */
.p-ten .tcard .st.unk{color:#8a94a6}
.p-ten .tcard .st.unk i{box-shadow:none}
@keyframes stPulse{0%,100%{opacity:1}50%{opacity:.25}}
.p-ten .tcard.dying{border-color:rgba(255,90,110,.7);animation:dieShake .5s ease infinite;opacity:.75}
@keyframes dieShake{0%,100%{transform:translateX(0)}25%{transform:translateX(-3px)}75%{transform:translateX(3px)}}
.p-ten .cardacts{display:flex;gap:8px;align-items:center;margin-top:12px}
.p-ten .cardacts .go{font-family:'JetBrains Mono';font-size:10.5px;color:var(--cyan);text-decoration:none;border:1px solid rgba(34,224,255,.3);border-radius:8px;padding:6px 11px;transition:.2s}
.p-ten .cardacts .go:hover{background:rgba(34,224,255,.12)}
.p-ten .cardacts .del{font-family:'JetBrains Mono';font-size:10.5px;color:#ff6b7f;background:transparent;border:1px solid rgba(255,107,127,.3);border-radius:8px;padding:6px 11px;cursor:pointer;transition:.2s}
.p-ten .cardacts .del:hover{background:rgba(255,107,127,.14);border-color:#ff6b7f}
.p-ten .killbox{background:#0b0e18;border:1px solid rgba(255,107,127,.35);border-radius:16px;padding:26px;max-width:470px;width:92%;box-shadow:0 30px 90px rgba(0,0,0,.7)}
.p-ten .killbox .kt{font-family:'Inter';font-weight:700;font-size:19px;color:#fff;margin-bottom:12px}
.p-ten .killbox .kt.red{color:#ff6b7f}
.p-ten .killbox .kp{font-size:13.5px;line-height:1.6;color:#c9d3e0;margin-bottom:12px}
.p-ten .killbox .kp.dim{color:#8a94a6;font-size:12px}
.p-ten .killbox .kin{width:100%;background:rgba(0,0,0,.4);border:1px solid var(--line);border-radius:9px;padding:11px 13px;color:#fff;font-family:'JetBrains Mono';font-size:13px;outline:none;margin-bottom:16px}
.p-ten .killbox .kin:focus{border-color:#ff6b7f}
.p-ten .killbox .krow{display:flex;gap:10px;justify-content:flex-end}
.p-ten .killbox .kcancel{background:rgba(255,255,255,.06);border:1px solid var(--line);color:#c9d3e0;border-radius:9px;padding:10px 16px;cursor:pointer;font-family:'JetBrains Mono';font-size:11px}
.p-ten .killbox .kgo{background:linear-gradient(100deg,#ff6b7f,#c026d3);border:none;color:#fff;border-radius:9px;padding:10px 18px;cursor:pointer;font-family:'JetBrains Mono';font-size:11px;font-weight:700}
.p-ten .killbox .kgo:disabled{opacity:.35;cursor:not-allowed}
.p-ten .ksteps{display:flex;flex-direction:column;gap:10px;margin:6px 0 4px}
.p-ten .kstep{display:flex;align-items:center;gap:10px;font-family:'JetBrains Mono';font-size:12.5px;color:#5d6b80;transition:.3s}
.p-ten .kstep em{font-style:normal;color:#5d6b80;font-size:11px;margin-left:auto}
.p-ten .kstep.run{color:#ff9aa8}.p-ten .kstep.run .kic{animation:pulseK .8s infinite}
.p-ten .kstep.done{color:#4ade80}
.p-ten .kstep.fail{color:#ff6b7f}
@keyframes pulseK{0%,100%{opacity:.35}50%{opacity:1}}
.p-ten .kerr{margin-top:14px;background:rgba(255,107,127,.1);border:1px solid rgba(255,107,127,.35);border-radius:9px;padding:11px 13px;color:#ff9aa8;font-family:'JetBrains Mono';font-size:11.5px;margin-bottom:12px}
.p-ten .tcard .visit{position:absolute;right:14px;bottom:14px;font-family:'JetBrains Mono';font-size:11px;color:var(--cyan);opacity:0;transition:opacity .3s}
.p-ten .tcard:hover .visit{opacity:1}
.p-ten .banner{margin-top:14px;font-family:'JetBrains Mono';font-size:11px;padding:9px 13px;border-radius:8px;border:1px solid;display:inline-block}
.p-ten .banner.live{color:#4ADE80;border-color:rgba(74,222,128,.3);background:rgba(74,222,128,.05)}
.p-ten .banner.demo{color:#FBBF24;border-color:rgba(251,191,36,.3);background:rgba(251,191,36,.05)}
.modalx{position:fixed;inset:0;z-index:30;background:rgba(0,0,0,.8);backdrop-filter:blur(8px);display:flex;align-items:center;justify-content:center;padding:24px}
.modalx .frame{width:min(920px,100%);height:min(560px,86vh);background:#0a0e18;border:1px solid var(--line);border-radius:14px;overflow:hidden;display:flex;flex-direction:column;box-shadow:0 30px 80px rgba(0,0,0,.6)}
.modalx .bar{display:flex;align-items:center;gap:10px;padding:11px 15px;border-bottom:1px solid var(--line);background:rgba(0,0,0,.4)}
.modalx .bar .url{flex:1;font-family:'JetBrains Mono';font-size:11px;color:#bfeaff;background:rgba(0,0,0,.4);padding:6px 12px;border-radius:6px}
.modalx .bar .x{cursor:pointer;color:var(--dim);font-size:18px}
.modalx .logbox{width:min(980px,100%);height:min(620px,88vh);background:#0a0e18;border:1px solid var(--line);border-radius:14px;overflow:hidden;display:flex;flex-direction:column}
.modalx .logtxt{flex:1;margin:0;padding:14px;overflow:auto;font-family:'JetBrains Mono';font-size:11px;line-height:1.55;color:#cfe8ff;white-space:pre-wrap;word-break:break-all}
.modalx .lognote{padding:8px 15px;font-size:11px;color:var(--dim);border-top:1px solid var(--line)}
.modalx .bar button{background:rgba(255,255,255,.06);border:1px solid var(--line);color:#c9d3e0;border-radius:8px;padding:5px 12px;font-size:11px;cursor:pointer}
.modalx .bar button:hover{border-color:#22e0ff;color:#fff}
.modalx .bar select{background:rgba(0,0,0,.4);color:#fff;border:1px solid var(--line);border-radius:8px;padding:5px 8px;font-size:11px}
.modalx iframe{flex:1;border:none;background:#fff;width:100%}
`;

const PHASES = [
  { t: 'Provisioning Infrastructure', log: ['<span class="c">➜</span> POST /api/tenants/'] },
  { t: 'Creating Tenant', log: ['<span class="v">schema</span> {sub}'] },
  { t: 'Creating Database', log: ['running migrations'] },
  { t: 'Generating Docker Containers', log: ['platform default image'] },
  { t: 'Configuring Reverse Proxy', log: ['ingress {sub}.' + process.env.NEXT_PUBLIC_BASE_DOMAIN] },
  { t: 'Creating Kubernetes Deployment', log: ['namespace <span class="v">tenant-{sub}</span>'] },
  { t: 'Requesting Pods', log: ['2 replicas requested'] },
  { t: 'Applying Security Policies', log: ['network policy and resource quota'] },
  { t: 'Generating Subdomain', log: ['<span class="d">public TLS is handled by Cloudflare</span>'] },
  { t: 'Backend response', log: ['<span class="d">waiting for the backend</span>'] },
];

// SEED — five fictional companies (Acme, Globex, Initech, Stark, Wayne) — was
// DELETED 2026-08-07. It had been the initial value of `tenants` state, and the
// load effect only replaced it `if (res.data.length)`. So a SUCCESSFUL API
// response carrying zero tenants left all five on screen, under the banner
// "backend connected · live provisioning" and the count "5 tenants live".
// An unreachable backend did the same, differing only in the banner.
//
// It was one deletion away from happening: nothing blocks deleting the last
// tenant, and the platform had gone from 8 tenants to 1 in three days.
//
// The founding principle allows synthetic data only if it is LABELLED as such.
// This was not labelled — it was indistinguishable from the real list, and the
// count and banner actively asserted it was real. The fix is not a better
// label: `tenants` now holds ONLY what the API returned, so there is no
// fallback data left to leak. Empty renders as empty, unreachable renders as
// an error.

const EMOJI = ['🏢', '🛡️', '🚀', '⚙️', '🧬', '🔒', '🌐', '⚡'];

// Maps Tenant.status (backend/tenants/models.py:15) to what the card shows.
//
// READ THIS BEFORE TRUSTING THE GREEN DOT. `status` is Django's PROVISIONING
// RECORD, not live pod health. It is written in exactly two places
// (serializers.py:45,52 -> "provisioning", serializers.py:77 -> "active") and
// nothing ever re-reads the cluster to keep it current. So "active" means
// "provisioning finished without raising", NOT "the pods are healthy right
// now" — a tenant whose pods are CrashLoopBackOff still reads active. Live pod
// health lives in the infra/ endpoints, which this page does not call.
//
// It is also a free-text CharField with no `choices`, and there is NO "failed"
// value: if provision_tenant_namespace() raises, status is simply never
// advanced past "provisioning". A card stuck on PROVISIONING therefore means
// EITHER in-flight OR failed, and the two are indistinguishable from here.
// That ambiguity is real and is surfaced rather than smoothed over.
const STATUS_UI = {
  active:       { cls: 'ok',   label: 'Active',
                  title: 'Provisioning completed. NOT a live pod-health check.' },
  provisioning: { cls: 'prov', label: 'Provisioning',
                  title: 'Provisioning started and has not completed. Either still running, or it failed — the backend records no distinct failed state.' },
};
// Anything absent, empty or unrecognised -> UNKNOWN and grey. Never green.
const STATUS_UNKNOWN = { cls: 'unk', label: 'Unknown',
                         title: 'No status reported by the backend (demo-mode card, or a field this UI does not recognise).' };
const statusUi = (s) => STATUS_UI[String(s || '').toLowerCase()] || STATUS_UNKNOWN;

// Live pod counts come from /api/infra/metrics, NOT from /api/tenants/.
// That endpoint already returns tenants[] keyed by schema with a per-pod phase
// list, so this needs no backend change and no extra kubectl call.
//
// Why not fold it into /api/tenants/: that endpoint is the tenant REGISTRY and
// its source of truth is Postgres. Adding a cluster read would make listing and
// DELETING tenants depend on k3s being reachable — on a node that is power-keyed
// off most days. Keeping them separate means a cluster outage degrades this
// badge to "—" while the registry still works.
//
// Renders running/total when they disagree, so a CrashLoopBackOff or Pending pod
// is visible instead of being rounded away. `null` means NOT KNOWN (metrics call
// failed, or this is a demo card with no schema) and must render as "—" — never
// as a number. The old code did `pods: t.pods || 2`, where `pods` was never
// serialised at all, so every card printed a hardcoded 2 forever.
function podCell(counts, schema) {
  if (!counts || !schema || !counts[schema]) return { text: '—', title: 'No live pod data (metrics unavailable, or this is a demo card).' };
  const { running, total, phases } = counts[schema];
  return {
    text: running === total ? String(total) : `${running}/${total}`,
    title: `${running} Running of ${total} pod(s) in the namespace: ${phases.join(', ')}`,
  };
}

export default function TenantsPage() {
  useRequireSuperAdmin();
  const [name, setName] = useState('Umbrella Corp');
  const [email, setEmail] = useState('admin@umbrella.com');
  const [color, setColor] = useState('#F43F5E');
  const [logo, setLogo] = useState('🛡️');
  const [image, setImage] = useState('');
  const [gitUrl, setGitUrl] = useState('');
  const [gitRef, setGitRef] = useState('');
  const [buildState, setBuildState] = useState('');
  const [buildLog, setBuildLog] = useState('');
  const [buildBusy, setBuildBusy] = useState(false);
  const [appPort, setAppPort] = useState('8080');
  const [healthPath, setHealthPath] = useState('/');
  const [envText, setEnvText] = useState('');
  const [wantDb, setWantDb] = useState(false);
  const [volGb, setVolGb] = useState('0');
  const [volPath, setVolPath] = useState('/data');
  const [svcs, setSvcs] = useState([]);
  const [editing, setEditing] = useState(null);
  const [logsFor, setLogsFor] = useState(null);
  const [logData, setLogData] = useState(null);
  const [logBusy, setLogBusy] = useState(false);
  const [logPrev, setLogPrev] = useState(false);
  const loadLogs = async (tn, pod, prev) => {
    setLogsFor(tn); setLogBusy(true);
    const r = await getTenantLogs(tn.id, { pod, previous: prev, tail: 300 });
    setLogData(r.ok ? r.data : { pods: [], pod: null, lines: '', detail: (r.data && r.data.detail) || ('request failed (' + r.status + ')') });
    setLogBusy(false);
  };
  const [html, setHtml] = useState('<h1>Welcome to Umbrella Corp</h1><p>Our tenant, live on NEXUS.</p>');
  // ONLY ever holds what the API returned. Starts empty, never seeded — see
  // the SEED note above. [] means "the API said zero"; tenantsErr non-null
  // means "we could not ask", and those two must never render alike.
  const [tenants, setTenants] = useState([]);
  const [tenantsErr, setTenantsErr] = useState(null);
  // null = pod counts NOT KNOWN yet (or the metrics call failed). Never {}.
  const [podCounts, setPodCounts] = useState(null);
  const [running, setRunning] = useState(false);
  const [modal, setModal] = useState(null);
  const [backend, setBackend] = useState('checking'); // live | demo
  const [confirm, setConfirm] = useState(null);   // tenant pending deletion
  const [typed, setTyped] = useState('');
  const [killing, setKilling] = useState(null);   // tenant being destroyed
  const [killSteps, setKillSteps] = useState([]); // real steps from backend
  const [killErr, setKillErr] = useState(null);
  const consoleRef = useRef(null);
  const KILL_STEPS = [
    { key: 'kubernetes', label: 'Destroying Kubernetes namespace' },
    { key: 'domains',    label: 'Removing domain records' },
    { key: 'users',      label: 'Deleting tenant users' },
    { key: 'schema',     label: 'Dropping Postgres schema' },
  ];

  const doDelete = async () => {
    const t = confirm;
    if (!t || typed.trim() !== t.n) return;
    setConfirm(null);
    setKilling(t);
    setKillErr(null);
    setKillSteps(KILL_STEPS.map((k) => ({ ...k, state: 'pending' })));

    // light each stage as "destroying" while the real request runs
    for (let i = 0; i < KILL_STEPS.length; i++) {
      setKillSteps((prev) => prev.map((x, j) => (j === i ? { ...x, state: 'run' } : x)));
      await new Promise((r) => setTimeout(r, 260));
    }

    const res = await deleteTenant(t.id);
    const real = (res.data && res.data.steps) || [];

    // reconcile the animation with what ACTUALLY happened
    setKillSteps(KILL_STEPS.map((k) => {
      const hit = real.find((r) => r.step === k.key);
      if (!hit) return { ...k, state: res.ok ? 'done' : 'fail', detail: '' };
      return { ...k, state: hit.ok ? 'done' : 'fail', detail: hit.detail || '' };
    }));

    if (res.ok && res.data && res.data.ok) {
      await new Promise((r) => setTimeout(r, 900));
      setTenants((prev) => prev.filter((x) => x.id !== t.id));
      setKilling(null);
      setKillSteps([]);
    } else {
      setKillErr((res.data && res.data.detail) || `Teardown failed (status ${res.status || 'network'})`);
    }
  };

  const sub = (name.toLowerCase().trim().split(/\s+/)[0].replace(/[^a-z0-9]/g, '') || 'tenant') + '.' + process.env.NEXT_PUBLIC_BASE_DOMAIN;

  useEffect(() => {
    (async () => {
      const res = await listTenants();
      if (res.ok && Array.isArray(res.data)) {
        setBackend('live');
        setTenantsErr(null);
        // UNCONDITIONAL. This used to be `if (res.data.length)`, which left the
        // previous value in place on an empty response — and the previous value
        // was five fictional companies. An empty list is a real answer and must
        // overwrite, not be skipped.
        setTenants(res.data.map((t) => ({
          id: t.id, schema: t.schema_name,
          n: t.name, s: (t.subdomain || t.schema_name || 'tenant') + '.' + process.env.NEXT_PUBLIC_BASE_DOMAIN,
          // Was hardcoded '🏢' — that, plus the value never being sent, is
          // what made the picker look broken. Falls back to the building only
          // when the backend genuinely has nothing (pre-migration rows).
          e: t.logo || '🏢', c: t.theme_color || '#22E0FF', html: t.site_html || `<h1>${t.name}</h1>`,
          // Carried through RAW, with no `|| 'active'` fallback. A missing
          // status must render as UNKNOWN, never as green — the whole reason
          // this field got wired up is that the card used to claim "Running"
          // unconditionally.
          status: t.status,
          image: t.image || '', port: t.container_port, health: t.health_path, env: t.env || {},
          secretNames: t.secret_env_names || [], database: !!t.database, volumeGb: t.volume_gb || 0, volumePath: t.volume_path || '/data', services: t.services || [],
        })));
      } else {
        setBackend('demo');
        // Cannot ask != nothing there. Keep the list EMPTY and record why, so
        // the render can tell the two apart instead of showing a count.
        setTenants([]);
        setTenantsErr(res.error || 'backend not reachable');
      }
    })();
  }, []);

  // Live pod counts, fetched independently of the tenant list so that a
  // metrics/cluster failure degrades this ONE badge to "—" instead of taking
  // the registry down with it. On failure podCounts stays null on purpose —
  // there is no {} fallback, because an empty map would render "—" for a
  // reachable cluster and a broken one identically without saying which.
  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      const res = await infraMetrics();
      if (cancelled) return;
      if (!res.ok || !res.data || !Array.isArray(res.data.tenants)) { setPodCounts(null); return; }
      const map = {};
      for (const t of res.data.tenants) {
        const phases = (t.pods || []).map((p) => p.status);
        map[t.schema] = {
          running: phases.filter((p) => p === 'Running').length,
          total: phases.length,
          phases,
        };
      }
      setPodCounts(map);
    };
    load();
    const id = setInterval(load, 15000);   // pods move; a frozen number is a lie
    return () => { cancelled = true; clearInterval(id); };
  }, []);

  const setStep = (i, cls) => { const el = document.getElementById('st' + i); if (el) el.className = 'step' + (cls ? ' ' + cls : ''); const ic = el?.querySelector('.ic'); if (ic) ic.innerHTML = cls === 'run' ? '<span class="spinner"></span>' : cls === 'done' ? '✓' : (i + 1); };
  const logLine = (raw) => { const c = consoleRef.current; if (!c) return; if (c.firstChild?.classList?.contains('placeholder')) c.innerHTML = ''; const d = document.createElement('div'); d.className = 'l'; d.innerHTML = raw; c.appendChild(d); c.scrollTop = c.scrollHeight; };

  const LBL = { fontSize: 10, opacity: 0.7, letterSpacing: 1, marginBottom: 2 };
  const buildServices = () => svcs.filter((s) => s.name.trim()).map((s) => {
    const env = {};
    s.env.split('\n').forEach((l) => { const m = l.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$/); if (m) env[m[1]] = m[2]; });
    const o = { name: s.name.trim().toLowerCase(), image: s.image.trim() || image.trim(), port: parseInt(s.port, 10) || 8080, env };
    const r = parseInt(s.replicas, 10); if (r > 0) o.replicas = r;
    const g = parseInt(s.volGb, 10) || 0; if (g > 0) { o.volume_gb = g; o.volume_path = s.volPath.trim() || '/data'; }
    const ex = (s.pub || '').split(',').map((t) => t.trim()).filter(Boolean).map((t) => { const m = t.match(/^(\d{1,5}):(\d{1,5})(?:\/(tcp|udp))?$/i); return m ? { public_port: parseInt(m[1], 10), port: parseInt(m[2], 10), protocol: (m[3] || 'tcp').toUpperCase() } : { public_port: t, port: t }; });
    if (ex.length) o.expose = ex;
    return o;
  });
  const buildFromGit = async () => {
    if (buildBusy) return;
    const schema = sub.split('.')[0];
    setBuildBusy(true); setBuildState('starting'); setBuildLog('');
    const st = await startBuild({ git_url: gitUrl.trim(), ref: gitRef.trim(), subdomain: schema });
    if (!st.ok) { setBuildState('failed'); setBuildLog((st.data && st.data.detail) || ('could not start the build (HTTP ' + st.status + ')')); setBuildBusy(false); return; }
    for (let n = 0; n < 150; n++) {
      await new Promise((r) => setTimeout(r, 4000));
      const g = await getBuild(st.data.id);
      if (!g.ok) { setBuildState('failed'); setBuildLog((g.data && g.data.detail) || 'lost track of the build'); break; }
      setBuildState(g.data.state); setBuildLog(g.data.log || '');
      if (g.data.state === 'succeeded') { setImage(g.data.image); break; }
      if (g.data.state === 'failed') break;
    }
    setBuildBusy(false);
  };

  const deploy = async () => {
    if (running) return;
    setRunning(true);
    if (consoleRef.current) consoleRef.current.innerHTML = '';
    PHASES.forEach((_, i) => setStep(i, ''));
    const shortSub = sub.split('.')[0];

    // fire the real backend call in parallel (non-blocking for the animation)
    const env = {};
    const secret_env = {};
    for (const line of envText.split('\n')) { let t = line.trim(); if (!t) continue; const sec = t.startsWith('secret:'); if (sec) t = t.slice(7).trim(); const i = t.indexOf('='); if (i > 0) (sec ? secret_env : env)[t.slice(0, i).trim()] = t.slice(i + 1); }
    const apiPromise = createTenant({ name, admin_email: email, theme_color: color, logo, subdomain: shortSub, site_html: html, image: image.trim(), container_port: parseInt(appPort, 10), health_path: healthPath.trim() || '/', env, secret_env, database: wantDb, volume_gb: parseInt(volGb, 10) || 0, volume_path: volPath.trim() || '/data', services: buildServices() });

    let i = 0;
    const next = () => {
      if (i >= PHASES.length - 1) {
        finish();
        return;
      }
      setStep(i, 'run');
      PHASES[i].log.forEach((line, k) => setTimeout(() => logLine(line.replaceAll('{sub}', shortSub)), 160 + k * 150));
      setTimeout(() => { setStep(i, 'done'); i++; next(); }, 400 + PHASES[i].log.length * 160);
    };
    const finish = async () => {
      setStep(PHASES.length - 1, 'run');
      logLine('<span class="d">waiting for the backend…</span>');
      const api = await apiPromise;
      // Take the status the backend actually returned. On a failed/unreached
      // call there is no status, so the card shows UNKNOWN — which is the
      // truth, and matches the "demo mode" line logged just below.
      // No `pods` here — the count comes from the metrics poll, which picks this
      // tenant up on its next tick. Until then the card shows "—", which is
      // accurate: the pods genuinely are not up yet.
      // Prefer the logo the backend echoed back — that is proof it persisted.
      // Falling back to local `logo` keeps the optimistic card correct in demo
      // mode, where nothing was saved anywhere.
      const esc = (x) => String(x).replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
      const newTenant = { id: api.data && api.data.id, n: name, s: sub, schema: api.data && api.data.schema_name, e: (api.data && api.data.logo) || logo, c: color, html, status: api.data && api.data.status };
      if (api.ok || !api.status) setTenants((prev) => [newTenant, ...prev]);
      if (api.ok) { setStep(PHASES.length - 1, 'done'); setBackend('live'); logLine('<span class="g">✓ backend accepted</span> · schema ' + esc(newTenant.schema) + ' · status ' + esc(newTenant.status) + ' · pods take a minute to start'); }
      else if (api.status) { logLine('<span class="d">✗ backend refused (HTTP ' + api.status + '): ' + esc(JSON.stringify(api.data || {}).slice(0, 240)) + '</span>'); }
      else { logLine('<span class="d">(demo mode — backend not reached, tenant added locally)</span>'); }
      setRunning(false);
    };
    next();
  };

  return (
    <div className="p-ten">
      <style dangerouslySetInnerHTML={{ __html: CSS }} />
      <LightningRing opacity={0.42} rings={40} seg={190} />
      <div className="veil" />
      <Nav active="Tenants" />

      <div className="wrap">
        <div className="eyebrow"><b>02 /</b>MULTI-TENANT REGISTRY</div>
        <h1 className="title">Build your company.</h1>
        <p className="lead">Every tenant is a fully isolated company on the same cluster — its own schema, pods, subdomain, branding, and its own website. You are the super-admin; each tenant brings their own page.</p>
        <div className={`banner ${backend === 'live' ? 'live' : 'demo'}`}>
          {backend === 'checking' ? '· checking backend…' : backend === 'live' ? '● backend connected · live provisioning' : '● demo mode · backend not reachable (set NEXT_PUBLIC_API_BASE)'}
        </div>

        <div className="grid">
          <div className="card form">
            <div className="field"><label>Company name{editing ? ' (locked while redeploying)' : ''}</label><input value={name} disabled={!!editing} onChange={(e) => setName(e.target.value)} /></div>
            <div className="field"><label>Admin email</label><input value={email} onChange={(e) => setEmail(e.target.value)} /></div>
            <div className="field"><label>Theme color</label>
              <div className="swatchrow"><div className="swatch" style={{ background: color }} /><input className="mono" value={color} onChange={(e) => setColor(e.target.value)} style={{ flex: 1 }} /></div>
            </div>
            <div className="field"><label>Logo</label>
              <div className="logopick">{EMOJI.map((e) => <div key={e} className={'e' + (e === logo ? ' sel' : '')} onClick={() => setLogo(e)}>{e}</div>)}</div>
            </div>
            <div className="field"><label>Tenant website (index.html)</label><textarea value={html} onChange={(e) => setHtml(e.target.value)} /></div>
            <div className="field"><label>Build from GitHub instead (public repo with a Dockerfile at its root; uses the subdomain above, so do not change it after building)</label>
              <div style={{ display: 'flex', gap: 8 }}>
                <input className="mono" style={{ flex: 2 }} placeholder="https://github.com/owner/repo" value={gitUrl} onChange={(e) => setGitUrl(e.target.value)} />
                <input className="mono" style={{ flex: 1 }} placeholder="branch or tag (optional)" value={gitRef} onChange={(e) => setGitRef(e.target.value)} />
                <button type="button" disabled={buildBusy || !gitUrl.trim()} onClick={buildFromGit}>{buildBusy ? 'Building…' : 'Build'}</button>
              </div>
              {buildState && (<>
                <div style={{ marginTop: 6, fontSize: 12, color: buildState === 'succeeded' ? '#4ade80' : buildState === 'failed' ? '#f87171' : '#fbbf24' }}>
                  Build {buildState}{buildState === 'succeeded' ? ': image filled in below. Now set the port and deploy.' : ''}
                  {buildState === 'failed' && /could not read Username/.test(buildLog) ? ' (repo not found, or it is private; only public repos work for now)' : ''}
                </div>
                {buildLog && <pre style={{ marginTop: 6, maxHeight: 180, overflow: 'auto', background: '#0a0e18', borderRadius: 8, padding: 10, fontSize: 11, color: '#cfe8ff', whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>{buildLog}</pre>}
              </>)}
            </div>
            <div className="field"><label>Your app image (optional; leave blank for the static page above)</label><input className="mono" placeholder="traefik/whoami:v1.10" value={image} onChange={(e) => setImage(e.target.value)} /></div>
            {image.trim() && (<>
              {editing && <div className="field"><label style={{ color: '#fbbf24' }}>Redeploying {editing.schema}. Secrets are replaced as a set: re-enter every secret you want to keep{editing.secretNames.length ? ' (currently: ' + editing.secretNames.join(', ') + ')' : ''}, or it is removed. <a href="#" onClick={(e) => { e.preventDefault(); setEditing(null); setName('Umbrella Corp'); setImage(''); setEnvText(''); setWantDb(false); setVolGb('0'); setVolPath('/data'); setSvcs([]); }}>Cancel</a></label></div>}
              <div className="field"><label>App port (1024-65535)</label><input className="mono" value={appPort} onChange={(e) => setAppPort(e.target.value)} /></div>
              <div className="field"><label>Health check path</label><input className="mono" value={healthPath} onChange={(e) => setHealthPath(e.target.value)} /></div>
              <div className="field"><label>Environment variables, one NAME=value per line. Prefix a line with secret: to store it as a secret (example: secret:API_KEY=value)</label><textarea value={envText} onChange={(e) => setEnvText(e.target.value)} /></div>
              <div className="field"><label><input type="checkbox" checked={wantDb} disabled={!!editing} onChange={(e) => setWantDb(e.target.checked)} style={{ width: 'auto', marginRight: 8 }} />Give my app a Postgres database (credentials are injected as DATABASE_URL, PGHOST, PGUSER, PGPASSWORD)</label></div>
              <div className="field"><label>Persistent storage in GB (0 = none). Kept across restarts and redeploys; runs one replica{editing ? '. Cannot be changed after creation' : ''}</label>
                <div style={{ display: 'flex', gap: 8 }}>
                  <input className="mono" style={{ flex: 1 }} value={volGb} disabled={!!editing} onChange={(e) => setVolGb(e.target.value)} />
                  <input className="mono" style={{ flex: 3 }} placeholder="/data" value={volPath} disabled={!!editing} onChange={(e) => setVolPath(e.target.value)} />
                </div></div>
              <div className="field"><label>Extra services in this tenant (optional, up to 6). Each runs in its own pod and your app reaches it by name, for example http://api:9000. Leave the image empty to reuse the main image{editing ? '. Saved volumes cannot be changed: remove the service and add it again' : ''}</label>
                {svcs.map((s, i) => { const up = (k, v) => setSvcs(svcs.map((x, j) => (j === i ? { ...x, [k]: v } : x))); return (
                  <div key={i} style={{ border: '1px solid rgba(255,255,255,.14)', borderRadius: 6, padding: 8, marginBottom: 8 }}>
                    <div style={{ display: 'flex', gap: 8, marginBottom: 6 }}>
                      <div style={{ flex: 2 }}><div style={LBL}>Name</div><input className="mono" style={{ width: '100%' }} placeholder="api" value={s.name} onChange={(e) => up('name', e.target.value)} /></div>
                      <div style={{ flex: 1 }}><div style={LBL}>Port</div><input className="mono" style={{ width: '100%' }} placeholder="8080" value={s.port} onChange={(e) => up('port', e.target.value)} /></div>
                      <div style={{ flex: 1 }}><div style={LBL}>Replicas</div><input className="mono" style={{ width: '100%' }} placeholder="1" value={s.replicas} onChange={(e) => up('replicas', e.target.value)} /></div>
                      <button type="button" style={{ alignSelf: 'flex-end' }} onClick={() => setSvcs(svcs.filter((_, j) => j !== i))}>✕</button>
                    </div>
                    <div style={LBL}>Image (empty = main image)</div><input className="mono" style={{ width: '100%', marginBottom: 6 }} placeholder="same as main" value={s.image} onChange={(e) => up('image', e.target.value)} />
                    <div style={LBL}>Environment (NAME=value per line)</div><textarea style={{ width: '100%', marginBottom: 6 }} placeholder="PORT=9000" value={s.env} onChange={(e) => up('env', e.target.value)} />
                    <div style={LBL}>Public ports (public:container, optional, admin only; example 31914:9100 or 31514:514/udp; allowed range 31000-31999)</div>
                    <input className="mono" style={{ width: '100%', marginBottom: 6 }} placeholder="31914:9100" value={s.pub || ''} onChange={(e) => up('pub', e.target.value)} />
                    <div style={{ display: 'flex', gap: 8 }}>
                      <div style={{ flex: 1 }}><div style={LBL}>Volume GB (0 = none)</div><input className="mono" style={{ width: '100%' }} value={s.volGb} disabled={!!s.saved} onChange={(e) => up('volGb', e.target.value)} /></div>
                      <div style={{ flex: 3 }}><div style={LBL}>Mount path</div><input className="mono" style={{ width: '100%' }} placeholder="/data" value={s.volPath} disabled={!!s.saved} onChange={(e) => up('volPath', e.target.value)} /></div>
                    </div>
                  </div>); })}
                <button type="button" disabled={svcs.length >= 6} onClick={() => setSvcs([...svcs, { name: '', image: '', port: '8080', replicas: '1', env: '', volGb: '0', volPath: '/data', pub: '', saved: false }])}>+ Add service</button>
              </div>
            </>)}
            <div className="field"><label>Subdomain</label><input className="mono" value={sub} readOnly /></div>
            <button className="deploy" disabled={running} onClick={deploy}>{running ? '▸ DEPLOYING…' : (editing ? '▸ REDEPLOY' : '▸ DEPLOY TENANT')}</button>
          </div>

          <div className="card term">
            <div className="term-bar"><div className="dots"><i /><i /><i /></div><div className="term-title">DEPLOYMENT LOG // /var/log/nexus-orchestrator</div></div>
            <div className="term-body">
              <div className="steps">{PHASES.map((p, i) => <div className="step" id={'st' + i} key={i}><span className="ic">{i + 1}</span><span>{p.t}</span></div>)}</div>
              <div className="console" ref={consoleRef}><div className="l d placeholder">Awaiting deployment trigger…</div></div>
            </div>
          </div>
        </div>

        <div className="regHead">
          <div className="t"><b>TENANTS</b> · EACH WITH ITS OWN SCHEMA AND NAMESPACE</div>
          {/* The count must never be a number we did not get from the API.
              While checking, and when the call failed, it is an em-dash. */}
          <div className="count">{
            backend === 'checking' ? '\u2014'
              : tenantsErr ? '\u2014'
              : `${tenants.length} tenant${tenants.length === 1 ? '' : 's'} live`
          }</div>
        </div>

        {/* Four states, and none of them invents a tenant.
            1. checking      - request in flight, claim nothing
            2. error         - could not ask; show the real reason, no cards
            3. live + empty  - a REAL answer. Zero is not a failure.
            4. live + N>0    - the cards                                      */}
        {backend === 'checking' ? (
          <div className="regempty">Checking the tenant registry…</div>
        ) : tenantsErr ? (
          <div className="regfail">
            <b>Cannot list tenants.</b> This is not a report that there are none —
            the registry could not be reached, so the number of tenants is unknown.
            <div className="why">{tenantsErr}</div>
          </div>
        ) : tenants.length === 0 ? (
          <div className="regempty">
            <b>No tenants yet.</b>
            <div className="why">The registry is empty. Deploy one with the form above and
            it will appear here — this panel shows only what the backend actually returns.</div>
          </div>
        ) : (
        <div className="tenants">
          {tenants.map((t, i) => (
            <div className={'tcard' + (killing && killing.id === t.id ? ' dying' : '')} key={t.id || i}>
              <div className="top" onClick={() => setModal(t)} style={{ cursor: 'pointer' }}>
                <div className="logo" style={{ background: t.c + '22', color: t.c }}>{t.e}</div>
                <div><div className="nm">{t.n}</div><div className="sub">{t.s}</div></div></div>
              <div className="meta">
                <span title={podCell(podCounts, t.schema).title}>PODS <b>{podCell(podCounts, t.schema).text}</b></span>
                
              </div>
              <div className={'st ' + statusUi(t.status).cls} title={statusUi(t.status).title}>
                <i />{statusUi(t.status).label}
              </div>
              <div className="cardacts">
                <a className="go" href={'https://' + t.s} target="_blank" rel="noreferrer">Visit ↗</a>
                {t.id ? <button className="go" style={{ background: 'none', border: 0, cursor: 'pointer' }} onClick={() => { setLogPrev(false); setLogData(null); loadLogs(t, null, false); }}>Logs</button> : null}
                {t.id ? <button className="go" style={{ background: 'none', border: 0, cursor: 'pointer' }} onClick={() => {
                  setEditing(t); setName(t.n); setImage(t.image); setAppPort(String(t.port || 8080)); setHealthPath(t.health || '/');
                  setEnvText(Object.entries(t.env).map(([k, v]) => k + '=' + v).join('\n')); setWantDb(t.database); setVolGb(String(t.volumeGb || 0)); setVolPath(t.volumePath || '/data'); setHtml(t.html);
                  setSvcs((t.services || []).map((x) => ({ name: x.name || '', image: x.image || '', port: String(x.port || 8080), replicas: String(x.replicas || 1), env: Object.entries(x.env || {}).map(([k, v]) => k + '=' + v).join('\n'), volGb: String(x.volume_gb || 0), volPath: x.volume_path || '/data', pub: (x.expose || []).map((e) => e.public_port + ':' + e.port + (e.protocol && e.protocol !== 'TCP' ? '/' + e.protocol.toLowerCase() : '')).join(', '), saved: true })));
                  window.scrollTo({ top: 0, behavior: 'smooth' });
                }}>Edit</button> : null}
                {t.id ? <button className="del" onClick={() => { setConfirm(t); setTyped(''); }}>Delete</button> : null}
              </div>
            </div>
          ))}
        </div>
        )}
      </div>

      {logsFor && (
        <div className="modalx" onClick={(e) => { if (e.target.classList.contains('modalx')) setLogsFor(null); }}>
          <div className="logbox">
            <div className="bar">
              <b>Logs: {logsFor.n}</b>
              <select value={(logData && logData.pod) || ''} onChange={(e) => loadLogs(logsFor, e.target.value, logPrev)}>
                {(logData && logData.pods ? logData.pods : []).map((pd) => <option key={pd.name} value={pd.name}>{pd.name.slice(-5)} · {pd.phase} · {pd.restarts} restarts</option>)}
              </select>
              <label style={{ fontSize: 11 }}><input type="checkbox" style={{ width: 'auto', marginRight: 6 }} checked={logPrev} onChange={(e) => { setLogPrev(e.target.checked); loadLogs(logsFor, logData && logData.pod, e.target.checked); }} />previous run</label>
              <button className="kcancel" onClick={() => loadLogs(logsFor, logData && logData.pod, logPrev)}>Refresh</button>
              <span className="x" onClick={() => setLogsFor(null)}>×</span>
            </div>
            <pre className="logtxt">{logBusy ? 'loading…' : ((logData && logData.lines) || (logData && logData.detail) || 'no output')}</pre>
            <div className="lognote">Logs can contain secrets your app prints. Showing the last 300 lines.</div>
          </div>
        </div>
      )}

      {confirm && (
        <div className="modalx" onClick={(e) => { if (e.target.classList.contains('modalx')) setConfirm(null); }}>
          <div className="killbox">
            <div className="kt">Destroy tenant</div>
            <p className="kp">This permanently deletes <b>{confirm.n}</b> — its Kubernetes namespace, pods,
               ingress, domains, users and Postgres schema. This cannot be undone.</p>
            <p className="kp dim">Type <b>{confirm.n}</b> to confirm:</p>
            <input className="kin" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={confirm.n} autoFocus />
            <div className="krow">
              <button className="kcancel" onClick={() => setConfirm(null)}>Cancel</button>
              <button className="kgo" disabled={typed.trim() !== confirm.n} onClick={doDelete}>Destroy</button>
            </div>
          </div>
        </div>
      )}

      {killing && (
        <div className="modalx">
          <div className="killbox">
            <div className="kt red">Tearing down {killing.n}</div>
            <div className="ksteps">
              {killSteps.map((k) => (
                <div className={'kstep ' + k.state} key={k.key}>
                  <span className="kic">{k.state === 'done' ? '✓' : k.state === 'fail' ? '✕' : k.state === 'run' ? '●' : '○'}</span>
                  <span>{k.label}</span>
                  {k.detail ? <em>{k.detail}</em> : null}
                </div>
              ))}
            </div>
            {killErr && <div className="kerr">{killErr}</div>}
            {killErr && <button className="kcancel" onClick={() => { setKilling(null); setKillErr(null); }}>Close</button>}
          </div>
        </div>
      )}

      {modal && (
        <div className="modalx" onClick={(e) => { if (e.target.classList.contains('modalx')) setModal(null); }}>
          <div className="frame">
            <div className="bar"><div className="dots"><i style={{ background: '#FF5F57' }} /><i style={{ background: '#FEBC2E' }} /><i style={{ background: '#28C840' }} /></div>
              <div className="url">https://{modal.s}</div><div className="x" onClick={() => setModal(null)}>✕</div></div>
            <iframe src={'https://' + modal.s} title={modal.n} />
          </div>
        </div>
      )}
    </div>
  );
}
