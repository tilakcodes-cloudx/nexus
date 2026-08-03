'use client';
import { useEffect, useState } from 'react';
import Nav from '@/components/Nav';
import { driftReport } from '@/lib/api';
import { useRequireSuperAdmin } from '@/lib/guards';

const CSS = `
.p-drift{padding-bottom:80px}
.p-drift .mono{font-family:'JetBrains Mono'}
.p-drift .sec{margin-top:26px}
.p-drift .sech{display:flex;align-items:center;gap:11px;margin-bottom:12px;flex-wrap:wrap}
.p-drift .sech h2{font-size:15px;font-weight:700;letter-spacing:-.01em}
.p-drift .sech .hid{font-family:'JetBrains Mono';font-size:9px;color:var(--dim2);letter-spacing:.14em}
.p-drift .panel{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:18px 20px;backdrop-filter:blur(14px)}
.p-drift .note{font-size:12.5px;color:var(--dim);line-height:1.65;margin-top:9px}
.p-drift .note b{color:#c9d4e4;font-weight:600}

.p-drift .chip{font-family:'JetBrains Mono';font-size:9px;letter-spacing:.14em;text-transform:uppercase;padding:3px 9px;border-radius:100px;border:1px solid;display:inline-block;white-space:nowrap}
.p-drift .chip.clean{color:var(--green);border-color:rgba(74,222,128,.35);background:rgba(74,222,128,.07)}
.p-drift .chip.drift{color:var(--amber);border-color:rgba(251,191,36,.35);background:rgba(251,191,36,.07)}
.p-drift .chip.unknown{color:var(--red);border-color:rgba(244,63,94,.35);background:rgba(244,63,94,.07)}

/* verdict banner */
.p-drift .verdict{border-radius:20px;padding:24px 26px;border:1px solid}
.p-drift .verdict.clean{background:radial-gradient(120% 140% at 12% 0%,rgba(74,222,128,.09),rgba(10,14,24,.6));border-color:rgba(74,222,128,.28)}
.p-drift .verdict.drift{background:radial-gradient(120% 140% at 12% 0%,rgba(251,191,36,.09),rgba(10,14,24,.6));border-color:rgba(251,191,36,.3)}
.p-drift .verdict.unknown{background:radial-gradient(120% 140% at 12% 0%,rgba(244,63,94,.1),rgba(10,14,24,.6));border-color:rgba(244,63,94,.35)}
.p-drift .verdict .amt{font-family:'JetBrains Mono';font-weight:800;font-size:42px;letter-spacing:-.02em;line-height:1.05;margin-top:6px}
.p-drift .verdict.clean .amt{color:var(--green)}
.p-drift .verdict.drift .amt{color:var(--amber)}
.p-drift .verdict.unknown .amt{color:var(--red)}
.p-drift .verdict .sub{font-family:'JetBrains Mono';font-size:12.5px;color:var(--dim);margin-top:8px;line-height:1.7}

/* signal cards */
.p-drift .sigs{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:820px){.p-drift .sigs{grid-template-columns:1fr}}
.p-drift .sig{border:1px solid var(--line);border-radius:14px;padding:16px 18px;background:var(--glass)}
.p-drift .sig .k{font-family:'JetBrains Mono';font-size:9.5px;letter-spacing:.14em;color:var(--dim);text-transform:uppercase}
.p-drift .sig .v{font-family:'JetBrains Mono';font-weight:800;font-size:26px;letter-spacing:-.02em;margin-top:6px}
.p-drift .sig .s{font-family:'JetBrains Mono';font-size:11.5px;color:var(--dim2);margin-top:6px;line-height:1.6}

/* findings */
.p-drift .finding{border:1px solid rgba(251,191,36,.3);background:rgba(251,191,36,.05);border-radius:12px;padding:12px 15px;margin-top:9px}
.p-drift .finding .fk{font-family:'JetBrains Mono';font-size:10px;letter-spacing:.1em;text-transform:uppercase;color:var(--amber)}
.p-drift .finding .fv{font-family:'JetBrains Mono';font-size:13px;color:#c9d4e4;margin-top:5px;word-break:break-all}
.p-drift .finding .fw{font-size:12px;color:var(--dim);margin-top:6px;line-height:1.6}

.p-drift .sets{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
@media(max-width:900px){.p-drift .sets{grid-template-columns:1fr 1fr}}
.p-drift .set{border:1px solid var(--line);border-radius:12px;padding:13px 15px;background:var(--glass)}
.p-drift .set .k{font-family:'JetBrains Mono';font-size:9px;letter-spacing:.12em;color:var(--dim);text-transform:uppercase}
.p-drift .set .n{font-family:'JetBrains Mono';font-weight:800;font-size:22px;margin-top:4px;color:#c9d4e4}
.p-drift .set .l{font-family:'JetBrains Mono';font-size:10.5px;color:var(--dim2);margin-top:6px;line-height:1.65;word-break:break-all}

.p-drift .planline{font-family:'JetBrains Mono';font-size:12px;color:#c9d4e4;padding:7px 0;border-bottom:1px solid var(--line);word-break:break-all}
.p-drift .planline:last-child{border-bottom:none}
.p-drift .err{border:1px solid rgba(244,63,94,.4);background:rgba(244,63,94,.07);border-radius:14px;padding:18px 20px}
.p-drift .err .t{font-family:'JetBrains Mono';font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:var(--red)}
.p-drift .err .m{font-family:'JetBrains Mono';font-size:13px;color:#c9d4e4;margin-top:9px;line-height:1.7;word-break:break-word}
`;

// Human labels for the raw finding keys, plus WHY each one matters. The keys
// alone are terse enough to be misread, and every one of these has already
// happened at least once on this platform.
const FINDING_META = {
  untracked_by_terraform: {
    label: 'Live but untracked by Terraform',
    why: 'These tenants exist and serve traffic, but Terraform holds no state for them. ' +
         '`terraform plan` reports "No changes" over them because plan compares CONFIGURED ' +
         'resources to reality — an unconfigured tenant is not a discrepancy, it is invisible. ' +
         'This is the exact case plan cannot catch, and the reason this signal exists.',
  },
  phantom_in_terraform: {
    label: 'Phantom in Terraform state',
    why: 'Terraform still holds resources for a tenant whose namespace is gone — typically a ' +
         'UI delete, which knows nothing about Terraform. An apply would try to CREATE them ' +
         'into a namespace that no longer exists and fail.',
  },
  django_without_namespace: {
    label: 'Django row with no namespace',
    why: 'Django believes it provisioned a tenant the cluster does not have. Either provisioning ' +
         'failed after the DB write, or the namespace was deleted out from under it.',
  },
  namespace_without_django: {
    label: 'Namespace with no Django row',
    why: 'A tenant namespace nothing in Django owns — hand-made, a leftover probe, or a failed teardown.',
  },
  missing_from_cost_allowlist: {
    label: 'Missing from the cost allowlist',
    why: 'REAL_TENANTS in infra/views.py does not list this live tenant, so the AWS cost ' +
         'dashboard is under-counting. This is a manual one-line edit that is easy to forget.',
  },
  stale_in_cost_allowlist: {
    label: 'Stale in the cost allowlist',
    why: 'REAL_TENANTS lists a tenant that no longer exists. Prometheus series outlive the ' +
         'namespace, so the cost dashboard keeps billing a dead tenant.',
  },
};

function fmtAge(s) {
  if (s == null) return '—';
  if (s < 90) return `${s}s ago`;
  if (s < 5400) return `${Math.round(s / 60)}m ago`;
  return `${(s / 3600).toFixed(1)}h ago`;
}

export default function DriftPage() {
  useRequireSuperAdmin();
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  const [raw, setRaw] = useState(null);

  useEffect(() => {
    let alive = true;
    (async () => {
      const r = await driftReport();
      if (!alive) return;
      if (!r.ok) return setErr(r.error || 'request failed');
      // ok:false means the ANSWER cannot be trusted — not that something drifted.
      // Render the real error instead of a verdict, never a reassuring blank.
      if (!r.data?.ok) { setRaw(r.data); return setErr(`${r.data?.stage || 'backend'}: ${r.data?.error || 'unknown'}`); }
      setD(r.data);
    })();
    return () => { alive = false; };
  }, []);

  if (err) {
    const s1 = raw?.signal1;
    return (
      <>
        <style dangerouslySetInnerHTML={{ __html: CSS }} />
        <div className="wrap p-drift">
          <Nav active="Drift" />
          <div className="sec">
            <div className="sech"><h2>Drift detector</h2><span className="chip unknown">cannot tell</span></div>
            <div className="err">
              <div className="t">verdict UNKNOWN — this is NOT &quot;clean&quot;</div>
              <div className="m">{err}</div>
              <div className="note">
                The detector could not produce a trustworthy answer, so it refuses to render one.
                A drift check that reports green because it failed is worse than no check at all —
                it manufactures confidence. Investigate with{' '}
                <span className="mono">systemctl status nexus-drift.timer nexus-drift.service</span> and{' '}
                <span className="mono">journalctl -u nexus-drift.service -n 60</span>.
              </div>
            </div>
            {s1 && s1.status && (
              <div className="panel" style={{ marginTop: 14 }}>
                <div className="note">
                  <b>Signal 1 still ran</b> and reported <b>{s1.status}</b>. It is computed live and does
                  not depend on the cached terraform plan, so it remains meaningful even while Signal 2 is
                  unavailable. It is not sufficient on its own.
                </div>
              </div>
            )}
          </div>
        </div>
      </>
    );
  }

  if (!d) {
    return (
      <>
        <style dangerouslySetInnerHTML={{ __html: CSS }} />
        <div className="wrap p-drift"><Nav active="Drift" />
          <div className="sec"><div className="panel"><span className="mono" style={{ fontSize: 12 }}>checking…</span></div></div>
        </div>
      </>
    );
  }

  const s1 = d.signal1 || {};
  const s2 = d.signal2 || {};
  const cache = d.signal2_cache || {};
  const verdict = d.verdict || 'UNKNOWN';
  const vclass = verdict === 'CLEAN' ? 'clean' : verdict === 'DRIFT' ? 'drift' : 'unknown';
  const findings = Object.entries(s1.findings || {}).filter(([, v]) => v && v.length);

  return (
    <>
      <style dangerouslySetInnerHTML={{ __html: CSS }} />
      <div className="wrap p-drift">
        <Nav active="Drift" />

        <div className="sec">
          <div className="sech">
            <h2>Drift detector</h2>
            <span className="hid">DOES TERRAFORM STILL DESCRIBE REALITY?</span>
            <span className="chip clean">read-only</span>
          </div>

          <div className={`verdict ${vclass}`}>
            <div className="mono" style={{ fontSize: 10, letterSpacing: '.14em', color: 'var(--dim)' }}>VERDICT</div>
            <div className="amt">{verdict}</div>
            <div className="sub">
              {verdict === 'CLEAN' &&
                'Both signals agree: every live tenant is tracked, and terraform plan reports no changes.'}
              {verdict === 'DRIFT' &&
                'Real drift found. This is a SUCCESSFUL detection — the answer is trustworthy, and it says something needs reconciling.'}
              {verdict === 'UNKNOWN' &&
                'The detector could not tell. Treat this as worse than DRIFT, not better.'}
            </div>
            <div className="sub" style={{ marginTop: 10 }}>
              signal 1 checked live at {d.checked_at} · signal 2 from the hourly timer, {fmtAge(cache.age_seconds)}
              {cache.generated_at_iso ? ` (${cache.generated_at_iso})` : ''}
            </div>
          </div>
        </div>

        {/* ---- the two signals ---- */}
        <div className="sec">
          <div className="sech"><h2>Signals</h2><span className="hid">TWO, BECAUSE NEITHER IS SUFFICIENT ALONE</span></div>
          <div className="sigs">
            <div className="sig">
              <div className="k">Signal 1 · three-way set diff</div>
              <div className="v" style={{ color: s1.status === 'CLEAN' ? 'var(--green)' : 'var(--amber)' }}>
                {s1.status || '—'}
              </div>
              <div className="s">
                live namespaces vs Django rows vs Terraform state, computed live on every request.
                This is the only signal that can see an <b>untracked tenant</b> —
                <span style={{ color: 'var(--amber)' }}> terraform plan structurally cannot</span>.
              </div>
            </div>
            <div className="sig">
              <div className="k">Signal 2 · terraform plan -detailed-exitcode</div>
              <div className="v" style={{ color: s2.status === 'CLEAN' ? 'var(--green)' : 'var(--amber)' }}>
                {s2.status || '—'}
              </div>
              <div className="s">
                exit {String(s2.exit_code)} · {s2.summary || '—'}<br />
                0 = clean, 2 = drift, anything else = UNKNOWN. Exit 1 is never read as clean.
              </div>
            </div>
          </div>
        </div>

        {/* ---- findings ---- */}
        {findings.length > 0 && (
          <div className="sec">
            <div className="sech"><h2>Signal 1 findings</h2><span className="chip drift">{findings.length}</span></div>
            <div className="panel">
              {findings.map(([k, items]) => {
                const meta = FINDING_META[k] || { label: k, why: '' };
                return (
                  <div className="finding" key={k}>
                    <div className="fk">{meta.label}</div>
                    <div className="fv">{items.join(', ')}</div>
                    {meta.why && <div className="fw">{meta.why}</div>}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* ---- pending terraform changes ---- */}
        {s2.status === 'DRIFT' && (s2.detail || []).length > 0 && (
          <div className="sec">
            <div className="sech"><h2>Pending Terraform changes</h2><span className="chip drift">{s2.detail.length}</span></div>
            <div className="panel">
              {s2.detail.map((line, i) => <div className="planline" key={i}>{line}</div>)}
              <div className="note">
                Reported only. <b>Nothing here reconciles anything</b> — the detector permits exactly one
                terraform subcommand ({(d.allowed_terraform_subcommands || []).join(', ')}) and refuses every
                mutating one by raising, so there is no code path from this page to an apply.
              </div>
            </div>
          </div>
        )}

        {/* ---- the sets ---- */}
        <div className="sec">
          <div className="sech"><h2>What each source believes</h2><span className="hid">RAW SETS</span></div>
          <div className="sets">
            <div className="set">
              <div className="k">Live namespaces</div>
              <div className="n">{(s1.live_namespaces || []).length}</div>
              <div className="l">{(s1.live_namespaces || []).join(', ') || '—'}</div>
            </div>
            <div className="set">
              <div className="k">Django rows</div>
              <div className="n">{(s1.django_rows || []).length}</div>
              <div className="l">{(s1.django_rows || []).join(', ') || '—'}</div>
            </div>
            <div className="set">
              <div className="k">Terraform state</div>
              <div className="n">{(s1.terraform_state_keys || []).length}</div>
              <div className="l">{(s1.terraform_state_keys || []).join(', ') || '—'}</div>
            </div>
            <div className="set">
              <div className="k">Cost allowlist</div>
              <div className="n">{(s1.cost_allowlist || []).length}</div>
              <div className="l">{(s1.cost_allowlist || []).join(', ') || '—'}</div>
            </div>
          </div>
          <div className="note">
            Terraform state counts tenants it TRACKS, read straight from nexus.tfstate — no state lock, no
            binary, so this works even when the cluster is unreachable. A tenant appearing in the first
            column but not the third is invisible to <span className="mono">terraform plan</span> entirely.
          </div>
        </div>

        {/* ---- scope ---- */}
        <div className="sec">
          <div className="sech"><h2>What this does not do</h2><span className="hid">SCOPE</span></div>
          <div className="panel">
            <div className="note">
              <b>It detects. It does not reconcile.</b> There is deliberately no auto-import and no
              auto-<span className="mono">state rm</span>: automatic reconciliation waits until this detector
              has run long enough to show how often drift actually appears, which is a separate decision.
            </div>
            <div className="note">
              <b>Alerting is a journal entry, not a pager.</b> A non-zero run triggers
              <span className="mono"> nexus-drift-failure.service</span>, which writes to the journal. This box
              has no mail transport and no push channel — do not rely on being woken up.
            </div>
            <div className="note">
              <b>A clean verdict is not a disaster-recovery guarantee.</b> Django still owns the namespace,
              Deployment, Service, HPA, Ingress and cert for most tenants. Terraform describing reality is not
              the same as Terraform being able to rebuild it.
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
