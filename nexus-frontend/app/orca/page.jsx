'use client';
import { useEffect, useRef, useState } from 'react';
import Nav from '@/components/Nav';
import LightningRing from '@/components/LightningRing';
import OrcaLogo from '@/components/OrcaLogo';

const CSS = `
.p-ai .top{text-align:center;margin-bottom:22px}
.p-ai .avatar{width:120px;height:120px;margin:0 auto 16px;position:relative;transition:transform .3s}
.p-ai .avatar.speaking{animation:breathe 1.2s ease-in-out infinite}
.p-ai .avatar .halo{position:absolute;inset:-14px;border-radius:50%;background:radial-gradient(circle,rgba(34,224,255,.28),transparent 68%);opacity:.5;transition:opacity .3s}
.p-ai .avatar.speaking .halo{animation:halo 1.2s ease-in-out infinite}
.p-ai .eyebrow2{font-family:'JetBrains Mono';font-size:11px;letter-spacing:.3em;color:var(--cyan);text-transform:uppercase;margin-bottom:8px}
.p-ai h1{font-weight:800;font-size:clamp(26px,4.4vw,44px);letter-spacing:-.02em;background:linear-gradient(110deg,#fff,#9fd8ff 60%,#c9a9ff);-webkit-background-clip:text;background-clip:text;color:transparent}
.p-ai .sub2{margin-top:10px;color:var(--dim);font-size:14px}
.p-ai .chat{background:var(--panel);border:1px solid var(--line);border-radius:18px;backdrop-filter:blur(16px);display:flex;flex-direction:column;overflow:hidden;min-height:360px}
.p-ai .msgs{flex:1;overflow:auto;padding:20px;display:flex;flex-direction:column;gap:14px;max-height:46vh}
.p-ai .msg{max-width:80%;padding:13px 16px;border-radius:14px;font-size:14px;line-height:1.6;animation:pop .3s}
.p-ai .msg.user{align-self:flex-end;background:linear-gradient(120deg,rgba(34,224,255,.16),rgba(168,85,247,.14));border:1px solid rgba(34,224,255,.2)}
.p-ai .msg.orcaM{align-self:flex-start;background:rgba(255,255,255,.03);border:1px solid var(--line)}
.p-ai .msg.orcaM .who{font-family:'JetBrains Mono';font-size:10px;letter-spacing:.14em;color:var(--cyan);margin-bottom:6px;display:flex;align-items:center;gap:6px}
.p-ai .msg.orcaM .who i{width:6px;height:6px;border-radius:50%;background:var(--cyan);box-shadow:0 0 8px var(--cyan)}
.p-ai .chips{display:flex;gap:8px;flex-wrap:wrap;padding:0 16px 12px}
.p-ai .chip{font-family:'JetBrains Mono';font-size:10.5px;color:var(--cyan);border:1px solid rgba(34,224,255,.26);border-radius:100px;padding:6px 13px;cursor:pointer;transition:.2s}
.p-ai .chip:hover{background:rgba(34,224,255,.1)}
.p-ai .inbar{display:flex;align-items:center;gap:10px;padding:14px 16px;border-top:1px solid var(--line);flex-wrap:wrap}
.p-ai .inbar input.q{flex:1;min-width:140px;background:rgba(0,0,0,.35);border:1px solid var(--line);border-radius:100px;padding:13px 18px;color:#fff;font-family:'Inter';font-size:14px;outline:none;transition:.25s}
.p-ai .inbar input.q:focus{border-color:rgba(34,224,255,.5);box-shadow:0 0 0 3px rgba(34,224,255,.1)}
.p-ai .send{width:46px;height:46px;border-radius:50%;border:none;cursor:pointer;background:linear-gradient(120deg,#22E0FF,#A855F7);color:#06121C;font-size:17px;flex:none;display:grid;place-items:center;transition:.25s;box-shadow:0 8px 24px rgba(120,220,255,.28)}
.p-ai .send:hover{transform:scale(1.06)}
.p-ai .voicebtn{font-family:'JetBrains Mono';font-size:10px;color:var(--dim);border:1px solid var(--line);border-radius:100px;padding:8px 12px;cursor:pointer;background:none;transition:.2s;flex:none}
.p-ai .voicebtn.on{color:var(--cyan);border-color:rgba(34,224,255,.4)}
.p-ai select.vsel{font-family:'JetBrains Mono';font-size:10px;color:#bfeaff;background:rgba(0,0,0,.4);border:1px solid var(--line);border-radius:100px;padding:8px 10px;outline:none;max-width:170px}
@keyframes pop{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:translateY(0)}}
@keyframes breathe{0%,100%{transform:scale(1)}50%{transform:scale(1.05)}}
@keyframes halo{0%,100%{opacity:.4}50%{opacity:.9}}
`;

const KB = [
  { k: ['hello', 'hi', 'hey', 'who are you', 'introduce'], a: "Hello. I am Orca, the intelligence layer of the NEXUS platform. Ask me anything about this infrastructure — Kubernetes, Docker, multi-tenancy, security, or the physical nodes it runs on." },
  { k: ['what is nexus', 'about', 'the project', 'explain nexus', 'this project', 'overview'], a: "NEXUS is a self-hosted, multi-tenant cloud platform. It provisions an entire isolated company — its own database, containers, subdomain, and security perimeter — in under a minute, on infrastructure we own. Not Amazon, not Azure. Ours." },
  { k: ['kubernetes', 'k8s', 'orchestrat', 'k3s'], a: "Kubernetes is the orchestrator at the heart of NEXUS. It runs every tenant's pods, keeps them healthy, scales them under load, and reschedules them if a node fails. When a pod dies, Kubernetes recreates it automatically — no human touches it." },
  { k: ['docker', 'container'], a: "Every service in NEXUS runs in a Docker container — the frontend, the API, Postgres, Redis, Nginx, monitoring, and security scanning. Containers make each piece portable, isolated, and reproducible across every node in the cluster." },
  { k: ['multi-tenant', 'multitenant', 'tenant', 'isolation', 'isolat'], a: "Multi-tenancy means many companies share one platform, yet each is completely isolated. Every tenant gets its own database schema, its own Kubernetes namespace, its own subdomain, and its own users. One tenant can never see another's data." },
  { k: ['self-heal', 'self heal', 'healing', 'recreate', 'pod die', 'kill'], a: "Self-healing is Kubernetes' superpower. If a pod crashes, or a whole node goes offline, the scheduler notices within seconds and recreates the workload elsewhere. The system repairs itself — that is infrastructure you can trust." },
  { k: ['scale', 'autoscal', 'hpa', 'traffic', 'surge', 'load', 'overload'], a: "When traffic surges, the Horizontal Pod Autoscaler watches CPU in real time and spins up new pods automatically — scaling from two up to ten. When the surge passes, it scales back down. No manual intervention, ever." },
  { k: ['security', 'attack', 'fail2ban', 'firewall', 'threat', 'brute', 'hack', 'defend', 'defense'], a: "NEXUS defends itself in layers. A honeypot lures attackers, Fail2Ban detects brute-force attempts and bans the source, a deny-by-default firewall guards every port, and each tenant is isolated at the database and network level. Attacks are blocked automatically." },
  { k: ['node', 'phone', 'android', 'cluster', 'device', 'mobile', 'worker', 'master'], a: "NEXUS runs across physical devices as one cluster — a desktop as the master node, a laptop as a worker, and an Android phone as an edge node. Take one offline and its workloads migrate to the others. One brain, many bodies." },
  { k: ['database', 'postgres', 'sql', 'schema', 'data'], a: "The database is PostgreSQL, using a schema-per-tenant design. Each company's data lives in its own isolated schema inside one database — lightweight, fast to provision, and genuinely separated." },
  { k: ['nginx', 'proxy', 'ingress', 'subdomain', 'route', 'traefik'], a: "Nginx and the Traefik ingress route each subdomain to the right tenant. When you visit acme dot nexus dot local, the request lands on Acme's pods and nowhere else. Every tenant gets its own address." },
  { k: ['tls', 'ssl', 'cert', 'https', 'encrypt'], a: "Every tenant gets HTTPS automatically. cert-manager issues a TLS certificate the moment a tenant is created, so traffic is encrypted end to end — with no manual certificate work." },
  { k: ['monitor', 'metric', 'cpu', 'memory', 'dashboard', 'telemetry', 'prometheus'], a: "NEXUS watches itself in real time — CPU, memory, requests per second, and running pods, all streamed live from the metrics server. What you see on the dashboard is the true state of the cluster, not a simulation." },
  { k: ['who built', 'who made', 'creator', 'author', 'tilak', 'student'], a: "NEXUS was built by Tilak, a final-year engineering student, as a live proof that real cloud infrastructure can be built and owned by one person. Everything you see is real, running on hardware in this very room." },
  { k: ['orca', 'you', 'yourself', 'narrator', 'what can you'], a: "I am Orca — the AI narrator of NEXUS. I do not replace the demonstration; I explain it. Ask me about any part of the system, and I will walk you through it while the infrastructure responds around us." },
  { k: ['how', 'architecture', 'work', 'stack', 'built with', 'technolog'], a: "NEXUS layers real engineering: Linux servers at the base, Docker for containers, Kubernetes for orchestration, Nginx for routing, PostgreSQL for data, and Fail2Ban for defense. Every layer is real, and every animation you see is driven by a real backend event." },
  { k: ['rbac', 'role', 'permission', 'access control', 'admin'], a: "NEXUS uses role-based access control. Each tenant has its own admin and users, with roles that decide what they can see and do. The super-admin — that is us — manages every tenant, but no tenant can reach across into another." },
  { k: ['why self-host', 'why self host', 'own', 'not aws', 'not cloud', 'why not'], a: "We self-host to prove ownership. On AWS or Azure, the magic is hidden behind a bill. NEXUS shows the entire stack running on hardware you can touch — the same power those giants sell, built and controlled by one engineer." },
  { k: ['cost', 'price', 'expensive', 'cheap', 'money'], a: "Because NEXUS runs on our own hardware, the running cost is essentially zero beyond electricity. No per-tenant cloud fees. That is the point — enterprise-grade infrastructure without the enterprise bill." },
  { k: ['devsecops', 'ci', 'cd', 'pipeline', 'deploy pipeline'], a: "NEXUS is built the DevSecOps way — security is baked into every layer from the start, not bolted on. Container scanning, deny-by-default networking, automated bans, and isolated tenants all work together as one pipeline." },
  { k: ['backup', 'restore', 'disaster', 'recover'], a: "Each tenant's schema can be backed up independently, and Kubernetes keeps workloads alive through node failures. If hardware drops, the cluster reschedules; if data matters, the schema design makes per-tenant restore simple." },
  { k: ['ai', 'intelligence', 'machine learning', 'model'], a: "I am the AI layer — right now a focused narrator for this platform. The architecture leaves room to grow: an assistant that not only explains the infrastructure, but eventually helps operate it." },
  { k: ['demo', 'show me', 'presentation', 'exhibition'], a: "This entire experience is the demo. Create a tenant, watch it deploy on real infrastructure, stress the cluster, attack it, take a node offline — and I will narrate every step. Nothing here is faked." },
];
const FALLBACK = "That is a great question. I am focused on the NEXUS platform — try asking me about Kubernetes, Docker, multi-tenancy, security, self-healing, the nodes, or why we self-host.";

const FEMALE_HINTS = /female|samantha|victoria|karen|moira|tessa|fiona|serena|aria|zira|ava|jenny|libby|sonia|google uk english female|catherine|allison|susan/i;

export default function OrcaPage() {
  const [voiceOn, setVoiceOn] = useState(true);
  const [voices, setVoices] = useState([]);
  const [voiceName, setVoiceName] = useState('');
  const busy = useRef(false);
  const chosen = useRef(null);

  useEffect(() => {
    const load = () => {
      const vs = (window.speechSynthesis?.getVoices() || []).filter((v) => /^en/i.test(v.lang));
      setVoices(vs);
      // auto-pick best female voice
      const fem = vs.find((v) => FEMALE_HINTS.test(v.name));
      const pick = fem || vs[0];
      if (pick && !chosen.current) { chosen.current = pick; setVoiceName(pick.name); }
    };
    load();
    if (window.speechSynthesis) window.speechSynthesis.onvoiceschanged = load;
    const t = setTimeout(() => addOrca("Hello. I am Orca, the intelligence layer of NEXUS. Ask me anything about this platform — I will explain, out loud."), 700);
    return () => { clearTimeout(t); window.speechSynthesis?.cancel(); };
  }, []);

  const speak = (text, onEnd) => {
    if (!voiceOn || !window.speechSynthesis) { onEnd && onEnd(); return; }
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    if (chosen.current) u.voice = chosen.current;
    u.rate = 0.96; u.pitch = 1.08; // smooth, warmer female tone
    const av = document.getElementById('ai-avatar'); av?.classList.add('speaking');
    u.onend = () => { av?.classList.remove('speaking'); onEnd && onEnd(); };
    window.speechSynthesis.speak(u);
  };
  const findAnswer = (q) => { const s = q.toLowerCase(); let best = null, bs = 0; for (const it of KB) { let sc = 0; for (const kw of it.k) if (s.includes(kw)) sc += kw.length; if (sc > bs) { bs = sc; best = it; } } return best ? best.a : FALLBACK; };
  const addUser = (t) => { const m = document.getElementById('ai-msgs'); const d = document.createElement('div'); d.className = 'msg user'; d.textContent = t; m.appendChild(d); m.scrollTop = m.scrollHeight; };
  const addOrca = (t) => {
    const m = document.getElementById('ai-msgs'); const d = document.createElement('div'); d.className = 'msg orcaM';
    d.innerHTML = `<div class="who"><i></i>ORCA</div><span></span>`; m.appendChild(d);
    const span = d.querySelector('span'); let i = 0;
    const iv = setInterval(() => { span.textContent = t.slice(0, i++); m.scrollTop = m.scrollHeight; if (i > t.length) clearInterval(iv); }, 18);
    speak(t);
  };
  const ask = (v) => { const q = (v || '').trim(); if (!q || busy.current) return; const inp = document.getElementById('ai-q'); if (inp) inp.value = ''; addUser(q); busy.current = true; setTimeout(() => { addOrca(findAnswer(q)); busy.current = false; }, 400); };
  const onVoiceChange = (name) => { const v = voices.find((x) => x.name === name); chosen.current = v; setVoiceName(name); };

  return (
    <div className="p-ai">
      <style dangerouslySetInnerHTML={{ __html: CSS }} />
      <LightningRing opacity={0.4} rings={38} seg={180} />
      <div className="veil" />
      <Nav active="Orca" />
      <div className="wrap" style={{ maxWidth: 920, minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
        <div className="top">
          <div className="avatar" id="ai-avatar"><div className="halo" /><OrcaLogo size={120} glow /></div>
          <div className="eyebrow2">FINALE · THE NARRATOR</div>
          <h1>Ask Orca.</h1>
          <p className="sub2">The intelligence layer of NEXUS. Ask anything about this platform — Orca explains, out loud.</p>
        </div>
        <div className="chat">
          <div className="msgs" id="ai-msgs" />
          <div className="chips">
            {['What is NEXUS?', 'Explain Kubernetes', 'How does self-healing work?', 'Explain multi-tenancy', 'How is it secured?', 'Why self-host?', 'Tell me about the nodes'].map((c) => (
              <div className="chip" key={c} onClick={() => ask(c)}>{c}</div>
            ))}
          </div>
          <div className="inbar">
            <button className={'voicebtn' + (voiceOn ? ' on' : '')} onClick={() => { setVoiceOn(!voiceOn); if (voiceOn) window.speechSynthesis?.cancel(); }}>{voiceOn ? '🔊 VOICE' : '🔇 MUTED'}</button>
            <select className="vsel" value={voiceName} onChange={(e) => onVoiceChange(e.target.value)} title="Pick a voice (choose a female one for Ariel-style)">
              {voices.map((v) => <option key={v.name} value={v.name}>{v.name.replace('Microsoft ', '').replace('Google ', '')}</option>)}
            </select>
            <input className="q" id="ai-q" placeholder="Ask Orca about the platform…" autoComplete="off" onKeyDown={(e) => { if (e.key === 'Enter') ask(e.currentTarget.value); }} />
            <button className="send" onClick={() => ask(document.getElementById('ai-q').value)}>➜</button>
          </div>
        </div>
      </div>
    </div>
  );
}
