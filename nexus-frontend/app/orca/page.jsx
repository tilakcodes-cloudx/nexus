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
  { k: ['hello', 'hey orca', 'who are you', 'introduce'], a: "Hello. I am Orca, a built-in help panel for NEXUS. I answer from a fixed list of facts about this platform, not from a live model. Ask about deploying, images, databases, isolation, scanning, TLS, cost, scaling, backups or limits." },
  { k: ['what is nexus', 'the project', 'explain nexus', 'this project', 'overview', 'about nexus'], a: "NEXUS is a self-hosted multi-tenant platform on a two-node k3s cluster. A tenant gets its own Kubernetes namespace, its own Postgres schema, its own subdomain and its own login. You can deploy a static page or your own container image." },
  { k: ['deploy', 'host my', 'host an app', 'host app', 'my own app', 'run my app', 'run an app', 'put my app', 'custom image', 'my image', 'bring my own', 'container', 'docker'], a: "On the Tenants page you can leave the image blank for a static page, or enter a public container image, the port it listens on (1024-65535), a health path and environment variables. A custom image is scanned first and pinned to the digest that was scanned. The app runs non-root with a read-only root filesystem, so it must write only to /tmp." },
  { k: ['scan', 'trivy', 'vulnerab', 'cve'], a: "Custom images are scanned by Trivy running as a Kubernetes Job. An image with a CRITICAL finding that has a fix available is refused, with the CVE list. If the scan cannot run, the image is refused as well. Only public images are supported. The default platform image is not gated." },
  { k: ['database', 'postgres', 'sql', 'schema', 'my data'], a: "Tick the database option and your app gets its own Postgres role and schema inside the platform database, with credentials injected as DATABASE_URL and PG variables. The role is limited to 5 connections and a 30 second statement timeout, and cannot read other schemas. Be aware it is one shared Postgres instance on one node." },
  { k: ['multi-tenant', 'multitenant', 'isolation', 'isolate', 'separate'], a: "Each tenant has its own namespace with a NetworkPolicy and a resource quota, plus its own Postgres schema. Cross-tenant traffic was probed and blocked on this cluster, and the platform database only accepts connections from the platform and from tenants that opted into a database. The isolation probe was run by hand and has not been repeated across a reboot." },
  { k: ['self-heal', 'self heal', 'healing', 'recreate', 'pod die', 'kill a pod'], a: "If a pod is deleted or crashes, Kubernetes starts a replacement; killing a pod on the Infrastructure page showed this. A tenant's database volume is pinned to one node, so a node failure there is not self-healing." },
  { k: ['autoscal', 'hpa', 'surge', 'scale up', 'scaling'], a: "Each tenant has an autoscaler with a floor of 2 pods and a ceiling of 10, scaling when average CPU passes 50 percent. In our test a 120 second surge against a static page reached only about 38 percent CPU and did not trigger scaling, so do not assume a light site will scale." },
  { k: ['security', 'secure', 'attack', 'firewall', 'hardening', 'defend', 'defense'], a: "The Security page shows only what can be measured: NetworkPolicies, schema isolation, the Postgres exposure policy, tenant pod hardening (non-root, read-only filesystem, no capabilities) and image scan results. There is no honeypot or intrusion detection. Anything the page cannot check is shown as unknown, never as secure." },
  { k: ['node', 'cluster', 'worker', 'control plane', 'servers', 'kubernetes', 'k3s'], a: "The cluster has two servers, orca and orca1, running k3s. One is the control plane. Both currently carry workloads, and the database and its volume sit on one of them, so there is no redundancy for it." },
  { k: ['tls', 'ssl', 'https', 'encrypt', 'certificate'], a: "TLS ends at Cloudflare. A tunnel then carries traffic to the cluster, and Traefik routes each subdomain to its tenant. End-to-end encryption inside the cluster is not claimed." },
  { k: ['monitor', 'metric', 'prometheus', 'cpu usage', 'memory usage', 'telemetry'], a: "Prometheus scrapes container CPU and memory and Traefik request counts, kept for 7 days in memory only, so a restart clears history. There is no host-level monitoring yet, and the Cost page says so." },
  { k: ['who built', 'who made', 'creator', 'author', 'tilak'], a: "NEXUS was built by Tilak as a final-year BCA project and is being piloted at SSMRV College." },
  { k: ['rbac', 'role', 'permission', 'access control', 'admin'], a: "There is a super-admin who manages tenants and each tenant has its own login. The backend's cluster access is restricted: read-only cluster-wide, and write access only inside tenant namespaces. The backend still connects to Postgres as a superuser, which is a known weakness." },
  { k: ['why self-host', 'why self host', 'not aws', 'not cloud', 'why not'], a: "Self-hosting keeps cost predictable and data on hardware the college controls. The Cost page compares NEXUS with AWS using declared inputs and measured usage, and shows what AWS includes that this does not, such as an SLA." },
  { k: ['cost', 'price', 'expensive', 'cheap', 'money', 'rupee'], a: "The Cost page estimates about Rs 2,128 a month: Rs 1,667 for two servers amortised over 24 months plus about Rs 461 of electricity. Power draw (80 W) is an assumption, not a measurement, and the AWS figures come from a price snapshot dated 2026-08-03. It needs at least one tenant to show numbers." },
  { k: ['backup', 'restore', 'disaster', 'recover'], a: "A daily timer on orca1 dumps the platform database at 02:30 UTC, restores it into a throwaway Postgres, checks table and row counts, and keeps 14 copies. Each dump is also copied to the other server, which does not protect against losing both, and restoring a single tenant on its own is not tested." },
  { k: ['limit', 'weakness', 'risk', 'downside', 'sla', 'reliab', 'uptime'], a: "Honest limits: two servers in one site, no SLA, one Postgres instance on one node, the control-plane server has never been rebooted, and the backend can still create database roles. Uptime history is not recorded yet." }
];
const FALLBACK = "I do not have an answer for that. I only know a fixed set of facts about NEXUS. Try: deploying an app, image scanning, databases, isolation, security, TLS, cost, scaling, backups or limits.";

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
    const t = setTimeout(() => addOrca("Hello. I am Orca, a help panel for NEXUS. I answer from a fixed list of facts about this platform. Try one of the questions below."), 700);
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
            {['What is NEXUS?', 'Can I host my own app?', 'Does it have a database?', 'Is it secure?', 'What does it cost?', 'How do backups work?', 'What are the limits?'].map((c) => (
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
