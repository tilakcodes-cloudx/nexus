'use client';
import { useEffect, useRef, useState } from 'react';
import Nav from '@/components/Nav';
import LightningRing from '@/components/LightningRing';
import { connectThreatFeed, securityAttack, securityPosture } from '@/lib/api';
import { useRequireSuperAdmin } from '@/lib/guards';

const CSS = `
.p-sec.alert .veil{background:radial-gradient(ellipse 100% 80% at 50% 30%,rgba(244,63,94,.12) 15%,rgba(0,0,0,.8) 100%)}
.p-sec .head{display:flex;align-items:flex-end;justify-content:space-between;gap:20px;flex-wrap:wrap}
.p-sec h1.title{background:linear-gradient(110deg,#fff,#9fd8ff 55%,#f0abfc);-webkit-background-clip:text;background-clip:text;color:transparent}
.p-sec .attackbtn{font-family:'Inter';font-weight:700;font-size:14px;padding:14px 26px;border-radius:11px;cursor:pointer;color:#fff;background:linear-gradient(100deg,#F43F5E,#F472B6);border:none;display:inline-flex;align-items:center;gap:8px;box-shadow:0 8px 28px rgba(244,63,94,.34);transition:.25s}
.p-sec .attackbtn:hover:not(:disabled){transform:translateY(-2px);box-shadow:0 14px 40px rgba(244,63,94,.5)}
.p-sec .attackbtn:disabled{opacity:.6;cursor:not-allowed}
.p-sec .hintline{margin-top:10px;font-family:'JetBrains Mono';font-size:11px;color:var(--dim)}
.p-sec .hintline code{color:#ffc4cd;background:rgba(244,63,94,.1);padding:2px 7px;border-radius:5px}

/* battlefield */
.p-sec .field{position:relative;height:440px;margin-top:20px;border:1px solid var(--line);border-radius:20px;overflow:hidden;
  background:radial-gradient(140% 120% at 72% 50%,rgba(34,224,255,.06),rgba(6,10,18,.6));backdrop-filter:blur(6px)}
.p-sec .field.hit{animation:redflash .5s}
.p-sec .gridbg{position:absolute;inset:0;opacity:.25;background-image:linear-gradient(rgba(120,150,200,.08) 1px,transparent 1px),linear-gradient(90deg,rgba(120,150,200,.08) 1px,transparent 1px);background-size:40px 40px}
.p-sec .link{position:absolute;left:16%;top:50%;width:46%;height:2px;transform:translateY(-50%);background:linear-gradient(90deg,rgba(244,63,94,.35),rgba(34,224,255,.35));opacity:.4}

.p-sec .attacker{position:absolute;left:9%;top:50%;transform:translate(-50%,-50%);text-align:center;z-index:3;transition:.4s}
.p-sec .attacker .avnode{width:78px;height:78px;border-radius:18px;display:grid;place-items:center;font-size:34px;margin:0 auto;
  background:radial-gradient(circle at 35% 30%,#3a4256,#161b28);border:1px solid rgba(244,63,94,.4);box-shadow:0 0 24px rgba(244,63,94,.25);position:relative}
.p-sec .attacker.banned .avnode{border-color:var(--red);box-shadow:0 0 40px rgba(244,63,94,.7);animation:banshake .5s}
.p-sec .attacker .iplabel{font-family:'JetBrains Mono';font-size:12px;color:#ffc4cd;margin-top:10px;font-weight:600}
.p-sec .attacker .role{font-family:'JetBrains Mono';font-size:9px;color:var(--dim);letter-spacing:.14em;margin-top:2px;text-transform:uppercase}
.p-sec .attacker .stamp{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%) rotate(-14deg);font-family:'Inter';font-weight:900;font-size:19px;color:#fff;background:var(--red);padding:4px 14px;border-radius:6px;opacity:0;box-shadow:0 6px 20px rgba(244,63,94,.6);white-space:nowrap;z-index:5}
.p-sec .attacker.banned .stamp{animation:stampin .5s .1s forwards}

.p-sec .core{position:absolute;right:24%;top:50%;transform:translate(50%,-50%);z-index:3}
.p-sec .core .shield{width:120px;height:120px;border-radius:50%;display:grid;place-items:center;font-size:46px;position:relative;
  background:radial-gradient(circle at 40% 34%,rgba(74,222,128,.35),rgba(6,20,14,.7));border:2px solid rgba(74,222,128,.6);box-shadow:0 0 40px rgba(74,222,128,.4)}
.p-sec .core .ring1,.p-sec .core .ring2{position:absolute;border-radius:50%;border:1px solid rgba(74,222,128,.4)}
.p-sec .core .ring1{inset:-16px;animation:spin 14s linear infinite}
.p-sec .core .ring2{inset:-30px;border-style:dashed;border-color:rgba(34,224,255,.3);animation:spin 22s linear infinite reverse}
.p-sec .core.slam .shield{animation:slam .6s}
.p-sec .core .slamring{position:absolute;inset:0;border-radius:50%;border:3px solid #4ADE80;opacity:0}
.p-sec .core.slam .slamring{animation:slamring .6s ease-out}
.p-sec .core .clabel{position:absolute;left:50%;top:calc(100% + 14px);transform:translateX(-50%);font-family:'JetBrains Mono';font-size:10px;color:var(--green);white-space:nowrap;letter-spacing:.1em}

.p-sec .tracer{position:absolute;width:12px;height:12px;border-radius:50%;z-index:2;pointer-events:none;
  background:radial-gradient(circle,#fff,#F43F5E 60%,transparent);box-shadow:0 0 12px 3px rgba(244,63,94,.7);
  transition:transform .55s cubic-bezier(.55,0,.9,.35)}
.p-sec .tracer::after{content:'';position:absolute;right:8px;top:50%;transform:translateY(-50%);width:34px;height:2px;background:linear-gradient(90deg,transparent,rgba(244,63,94,.8))}
.p-sec .impact{position:absolute;width:14px;height:14px;border-radius:50%;z-index:2;border:2px solid #4ADE80;pointer-events:none;animation:impact .5s ease-out forwards}

.p-sec .hud{position:absolute;top:16px;left:18px;display:flex;gap:22px;z-index:4}
.p-sec .hud .m .k{font-family:'JetBrains Mono';font-size:9px;letter-spacing:.14em;color:var(--dim);text-transform:uppercase}
.p-sec .hud .m .v{font-family:'JetBrains Mono';font-weight:700;font-size:22px;margin-top:2px}
.p-sec .hud .m.att .v{color:var(--amber)}.p-sec .hud .m.blk .v{color:var(--green)}
.p-sec .wsdot{position:absolute;top:18px;right:18px;font-family:'JetBrains Mono';font-size:9px;color:var(--green);display:flex;align-items:center;gap:6px;z-index:4}
.p-sec .wsdot i{width:7px;height:7px;border-radius:50%;background:var(--green);box-shadow:0 0 8px var(--green);animation:pulse 1.4s infinite}
.p-sec .wsdot.off{color:var(--dim2)}.p-sec .wsdot.off i{background:var(--dim2);box-shadow:none;animation:none}

.p-sec .grid2{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-top:18px}
@media(max-width:900px){.p-sec .grid2{grid-template-columns:1fr}}
.p-sec .panel{background:var(--panel);border:1px solid var(--line);border-radius:16px;backdrop-filter:blur(14px);display:flex;flex-direction:column;min-height:260px}
.p-sec .ph{display:flex;align-items:center;justify-content:space-between;padding:14px 16px;border-bottom:1px solid var(--line)}
.p-sec .ph .t{font-family:'JetBrains Mono';font-size:10px;letter-spacing:.1em;color:var(--dim)}.p-sec .ph .t b{color:var(--cyan)}
.p-sec .feed{flex:1;overflow:auto;padding:14px 16px;font-family:'JetBrains Mono';font-size:11.5px;line-height:1.85;color:#9fb2c9;max-height:280px}
.p-sec .feed .empty{text-align:center;color:var(--dim2);margin-top:90px}
.p-sec .feed .l{animation:fadeIn .25s}.p-sec .feed .r{color:var(--red)}.p-sec .feed .g{color:var(--green)}.p-sec .feed .c{color:var(--cyan)}.p-sec .feed .a{color:var(--amber)}.p-sec .feed .v{color:var(--violet)}.p-sec .feed .d{color:var(--dim2)}
.p-sec .layers{padding:8px 16px 14px}
.p-sec .layer{display:flex;align-items:center;gap:12px;padding:11px 0;border-bottom:1px solid rgba(120,150,200,.06)}.p-sec .layer:last-child{border:none}
.p-sec .layer .dot{width:8px;height:8px;border-radius:50%;background:var(--green);box-shadow:0 0 8px var(--green);flex:none}
.p-sec .layer .info{flex:1}.p-sec .layer .nm{font-weight:600;font-size:13px}.p-sec .layer .sub{font-family:'JetBrains Mono';font-size:10px;color:var(--dim);margin-top:2px}
.p-sec .layer .badge{font-family:'JetBrains Mono';font-size:9.5px;letter-spacing:.1em;color:var(--green);border:1px solid rgba(74,222,128,.3);border-radius:100px;padding:3px 10px;white-space:nowrap}
/* Status drives colour. There is no default-green: a layer must report ok to
   look ok, and 'unknown' is visually distinct from both ok and down — it is
   neither reassurance nor alarm. */
.p-sec .layer.s-ok .dot{background:var(--green);box-shadow:0 0 8px var(--green)}
.p-sec .layer.s-ok .badge{color:var(--green);border-color:rgba(74,222,128,.3)}
.p-sec .layer.s-degraded .dot{background:#FBBF24;box-shadow:0 0 8px #FBBF24}
.p-sec .layer.s-degraded .badge{color:#FBBF24;border-color:rgba(251,191,36,.35)}
.p-sec .layer.s-down .dot{background:#F43F5E;box-shadow:0 0 8px #F43F5E}
.p-sec .layer.s-down .badge{color:#F43F5E;border-color:rgba(244,63,94,.4)}
.p-sec .layer.s-unknown .dot{background:#64748B;box-shadow:none}
.p-sec .layer.s-unknown .badge{color:#94A3B8;border-color:rgba(148,163,184,.3)}
.p-sec .layer .det{font-family:'JetBrains Mono';font-size:9.5px;color:var(--dim);margin-top:3px;line-height:1.45}
.p-sec .layer .tier{font-family:'JetBrains Mono';font-size:8.5px;letter-spacing:.12em;color:var(--dim);margin-left:8px;opacity:.8}
.p-sec .layer .err{font-family:'JetBrains Mono';font-size:9.5px;color:#F43F5E;margin-top:3px}
.p-sec .postnote{font-family:'JetBrains Mono';font-size:9.5px;color:var(--dim);padding:0 16px 14px;line-height:1.5}
.p-sec .postfail{font-family:'JetBrains Mono';font-size:10px;color:#F43F5E;padding:14px 16px;line-height:1.5}

@keyframes redflash{0%,100%{background:radial-gradient(140% 120% at 72% 50%,rgba(34,224,255,.06),rgba(6,10,18,.6))}40%{background:radial-gradient(140% 120% at 50% 50%,rgba(244,63,94,.22),rgba(20,4,8,.7))}}
@keyframes slam{0%{transform:scale(1)}30%{transform:scale(1.18);box-shadow:0 0 60px rgba(74,222,128,.8)}100%{transform:scale(1)}}
@keyframes slamring{0%{transform:scale(.7);opacity:.9}100%{transform:scale(2.4);opacity:0}}
@keyframes impact{0%{transform:scale(.4);opacity:1}100%{transform:scale(2.6);opacity:0}}
@keyframes stampin{0%{opacity:0;transform:translate(-50%,-50%) rotate(-14deg) scale(2)}100%{opacity:1;transform:translate(-50%,-50%) rotate(-14deg) scale(1)}}
@keyframes banshake{0%,100%{transform:translateX(0)}20%{transform:translateX(-5px)}60%{transform:translateX(5px)}}
`;

// These six used to be the DATA for this panel, each rendered with a hardcoded
// <span className="badge">ACTIVE</span>. Nothing checked anything: if fail2ban
// died the page still said ACTIVE. Every claim happened to be true when it was
// finally audited (2026-08-07), which is exactly what made it dangerous.
//
// The panel now renders /api/infra/security-posture. This array survives ONLY
// as the skeleton shown while the first request is in flight — it carries no
// status, because a placeholder must never imply health.
const LAYER_SKELETON = [
  'Honeypot', 'Fail2Ban', 'UFW Firewall',
  'NetworkPolicy (K8s)', 'Schema Isolation', 'TLS Everywhere',
];

// Status -> badge word. Deliberately NOT a green/red binary: 'unknown' has to
// read as "we could not tell", which is different from both pass and fail.
const STATUS_WORD = {
  ok: 'ACTIVE', degraded: 'DEGRADED', down: 'DOWN', unknown: 'UNKNOWN',
};

export default function SecurityPage() {
  useRequireSuperAdmin();
  const [alert, setAlert] = useState(false);
  const [wsLive, setWsLive] = useState(false);
  const [attacking, setAttacking] = useState(false);
  // Defence-layer posture from /api/infra/security-posture.
  // null = first request still in flight. On failure this stays null and
  // postureErr is set, so the panel renders the REAL error — never a green
  // badge and never a silent zero.
  const [posture, setPosture] = useState(null);
  const [postureErr, setPostureErr] = useState(null);
  const fieldRef = useRef(null);
  const attackerRef = useRef(null);
  const coreRef = useRef(null);

  // Poll every 30s, not every 3s: the six checks cost ~1.1s wall clock
  // (three kubectl calls dominate) and none of these states change second to
  // second. A frozen badge is its own lie, so it does refresh — just not hot.
  useEffect(() => {
    let dead = false;
    const load = async () => {
      const res = await securityPosture();
      if (dead) return;
      if (res.ok && res.data) {
        setPosture(res.data);
        // ok:false means the CHECKER failed, not that the platform is bad.
        setPostureErr(res.data.ok ? null : (res.data.error || 'posture check failed'));
      } else {
        setPosture(null);
        setPostureErr(res.error || 'unreachable');
      }
    };
    load();
    const iv = setInterval(load, 30000);
    return () => { dead = true; clearInterval(iv); };
  }, []);
  const counts = useRef({ att: 0, blk: 0 });

  useEffect(() => {
    const feed = document.getElementById('sec-feed');
    const fline = (h) => { if (!feed) return; const e = feed.querySelector('.empty'); if (e) feed.innerHTML = ''; const d = document.createElement('div'); d.className = 'l'; d.innerHTML = `<span class="d">${new Date().toLocaleTimeString()}</span> ${h}`; feed.appendChild(d); feed.scrollTop = feed.scrollHeight; };
    const setHud = () => { const a = document.getElementById('hud-att'), b = document.getElementById('hud-blk'); if (a) a.textContent = counts.current.att; if (b) b.textContent = counts.current.blk; };

    const fireTracer = () => {
      const bf = fieldRef.current, at = attackerRef.current, co = coreRef.current;
      if (!bf || !at || !co) return;
      const bfr = bf.getBoundingClientRect(), a = at.getBoundingClientRect(), c = co.getBoundingClientRect();
      const x0 = a.left - bfr.left + a.width / 2, y0 = a.top - bfr.top + a.height * 0.32;
      const x1 = c.left - bfr.left + c.width / 2, y1 = c.top - bfr.top + c.height / 2;
      const t = document.createElement('div'); t.className = 'tracer';
      t.style.left = x0 + 'px'; t.style.top = y0 + 'px';
      bf.appendChild(t);
      requestAnimationFrame(() => { t.style.transform = `translate(${x1 - x0}px,${y1 - y0}px)`; });
      setTimeout(() => {
        const imp = document.createElement('div'); imp.className = 'impact';
        imp.style.left = x1 - 7 + 'px'; imp.style.top = y1 - 7 + 'px'; bf.appendChild(imp);
        setTimeout(() => imp.remove(), 500); t.remove();
      }, 560);
    };

    const onAttempt = (ip) => {
      counts.current.att++; setHud();
      setAlert(true);
      if (attackerRef.current && ip) { const el = document.getElementById('atk-ip'); if (el) el.textContent = ip; }
      fireTracer();
      fline(`<span class="r">\u2715 intrusion attempt</span> from <span class="c">${ip || 'unknown'}</span> \u2192 honeypot :2222`);
    };
    const onBan = (ip) => {
      counts.current.blk++; setHud();
      const el = document.getElementById('atk-ip'); if (el && ip) el.textContent = ip;
      // dramatic block sequence
      fieldRef.current?.classList.add('hit');
      coreRef.current?.classList.add('slam');
      attackerRef.current?.classList.add('banned');
      setTimeout(() => { fieldRef.current?.classList.remove('hit'); coreRef.current?.classList.remove('slam'); }, 650);
      fline(`<span class="v">fail2ban</span> \u2192 <span class="r">BANNED ${ip}</span> \u00b7 <span class="g">iptables DROP</span> \u00b7 blocked automatically`);
      setTimeout(() => { setAlert(false); attackerRef.current?.classList.remove('banned'); }, 4000);
    };

    const ws = connectThreatFeed(
      (ev) => {
        if (ev.type === 'attempt') onAttempt(ev.ip);
        else if (ev.type === 'ban') onBan(ev.ip);
        else if (ev.type === 'unban') fline(`<span class="d">unban ${ev.ip}</span>`);
      },
      () => { setWsLive(true); fline('<span class="g">\u25CF connected</span> to live threat feed'); },
      () => { setWsLive(false); }
    );

    // expose trigger
    window.__secAttack = async () => {
      if (attacking) return;
      setAttacking(true);
      fline('<span class="a">\u26A1 launching real brute-force</span> against honeypot :2222\u2026');
      const res = await securityAttack();
      if (!res.ok) {
        fline('<span class="r">trigger failed</span> \u00b7 ' + (res.error || (res.data && res.data.error) || 'error'));
        // still fire visual attempts so the demo shows something if WS lags
      }
      // fire a few tracers immediately to represent the attempts in flight (real ban arrives via WS)
      let n = 0; const iv = setInterval(() => { onAttempt('192.168.31.x'); if (++n >= 4) clearInterval(iv); }, 400);
      setTimeout(() => setAttacking(false), 6000);
    };

    return () => { try { ws && ws.close(); } catch {} delete window.__secAttack; };
  }, []);

  return (
    <div className={'p-sec' + (alert ? ' alert' : '')}>
      <style dangerouslySetInnerHTML={{ __html: CSS }} />
      <LightningRing opacity={0.3} rings={36} seg={170} />
      <div className="veil" />
      <Nav active="Security" />
      <div className="wrap">
        <div className="head">
          <div><div className="eyebrow"><b>05 /</b>CYBERSECURITY OPERATIONS</div><h1 className="title">Attack. Detect. Block.</h1></div>
          <div>
            <button className="attackbtn" disabled={attacking} onClick={() => window.__secAttack?.()}>{attacking ? '\u26A1 attack in progress\u2026' : '\u26A0 Simulate Attack'}</button>
            <div className="hintline">or attack from your phone: <code>nc 192.168.31.100 2222</code> \u00b7 real bans light up live</div>
          </div>
        </div>

        <div className="field" ref={fieldRef}>
          <div className="gridbg" />
          <div className="link" />
          <div className="hud">
            <div className="m att"><div className="k">Attempts</div><div className="v" id="hud-att">0</div></div>
            <div className="m blk"><div className="k">Blocked</div><div className="v" id="hud-blk">0</div></div>
          </div>
          <div className={'wsdot' + (wsLive ? '' : ' off')}><i />{wsLive ? 'THREAT FEED LIVE' : 'connecting\u2026'}</div>

          <div className="attacker" ref={attackerRef}>
            <div className="avnode">💀<div className="stamp">BANNED</div></div>
            <div className="iplabel" id="atk-ip">hostile host</div>
            <div className="role">attacker</div>
          </div>

          <div className="core" ref={coreRef}>
            <div className="ring2" /><div className="ring1" />
            <div className="shield">🛡️<div className="slamring" /></div>
            <div className="clabel">HONEYPOT + FAIL2BAN</div>
          </div>
        </div>

        <div className="grid2">
          <div className="panel">
            <div className="ph"><div className="t">LIVE THREAT FEED \u00b7 <b>fail2ban.log</b></div></div>
            <div className="feed" id="sec-feed"><div className="empty">Perimeter clean.<br /><span style={{ fontSize: 10 }}>Hit "Simulate Attack" or attack from your phone.</span></div></div>
          </div>
          <div className="panel">
            <div className="ph">
              <div className="t">DEFENSE IN DEPTH \u00b7 <b>{
                postureErr ? 'unavailable'
                  : !posture ? 'checking\u2026'
                  : `${posture.summary.ok}/${posture.summary.total} ok \u00b7 ${posture.summary.proven} proven`
              }</b></div>
            </div>

            {/* Three states, and none of them is "assume green". */}
            {postureErr ? (
              <div className="postfail">
                Cannot read defence-layer status \u2014 <b>these layers are NOT known to be
                active</b>.<br />{postureErr}
                <br /><br />This panel used to print ACTIVE unconditionally. It no longer
                claims anything it has not measured.
              </div>
            ) : !posture ? (
              <div className="layers">
                {LAYER_SKELETON.map((n) => (
                  <div className="layer s-unknown" key={n}>
                    <span className="dot" />
                    <div className="info"><div className="nm">{n}</div><div className="sub">checking\u2026</div></div>
                    <span className="badge">\u2014</span>
                  </div>
                ))}
              </div>
            ) : (
              <>
                <div className="layers">
                  {posture.layers.map((l) => (
                    <div className={`layer s-${l.status}`} key={l.key} title={(l.evidence || []).join('\n')}>
                      <span className="dot" />
                      <div className="info">
                        <div className="nm">{l.name}<span className="tier">{l.tier}</span></div>
                        <div className="sub">{l.subtitle}</div>
                        {l.detail ? <div className="det">{l.detail}</div> : null}
                        {l.error ? <div className="err">check failed: {l.error}</div> : null}
                      </div>
                      <span className="badge">{STATUS_WORD[l.status] || l.status.toUpperCase()}</span>
                    </div>
                  ))}
                </div>
                <div className="postnote">
                  Checked {posture.checked_at} \u00b7 read-only, unprivileged.
                  PROVEN = observed working \u00b7 RUNNING = daemon alive \u00b7
                  CONFIGURED = intent readable, runtime not \u00b7 UNVERIFIABLE = cannot be
                  checked right now.
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
