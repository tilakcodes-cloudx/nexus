'use client';
import { useEffect, useRef, useState } from 'react';
import Nav from '@/components/Nav';
import LightningRing from '@/components/LightningRing';
import { createTenant, listTenants, getMySite } from '@/lib/api';
import { getUser } from '@/lib/auth';
import { useRouter } from 'next/navigation';

const CSS = `
.p-my .grid{display:grid;grid-template-columns:420px 1fr;gap:22px;margin-top:30px}
@media(max-width:960px){.p-my .grid{grid-template-columns:1fr}}
.p-my .form{padding:26px}
.p-my .field{margin-bottom:18px}
.p-my .field label{display:block;font-family:'JetBrains Mono';font-size:10px;letter-spacing:.14em;color:var(--dim);text-transform:uppercase;margin-bottom:8px}
.p-my .field input,.p-my .field textarea{width:100%;background:rgba(0,0,0,.35);border:1px solid var(--line);border-radius:10px;padding:13px 14px;color:var(--hi);font-family:'Inter';font-size:14px;outline:none;transition:.25s}
.p-my .field textarea{font-family:'JetBrains Mono';font-size:12px;line-height:1.55;min-height:120px;resize:vertical}
.p-my .field input:focus,.p-my .field textarea:focus{border-color:rgba(34,224,255,.5);box-shadow:0 0 0 3px rgba(34,224,255,.1)}
.p-my .subprev{margin-top:8px;font-family:'JetBrains Mono';font-size:13px;color:#bfeaff;background:rgba(34,224,255,.06);border:1px solid rgba(34,224,255,.2);border-radius:9px;padding:11px 13px;display:flex;align-items:center;gap:8px}
.p-my .subprev .dot{width:7px;height:7px;border-radius:50%;background:var(--green);box-shadow:0 0 8px var(--green)}
.p-my .toggle{display:flex;gap:0;margin-bottom:18px;border:1px solid var(--line);border-radius:10px;overflow:hidden}
.p-my .toggle button{flex:1;background:transparent;border:none;color:var(--dim);font-family:'JetBrains Mono';font-size:11px;letter-spacing:.1em;padding:11px;cursor:pointer;transition:.2s;text-transform:uppercase}
.p-my .toggle button.on{background:linear-gradient(100deg,rgba(34,224,255,.16),rgba(168,85,247,.14));color:#fff}
.p-my .swatchrow{display:flex;align-items:center;gap:10px}
.p-my .swatch{width:46px;height:40px;border-radius:9px;border:1px solid var(--line);flex:none}
.p-my .deploy{width:100%;margin-top:6px;font-family:'Inter';font-weight:700;font-size:14.5px;color:#06121C;background:linear-gradient(100deg,#22E0FF,#A855F7);border:none;border-radius:12px;padding:16px;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:10px;transition:.25s;box-shadow:0 10px 30px rgba(120,220,255,.26)}
.p-my .deploy:hover:not(:disabled){transform:translateY(-2px);box-shadow:0 16px 44px rgba(168,85,247,.36)}
.p-my .deploy:disabled{opacity:.6;cursor:not-allowed}
.p-my .stage{padding:26px;min-height:520px;display:flex;flex-direction:column}
.p-my .stagehd{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px}
.p-my .stagehd .t{font-family:'JetBrains Mono';font-size:10px;letter-spacing:.14em;color:var(--dim);text-transform:uppercase}
.p-my .steps{display:flex;flex-direction:column;gap:11px;margin-bottom:20px}
.p-my .step{display:flex;align-items:center;gap:12px;font-family:'JetBrains Mono';font-size:12.5px;color:var(--dim2);transition:.3s}
.p-my .step .ic{width:24px;height:24px;border-radius:50%;border:1px solid var(--line);display:grid;place-items:center;font-size:11px;flex:none}
.p-my .step.run{color:#bfeaff}.p-my .step.run .ic{border-color:var(--cyan);color:var(--cyan)}
.p-my .step.done{color:var(--green)}.p-my .step.done .ic{border-color:var(--green);background:rgba(74,222,128,.12);color:var(--green)}
.p-my .spinner{width:11px;height:11px;border:2px solid rgba(34,224,255,.3);border-top-color:var(--cyan);border-radius:50%;animation:spin .7s linear infinite}
.p-my .preview{flex:1;border:1px solid var(--line);border-radius:14px;overflow:hidden;background:#fff;min-height:220px}
.p-my .preview iframe{width:100%;height:100%;min-height:220px;border:none}
.p-my .errbox{margin-top:16px;background:rgba(255,107,127,.08);border:1px solid rgba(255,107,127,.4);border-radius:14px;padding:18px 20px;animation:born .5s ease both}
.p-my .errbox .lbl{font-family:'JetBrains Mono';font-size:10px;letter-spacing:.16em;color:#ff6b7f;text-transform:uppercase;margin-bottom:8px}
.p-my .errbox .msg{font-family:'JetBrains Mono';font-size:12.5px;color:#ff9aa8;line-height:1.55;word-break:break-word}
.p-my .step.fail{color:#ff6b7f}
.p-my .step.fail .ic{border-color:#ff6b7f;background:rgba(255,107,127,.12);color:#ff6b7f}
.p-my .livebox{margin-top:16px;background:linear-gradient(100deg,rgba(74,222,128,.08),rgba(34,224,255,.06));border:1px solid rgba(74,222,128,.3);border-radius:14px;padding:18px 20px;animation:born .5s ease both}
.p-my .livebox .lbl{font-family:'JetBrains Mono';font-size:10px;letter-spacing:.16em;color:var(--green);text-transform:uppercase;margin-bottom:8px}
.p-my .livebox a{font-family:'JetBrains Mono';font-size:16px;color:#fff;text-decoration:none;display:inline-flex;align-items:center;gap:9px;word-break:break-all}
.p-my .livebox a:hover{color:var(--cyan)}
.p-my .empty{flex:1;display:grid;place-items:center;color:var(--dim2);font-family:'JetBrains Mono';font-size:12px;text-align:center;border:1px dashed var(--line);border-radius:14px}
.p-my .uploadbox{display:flex;flex-direction:column;align-items:center;gap:6px;padding:26px;border:1.5px dashed rgba(34,224,255,.35);border-radius:12px;cursor:pointer;transition:.25s;background:rgba(34,224,255,.03);text-align:center}
.p-my .uploadbox:hover{border-color:var(--cyan);background:rgba(34,224,255,.07)}
.p-my .uploadbox .upic{font-size:26px}
.p-my .uploadbox span:nth-child(2){font-family:'Inter';font-size:14px;color:#fff;font-weight:600}
.p-my .uploadbox .upsub{font-family:'JetBrains Mono';font-size:11px;color:var(--dim)}
`;

// Turn simple form fields into a clean HTML page.
function buildHtml({ heading, tagline, about, color }) {
  return `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${heading}</title>
<style>*{margin:0;padding:0;box-sizing:border-box}body{font-family:system-ui,sans-serif;background:#0a0a12;color:#fff;min-height:100vh;display:flex;align-items:center;justify-content:center;text-align:center;padding:40px}
.c{max-width:620px}h1{font-size:clamp(34px,7vw,64px);background:linear-gradient(120deg,${color},#a855f7);-webkit-background-clip:text;background-clip:text;color:transparent;margin-bottom:18px;line-height:1.05}
.tag{font-size:19px;color:#9fb0c4;margin-bottom:26px}.about{font-size:15px;line-height:1.7;color:#c9d3e0}</style></head>
<body><div class="c"><h1>${heading}</h1><p class="tag">${tagline}</p><p class="about">${about}</p></div></body></html>`;
}

const STEPS = ['Provisioning namespace', 'Creating pods', 'Configuring service', 'Publishing your HTML', 'Opening subdomain', 'Live'];

export default function MySitePage() {
  const router = useRouter();
  const [user, setUser] = useState(null);

  const [company, setCompany] = useState('');
  const [mode, setMode] = useState('simple'); // simple | advanced
  const [heading, setHeading] = useState('');
  const [tagline, setTagline] = useState('');
  const [about, setAbout] = useState('');
  const [color, setColor] = useState('#22E0FF');
  const [rawHtml, setRawHtml] = useState('<h1>Hello from my site</h1>');

  const [running, setRunning] = useState(false);
  const [stepStates, setStepStates] = useState({});
  const [liveUrl, setLiveUrl] = useState(null);
  const [deployError, setDeployError] = useState(null);
  const [existing, setExisting] = useState(null);

  // Redirect super-admins to their own dashboard; this page is for tenant-users.
  useEffect(() => {
    const u = getUser();
    setUser(u);
    if (!u) { router.replace('/login'); return; }
    if (u.is_super_admin) { router.replace('/tenants'); return; }
    // If this tenant already has a live site, load it so it can be edited.
    if (u.tenant) {
      setCompany(u.tenant);
      setLiveUrl(`https://${u.tenant}.${process.env.NEXT_PUBLIC_BASE_DOMAIN}`);
      getMySite().then((res) => {
        if (res.ok && res.data) {
          if (res.data.name) setCompany(res.data.name);
          if (res.data.theme_color) setColor(res.data.theme_color);
          if (res.data.site_html && res.data.site_html.trim()) {
            setRawHtml(res.data.site_html);
            setMode('advanced');
          }
        }
      });
    }
  }, [router]);

  const sub = (company.toLowerCase().trim().split(/\s+/)[0].replace(/[^a-z0-9]/g, '') || 'yourcompany');

  const finalHtml = mode === 'simple'
    ? buildHtml({ heading: heading || company || 'My Company', tagline, about, color })
    : rawHtml;

  const mark = (i, s) => setStepStates((p) => ({ ...p, [i]: s }));

  const deploy = async () => {
    if (running || !company.trim()) return;
    setRunning(true);
    setLiveUrl(null);
    setDeployError(null);
    setStepStates({});

    const apiPromise = createTenant({
      name: company,
      admin_email: (user?.username || 'user') + '@' + sub + '.local',
      theme_color: color,
      subdomain: sub,
      site_html: finalHtml,
    });

    // animate the steps while the real provisioning runs
    for (let i = 0; i < STEPS.length; i++) {
      mark(i, 'run');
      await new Promise((r) => setTimeout(r, i === STEPS.length - 1 ? 200 : 900));
      mark(i, 'done');
    }

    const api = await apiPromise;
    setRunning(false);
    if (api.ok || api.status === 201) {
      setLiveUrl(`https://${sub}.${process.env.NEXT_PUBLIC_BASE_DOMAIN}`);
      setDeployError(null);
    } else {
      // Real failure. Do NOT claim the site is live.
      const d = api.data || {};
      const msg = d.detail || d.site_html || d.subdomain || d.error
        || api.error || `Deploy failed (status ${api.status || 'network error'})`;
      setDeployError(String(msg));
      setLiveUrl(null);
      mark(STEPS.length - 1, 'fail');
    }
  };

  return (
    <div className="p-my">
      <style dangerouslySetInnerHTML={{ __html: CSS }} />
      <LightningRing opacity={0.4} rings={38} seg={185} />
      <div className="veil" />
      <Nav active="My Site" />
      <div className="wrap">
        <div className="eyebrow"><b>01 /</b>YOUR SPACE ON NEXUS</div>
        <h1 className="title">Launch your site.</h1>
        <p className="lead">Give your company a name, design your page, and deploy. Your site goes live at your own subdomain on <code>{process.env.NEXT_PUBLIC_BASE_DOMAIN}</code> — real infrastructure, reachable by anyone, in seconds.</p>

        <div className="grid">
          {/* ---- left: the builder ---- */}
          <div className="card form">
            <div className="field">
              <label>Company name</label>
              <input value={company} onChange={(e) => setCompany(e.target.value)} placeholder="e.g. Acme Labs" />
              <div className="subprev"><span className="dot" />{sub}.{process.env.NEXT_PUBLIC_BASE_DOMAIN}</div>
            </div>

            <div className="toggle">
              <button className={mode === 'simple' ? 'on' : ''} onClick={() => setMode('simple')}>Simple</button>
              <button className={mode === 'advanced' ? 'on' : ''} onClick={() => setMode('advanced')}>Advanced HTML</button>
            </div>

            {mode === 'simple' ? (
              <>
                <div className="field"><label>Heading</label><input value={heading} onChange={(e) => setHeading(e.target.value)} placeholder={company || 'My Company'} /></div>
                <div className="field"><label>Tagline</label><input value={tagline} onChange={(e) => setTagline(e.target.value)} placeholder="What you do, in one line" /></div>
                <div className="field"><label>About</label><textarea value={about} onChange={(e) => setAbout(e.target.value)} placeholder="A few sentences about your company…" style={{ minHeight: 90 }} /></div>
                <div className="field"><label>Accent color</label>
                  <div className="swatchrow"><div className="swatch" style={{ background: color }} /><input value={color} onChange={(e) => setColor(e.target.value)} style={{ flex: 1, fontFamily: 'JetBrains Mono' }} /></div>
                </div>
              </>
            ) : (
              <>
              <div className="field">
                <label>Upload your HTML file</label>
                <label className="uploadbox">
                  <input type="file" accept=".html,.htm,text/html" style={{ display: 'none' }}
                    onChange={(e) => {
                      const f = e.target.files && e.target.files[0];
                      if (!f) return;
                      const reader = new FileReader();
                      reader.onload = (ev) => setRawHtml(String(ev.target.result || ''));
                      reader.readAsText(f);
                    }} />
                  <span className="upic">📄</span>
                  <span>Click to upload a .html file</span>
                  <span className="upsub">or paste your HTML below</span>
                </label>
              </div>
              <div className="field"><label>Your HTML (index.html)</label><textarea value={rawHtml} onChange={(e) => setRawHtml(e.target.value)} style={{ minHeight: 200 }} /></div>
              </>
            )}

            <button className="deploy" disabled={running || !company.trim()} onClick={deploy}>
              {running ? '▸ DEPLOYING…' : liveUrl ? '▸ REDEPLOY' : '▸ DEPLOY MY SITE'}
            </button>
          </div>

          {/* ---- right: the stage ---- */}
          <div className="card stage">
            <div className="stagehd">
              <div className="t">Deployment</div>
              <div className="t" style={{ color: running ? 'var(--cyan)' : liveUrl ? 'var(--green)' : 'var(--dim2)' }}>
                {running ? 'PROVISIONING' : liveUrl ? 'LIVE' : 'READY'}
              </div>
            </div>

            {(running || liveUrl) && (
              <div className="steps">
                {STEPS.map((s, i) => (
                  <div key={i} className={'step' + (stepStates[i] ? ' ' + stepStates[i] : '')}>
                    <span className="ic">{stepStates[i] === 'run' ? <span className="spinner" /> : stepStates[i] === 'done' ? '✓' : i + 1}</span>
                    {s}
                  </div>
                ))}
              </div>
            )}

            {liveUrl && !running && (
              <div className="livebox">
                <div className="lbl">● Your site is live</div>
                <a href={liveUrl} target="_blank" rel="noreferrer">{liveUrl} ↗</a>
              </div>
            )}
            {deployError && !running && (
              <div className="errbox">
                <div className="lbl">✕ Deploy failed — site not updated</div>
                <div className="msg">{deployError}</div>
              </div>
            )}

            <div className="stagehd" style={{ marginTop: 18 }}><div className="t">Live preview</div></div>
            {company ? (
              <div className="preview"><iframe title="preview" srcDoc={finalHtml} /></div>
            ) : (
              <div className="empty">Enter a company name to preview your site</div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
