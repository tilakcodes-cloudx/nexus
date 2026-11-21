'use client';
import { useEffect, useState } from 'react';
import Nav from '@/components/Nav';
import { costReport } from '@/lib/api';
import { useRequireSuperAdmin } from '@/lib/guards';

const CSS = `
.p-cost{padding-bottom:80px}
.p-cost .mono{font-family:'JetBrains Mono'}
.p-cost .chip{font-family:'JetBrains Mono';font-size:9px;letter-spacing:.14em;text-transform:uppercase;padding:3px 9px;border-radius:100px;border:1px solid;display:inline-block;white-space:nowrap}
.p-cost .chip.live{color:var(--green);border-color:rgba(74,222,128,.35);background:rgba(74,222,128,.07)}
.p-cost .chip.partial{color:var(--amber);border-color:rgba(251,191,36,.35);background:rgba(251,191,36,.07)}
.p-cost .chip.proj{color:var(--violet);border-color:rgba(168,85,247,.45);background:rgba(168,85,247,.1)}
.p-cost .chip.blocked{color:var(--red);border-color:rgba(244,63,94,.35);background:rgba(244,63,94,.07)}
.p-cost .chip.res{color:#FBBF24;border-color:rgba(251,191,36,.35);background:rgba(251,191,36,.06)}
.p-cost .chip.meas{color:#22E0FF;border-color:rgba(34,224,255,.35);background:rgba(34,224,255,.06)}

.p-cost .sec{margin-top:26px}
.p-cost .sech{display:flex;align-items:center;gap:11px;margin-bottom:12px;flex-wrap:wrap}
.p-cost .sech h2{font-size:15px;font-weight:700;letter-spacing:-.01em}
.p-cost .sech .hid{font-family:'JetBrains Mono';font-size:9px;color:var(--dim2);letter-spacing:.14em}
.p-cost .panel{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:18px 20px;backdrop-filter:blur(14px)}
.p-cost .note{font-size:12.5px;color:var(--dim);line-height:1.65;margin-top:9px}
.p-cost .note b{color:#c9d4e4;font-weight:600}

/* headline range */
.p-cost .range{background:radial-gradient(120% 140% at 12% 0%,rgba(34,224,255,.09),rgba(10,14,24,.6));border:1px solid rgba(34,224,255,.22);border-radius:20px;padding:24px 26px}
.p-cost .range .big{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap;margin-top:6px}
.p-cost .range .amt{font-family:'JetBrains Mono';font-weight:800;font-size:42px;letter-spacing:-.02em;color:#22E0FF;line-height:1.05}
.p-cost .range .dash{font-size:26px;color:var(--dim2)}
.p-cost .range .spread{font-family:'JetBrains Mono';font-size:12px;color:var(--amber);border:1px solid rgba(251,191,36,.3);padding:5px 11px;border-radius:100px}
.p-cost .range .inr{font-family:'JetBrains Mono';font-size:13px;color:var(--dim);margin-top:7px}

/* over-reservation */
.p-cost .ratios{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:760px){.p-cost .ratios{grid-template-columns:1fr}}
.p-cost .ratio{border:1px solid var(--line);border-radius:14px;padding:16px 18px;background:var(--glass)}
.p-cost .ratio.lead{border-color:rgba(34,224,255,.3);background:rgba(34,224,255,.05)}
.p-cost .ratio .k{font-family:'JetBrains Mono';font-size:9.5px;letter-spacing:.14em;color:var(--dim);text-transform:uppercase}
.p-cost .ratio .v{font-family:'JetBrains Mono';font-weight:800;font-size:32px;letter-spacing:-.02em;margin-top:4px}
.p-cost .ratio.lead .v{color:#22E0FF}
.p-cost .ratio:not(.lead) .v{color:#8A93A6}
.p-cost .ratio .s{font-family:'JetBrains Mono';font-size:11px;color:var(--dim2);margin-top:3px}

/* models */
.p-cost .models{display:grid;grid-template-columns:repeat(2,1fr);gap:14px}
@media(max-width:900px){.p-cost .models{grid-template-columns:1fr}}
.p-cost .model{border:1px solid var(--line);border-radius:16px;padding:18px 19px;background:var(--panel);display:flex;flex-direction:column}
.p-cost .model.lo{border-color:rgba(74,222,128,.3)}
.p-cost .model.hi{border-color:rgba(244,63,94,.3)}
.p-cost .model .mh{display:flex;justify-content:space-between;align-items:flex-start;gap:10px}
.p-cost .model .mn{font-weight:700;font-size:14.5px}
.p-cost .model .ms{font-family:'JetBrains Mono';font-size:10.5px;color:var(--dim2);margin-top:3px}
.p-cost .model .tot{font-family:'JetBrains Mono';font-weight:800;font-size:27px;margin:12px 0 2px;letter-spacing:-.02em}
.p-cost .model.lo .tot{color:var(--green)}.p-cost .model.hi .tot{color:#ff8fa0}
.p-cost .model .tot small{font-size:12px;color:var(--dim);font-weight:500}
.p-cost .lines{margin-top:11px;border-top:1px solid var(--line);padding-top:10px;display:flex;flex-direction:column;gap:5px}
.p-cost .lines .ln{display:flex;justify-content:space-between;font-family:'JetBrains Mono';font-size:11.5px;color:var(--dim)}
.p-cost .lines .ln b{color:#c9d4e4;font-weight:500}
.p-cost .lines .ln.eks b{color:var(--amber)}
.p-cost .model .cav{font-size:11.5px;color:var(--dim);line-height:1.6;margin-top:11px;border-top:1px dashed var(--line);padding-top:10px}

/* availability */
.p-cost .avail{border:1px solid rgba(244,63,94,.3);border-radius:16px;padding:20px 22px;background:linear-gradient(180deg,rgba(244,63,94,.07),rgba(10,14,24,.5))}
.p-cost .avail .pct{font-family:'JetBrains Mono';font-weight:800;font-size:40px;color:#ff8fa0;letter-spacing:-.02em}
.p-cost .avail .grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:14px}
@media(max-width:760px){.p-cost .avail .grid{grid-template-columns:repeat(2,1fr)}}
.p-cost .avail .g{border:1px solid var(--line);border-radius:11px;padding:11px 13px;background:rgba(0,0,0,.22)}
.p-cost .avail .g .k{font-family:'JetBrains Mono';font-size:9px;letter-spacing:.13em;color:var(--dim);text-transform:uppercase}
.p-cost .avail .g .v{font-family:'JetBrains Mono';font-size:18px;font-weight:700;margin-top:3px}
.p-cost .avail .stmt{margin-top:15px;font-size:13.5px;color:#ffd9df;line-height:1.6;font-weight:500}

/* nexus side */
.p-cost .nx{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
@media(max-width:860px){.p-cost .nx{grid-template-columns:1fr}}
.p-cost .nx .c{border:1px solid var(--line);border-radius:14px;padding:15px 17px;background:var(--glass)}
.p-cost .nx .c .k{font-family:'JetBrains Mono';font-size:9.5px;letter-spacing:.13em;color:var(--dim);text-transform:uppercase}
.p-cost .nx .c .v{font-family:'JetBrains Mono';font-size:21px;font-weight:700;color:#c9d4e4;margin-top:5px}
.p-cost .nx .c .m{font-family:'JetBrains Mono';font-size:10.5px;color:var(--cyan);margin-top:6px;line-height:1.6;word-break:break-word}
.p-cost .nx .c .w{font-size:11.5px;color:var(--dim);margin-top:8px;line-height:1.6}

/* free tier */
.p-cost .ft{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:860px){.p-cost .ft{grid-template-columns:1fr}}
.p-cost .ft .c{border:1px solid var(--line);border-radius:14px;padding:16px 18px;background:var(--glass)}
.p-cost .ft .c h4{font-size:13.5px;font-weight:700;margin-bottom:3px}
.p-cost .ft .c .ap{font-family:'JetBrains Mono';font-size:10px;color:var(--amber);margin-bottom:9px}
.p-cost .ft .c ul{margin:0 0 10px 16px;padding:0}
.p-cost .ft .c li{font-size:12px;color:var(--dim);line-height:1.7}
.p-cost .ft .c .eff{font-size:12px;color:#c9d4e4;line-height:1.6;border-top:1px dashed var(--line);padding-top:9px}

/* PROJECTED — deliberately different surface */
.p-cost .projwrap{border:1px dashed rgba(168,85,247,.55);border-radius:16px;padding:20px 22px;
  background:repeating-linear-gradient(135deg,rgba(168,85,247,.055) 0 12px,rgba(10,14,24,.4) 12px 24px)}
.p-cost .projwrap .basis{font-size:12.5px;color:#e0c9ff;line-height:1.65;margin-top:10px;border-left:2px solid rgba(168,85,247,.5);padding-left:11px}
.p-cost .ptab{width:100%;border-collapse:collapse;margin-top:14px;font-family:'JetBrains Mono';font-size:12px}
.p-cost .ptab th{text-align:left;color:var(--dim);font-weight:500;font-size:9.5px;letter-spacing:.13em;text-transform:uppercase;padding:7px 9px;border-bottom:1px solid var(--line)}
.p-cost .ptab td{padding:8px 9px;border-bottom:1px solid rgba(120,150,200,.06);color:#c9d4e4}
.p-cost .ptab tr.over td{color:#ff8fa0}
.p-cost .ptab tr.over td:first-child::after{content:' ⚠ past ceiling';font-size:9px;color:var(--red);letter-spacing:.08em}

/* partial / blocked */
.p-cost .pl{display:flex;flex-direction:column;gap:11px}
.p-cost .pl .row{border:1px solid var(--line);border-radius:12px;padding:13px 15px;background:rgba(0,0,0,.18)}
.p-cost .pl .row .t{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:6px}
.p-cost .pl .row .t b{font-size:13px}

/* provenance */
.p-cost .prov{width:100%;border-collapse:collapse;font-family:'JetBrains Mono';font-size:11.5px}
.p-cost .prov th{text-align:left;color:var(--dim);font-weight:500;font-size:9.5px;letter-spacing:.13em;text-transform:uppercase;padding:8px 9px;border-bottom:1px solid var(--line)}
.p-cost .prov td{padding:8px 9px;border-bottom:1px solid rgba(120,150,200,.06);color:#c9d4e4;vertical-align:top}
.p-cost .prov td a{color:var(--cyan);text-decoration:none;word-break:break-all}
.p-cost .prov td a:hover{text-decoration:underline}
.p-cost .scroll{overflow-x:auto}

.p-cost .tt{width:100%;border-collapse:collapse;font-family:'JetBrains Mono';font-size:12px}
.p-cost .tt th{text-align:right;color:var(--dim);font-weight:500;font-size:9.5px;letter-spacing:.13em;text-transform:uppercase;padding:7px 9px;border-bottom:1px solid var(--line)}
.p-cost .tt th:first-child,.p-cost .tt td:first-child{text-align:left}
.p-cost .tt td{padding:7px 9px;text-align:right;border-bottom:1px solid rgba(120,150,200,.06);color:#c9d4e4}

.p-cost .err{border:1px solid rgba(244,63,94,.4);background:rgba(244,63,94,.07);border-radius:14px;padding:18px;color:#ffc4cd;font-family:'JetBrains Mono';font-size:12.5px;line-height:1.7}
.p-cost .foot{margin-top:26px;font-size:11.5px;color:var(--dim2);line-height:1.7;border-top:1px solid var(--line);padding-top:14px}
`;

const usd = (v) => '$' + Number(v).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export default function CostPage() {
  useRequireSuperAdmin();
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  const [projN, setProjN] = useState(24);

  useEffect(() => {
    let alive = true;
    (async () => {
      const r = await costReport();
      if (!alive) return;
      // Surface the real failure. Never render zeros over a dead dependency.
      if (!r.ok) return setErr(r.error || 'request failed');
      if (!r.data?.ok) return setErr(`${r.data?.stage || 'backend'}: ${r.data?.error || 'unknown'}`);
      setD(r.data);
    })();
    return () => { alive = false; };
  }, []);

  if (err && err.startsWith('no-tenants:')) {
    return (
      <>
        <style>{CSS}</style>
        <Nav active="Cost" />
        <div className="wrap p-cost">
          <div className="eyebrow"><b>08</b>AWS Cost Comparison</div>
          <div className="note">
            <b>No tenants are deployed yet.</b><br /><br />
            This page compares what NEXUS costs to run against what the same tenants would cost on AWS,
            using measured CPU and memory. It needs at least one tenant to measure. Deploy one from the
            Tenants page and come back in a few minutes, once Prometheus has recorded some usage.
          </div>
        </div>
      </>
    );
  }

  if (err) {
    return (
      <>
        <style>{CSS}</style>
        <Nav active="Cost" />
        <div className="wrap p-cost">
          <div className="eyebrow"><b>08</b>AWS Cost Comparison</div>
          <div className="err">
            <b>This page is not showing numbers, on purpose.</b><br /><br />
            {err}<br /><br />
            The cost endpoint refuses to substitute zeros for a dependency it could not
            reach. A dashboard that renders ₹0 when Prometheus is down is worse than one
            that renders nothing.
          </div>
        </div>
      </>
    );
  }

  if (!d) {
    return (
      <>
        <style>{CSS}</style>
        <Nav active="Cost" />
        <div className="wrap p-cost">
          <div className="eyebrow"><b>08</b>AWS Cost Comparison</div>
          <div className="note mono">querying Prometheus + kubectl…</div>
        </div>
      </>
    );
  }

  const T = d.live.totals;
  const OR = d.live.over_reservation;
  const CEIL = d.live.ceiling;
  const H = d.headline;
  const A = d.availability;
  const N = d.nexus_cost;
  const SL = d.shared_lines;

  const lo = H.low_model, hi = H.high_model;

  // Projection is computed CLIENT-side from the returned per-tenant marginal
  // cost, so the extrapolation basis is visible rather than baked into a number.
  const proj = d.models.map((m) => {
    const variable = m.compute_usd_mo / T.tenant_count;   // scales with tenants
    const fixed = m.eks_usd_mo + m.shared_usd_mo;         // does not
    return { id: m.id, name: m.name, at: fixed + variable * projN, variable, fixed };
  });
  const ceilTenants = CEIL.max_tenants_at_ceiling;

  return (
    <>
      <style>{CSS}</style>
      <Nav active="Cost" />
      <div className="wrap p-cost">
        <div className="eyebrow"><b>08</b>AWS Cost Comparison</div>
        <h1 className="h1">What this would cost on AWS</h1>
        <p className="lead">
          Eight real tenants, measured on this node, priced against dated AWS list prices
          for {d.region.label}. Three models, because the answer depends on a modelling
          choice worth 5&times; — not on a measurement.
        </p>

        <div style={{ display: 'flex', gap: 9, flexWrap: 'wrap', marginTop: 14 }}>
          <span className="chip live">LIVE · measured {new Date(d.generated_at).toLocaleString()}</span>
          <span className="chip meas">prices fetched {d.price_snapshot.fetched_at}</span>
          <span className="chip meas">{d.region.primary}</span>
          <span className="chip partial">FX 1 USD = ₹{d.fx.usd_inr} ({d.fx.date})</span>
        </div>

        {/* ---------- HEADLINE RANGE ---------- */}
        <div className="sec">
          <div className="range">
            <div className="mono" style={{ fontSize: 10, letterSpacing: '.16em', color: 'var(--dim)', textTransform: 'uppercase' }}>
              AWS-equivalent, {T.tenant_count} tenants, per month
            </div>
            <div className="big">
              <span className="amt">{usd(H.low_usd)}</span>
              <span className="dash">—</span>
              <span className="amt">{usd(H.high_usd)}</span>
              <span className="spread">{H.spread_x}× spread</span>
            </div>
            <div className="inr">≈ ₹{H.low_inr.toLocaleString('en-IN')} — ₹{H.high_inr.toLocaleString('en-IN')} / month &nbsp;·&nbsp; low = Model {H.low_model} &nbsp;·&nbsp; high = Model {H.high_model}</div>
            <div className="note"><b>What drives the spread:</b> {H.driver}</div>
            <div className="note" style={{ color: 'var(--dim2)' }}>
              There is no single number on this page by design. Any one figure inside this
              range is a choice, and stating the choice is the difference between a
              comparison and a sales pitch.
            </div>
          </div>
        </div>

        {/* ---------- H2: OVER-RESERVATION ---------- */}
        <div className="sec">
          <div className="sech"><h2>Reserved vs actually used</h2><span className="chip live">LIVE</span><span className="hid">H2</span></div>
          <div className="panel">
            <div className="ratios">
              <div className="ratio lead">
                <div className="k">Memory over-reservation</div>
                <div className="v">{OR.memory_x}×</div>
                <div className="s">{T.declared_mem_mib} MiB reserved · {T.measured_mem_mib} MiB used</div>
              </div>
              <div className="ratio">
                <div className="k">CPU over-reservation</div>
                <div className="v">{OR.cpu_x}×</div>
                <div className="s">{T.declared_cpu_millicores}m reserved · {T.measured_cpu_millicores}m used</div>
              </div>
            </div>
            <div className="note"><b>Memory leads deliberately.</b> {OR.note}</div>
            <div className="note" style={{ color: 'var(--amber)' }}>
              The CPU ratio is a live snapshot and moves with load — it reads {OR.cpu_x}×
              now and was ~507× at overnight idle, because idle CPU is near zero and the
              ratio is therefore unstable by construction. Memory stays ~{OR.memory_x}×.
              Quote the memory figure if you quote only one.
            </div>
          </div>
        </div>

        {/* ---------- MODELS ---------- */}
        <div className="sec">
          <div className="sech">
            <h2>Three models</h2><span className="chip live">LIVE</span><span className="hid">H1 · H9</span>
          </div>
          <div className="models">
            {d.models.map((m) => (
              <div key={m.id} className={'model ' + (m.id === lo ? 'lo' : m.id === hi ? 'hi' : '')}>
                <div className="mh">
                  <div>
                    <div className="mn">Model {m.id} — {m.name}</div>
                    <div className="ms">{m.shape}</div>
                  </div>
                  <span className={'chip ' + (m.priced_from === 'reservation' ? 'res' : 'meas')}>
                    {m.priced_from_label}
                  </span>
                </div>
                <div className="tot">{usd(m.total_usd_mo)}<small> /mo</small></div>
                <div className="lines">
                  <div className="ln"><span>compute</span><b>{usd(m.compute_usd_mo)}</b></div>
                  <div className="ln eks">
                    <span>EKS control plane</span>
                    <b>{m.eks_usd_mo ? usd(m.eks_usd_mo) : 'n/a'}</b>
                  </div>
                  <div className="ln"><span>RDS + ALB</span><b>{usd(m.shared_usd_mo)}</b></div>
                </div>
                <div className="cav">{m.priced_from_detail}</div>
                <div className="cav" style={{ borderTop: 'none', paddingTop: 0, color: 'var(--dim2)' }}>
                  {m.caveat}{m.eks_note ? ' ' + m.eks_note : ''}
                </div>
              </div>
            ))}
          </div>

          <div className="panel" style={{ marginTop: 14 }}>
            <div className="sech" style={{ marginBottom: 8 }}>
              <h2 style={{ fontSize: 13 }}>Shared line items</h2><span className="hid">H9 — EKS is never folded into compute</span>
            </div>
            <div className="scroll">
              <table className="tt">
                <thead><tr><th>line</th><th>USD / mo</th><th>basis</th></tr></thead>
                <tbody>
                  <tr><td>RDS PostgreSQL</td><td>{usd(SL.rds_usd_mo)}</td><td style={{ textAlign: 'left', color: 'var(--dim)' }}>{SL.rds_detail}</td></tr>
                  <tr><td>Application Load Balancer</td><td>{usd(SL.alb_usd_mo)}</td><td style={{ textAlign: 'left', color: 'var(--dim)' }}>{SL.alb_detail}</td></tr>
                  <tr><td style={{ color: 'var(--amber)' }}>EKS control plane</td><td style={{ color: 'var(--amber)' }}>{usd(SL.eks_usd_mo)}</td><td style={{ textAlign: 'left', color: 'var(--dim)' }}>{SL.eks_detail}</td></tr>
                  <tr><td>Egress</td><td style={{ color: 'var(--dim2)' }}>excluded</td><td style={{ textAlign: 'left', color: 'var(--dim)' }}>not modelled — see note below</td></tr>
                </tbody>
              </table>
            </div>
            <div className="note">{SL.rds_note}</div>
            <div className="note">{SL.alb_note}</div>
            <div className="note" style={{ color: 'var(--amber)' }}>{SL.eks_note}</div>
            <div className="note">{SL.egress_note}</div>
          </div>
        </div>

        {/* ---------- H8: AVAILABILITY ---------- */}
        <div className="sec">
          <div className="sech"><h2>What the AWS price includes that this does not</h2><span className="chip live">LIVE</span><span className="hid">H8</span></div>
          {A.ok && A.mode === 'current' ? (
            <div className="avail">
              <div className="mono" style={{ fontSize: 10, letterSpacing: '.16em', color: 'var(--dim)', textTransform: 'uppercase' }}>current node status (no uptime history yet)</div>
              <div className="grid">
                {A.nodes.map((n) => (<div className="g" key={n.name}><div className="k">{n.name}</div><div className="v">{n.ready ? 'Ready' : 'NOT READY'}</div></div>))}
              </div>
              <div className="stmt">{A.statement}</div>
              <div className="note">Source: <span className="mono">{A.source}</span>. An availability percentage will appear once enough history has been recorded.</div>
            </div>
          ) : A.ok ? (
            <div className="avail">
              <div className="mono" style={{ fontSize: 10, letterSpacing: '.16em', color: 'var(--dim)', textTransform: 'uppercase' }}>
                measured availability of this node
              </div>
              <div className="pct">{A.availability_pct}%</div>
              <div className="grid">
                <div className="g"><div className="k">observation window</div><div className="v">{A.span_days} d</div></div>
                <div className="g"><div className="k">reboots</div><div className="v">{A.boots}</div></div>
                <div className="g"><div className="k">downtime</div><div className="v">{A.downtime_hours} h</div></div>
                <div className="g"><div className="k">mean uptime / boot</div><div className="v">{A.mean_uptime_hours_per_boot} h</div></div>
              </div>
              <div className="stmt">{A.statement}</div>
              <div className="note">
                Sourced from <span className="mono">{A.source}</span> over {A.window_start.slice(0, 10)} → {A.window_end.slice(0, 10)}.
                {A.rtc_stale_clamped > 0 && <> {A.rtc_stale_clamped} boot record{A.rtc_stale_clamped > 1 ? 's' : ''} reported an RTC timestamp from before the previous shutdown (the clock is read before NTP corrects it); those were clamped to the previous boot&rsquo;s end, which counts their gap as zero and therefore <b>understates</b> downtime rather than inflating it.</>}
              </div>
              <div className="note">
                For contrast, the RDS line above is priced <b>Single-AZ</b> — already a
                downgrade from the AWS default — to avoid inflating the AWS side. Multi-AZ
                would double it. NEXUS offers neither Single-AZ nor Multi-AZ redundancy;
                it offers two servers in one site.
              </div>
            </div>
          ) : (
            <div className="panel"><div className="note" style={{ color: '#ffc4cd' }}>Availability unavailable: {A.error}</div></div>
          )}
        </div>

        {/* ---------- H5: NEXUS SIDE ---------- */}
        <div className="sec">
          <div className="sech"><h2>What NEXUS costs</h2><span className="chip partial">DECLARED INPUTS — not measured</span><span className="hid">H5</span></div>
          <div className="panel">
            <div className="nx">
              <div className="c">
                <div className="k">Hardware (amortised)</div>
                <div className="v">₹{N.hardware.monthly_inr}/mo</div>
                <div className="m">{N.hardware.math}</div>
                <div className="w">{N.hardware.basis}. {N.hardware.rationale}</div>
              </div>
              <div className="c">
                <div className="k">Electricity <span style={{ color: 'var(--amber)' }}>· {N.electricity.status}</span></div>
                <div className="v">₹{N.electricity.low_inr}–₹{N.electricity.high_inr}/mo</div>
                <div className="m">{N.electricity.math}</div>
                <div className="w"><b>{N.electricity.watts_assumed} W is an assumption, not a reading.</b> {N.electricity.draw_basis} Tariff basis: {N.electricity.tariff_basis}.</div>
              </div>
              <div className="c">
                <div className="k">Internet</div>
                <div className="v">₹{N.internet.monthly_inr}/mo</div>
                <div className="m">{N.internet.wording}</div>
                <div className="w">{N.internet.caveat}</div>
              </div>
            </div>
            <div className="note" style={{ marginTop: 14 }}>
              <b>NEXUS total: ₹{N.total_inr_low}–₹{N.total_inr_high}/month</b> (≈ {usd(N.total_usd_low)}–{usd(N.total_usd_high)} at the FX rate above).
              Against an AWS range of {usd(H.low_usd)}–{usd(H.high_usd)}.
            </div>
            <div className="note" style={{ color: 'var(--amber)' }}>{N.honesty}</div>
            <div className="note" style={{ color: 'var(--dim2)' }}>
              This column is <b>capex + opex</b>; the AWS column is <b>opex only</b>. They are
              not the same kind of number, and the hardware was already owned — a college
              buying a machine for this would carry a purchase decision this figure does
              not represent.
            </div>
          </div>
        </div>

        {/* ---------- H4: FREE TIER ---------- */}
        <div className="sec">
          <div className="sech"><h2>AWS free tier — both cases</h2><span className="hid">H4</span></div>
          <div className="ft">
            {['legacy', 'current'].map((k) => {
              const f = d.free_tier[k];
              return (
                <div className="c" key={k}>
                  <h4>{f.label}</h4>
                  <div className="ap">{f.applies_to}</div>
                  <ul>{f.highlights.map((h, i) => <li key={i}>{h}</li>)}</ul>
                  <div className="eff">{f.effect_on_this_comparison}</div>
                </div>
              );
            })}
          </div>
          <div className="note">{d.free_tier.honesty_note} The free tier changed on <b>{d.free_tier.changed_on}</b>.</div>
        </div>

        {/* ---------- PROJECTED ---------- */}
        <div className="sec">
          <div className="sech"><h2>At more tenants</h2><span className="chip proj">PROJECTED — not measured</span><span className="hid">H3</span></div>
          <div className="projwrap">
            <div style={{ display: 'flex', alignItems: 'center', gap: 13, flexWrap: 'wrap' }}>
              <span className="mono" style={{ fontSize: 11, color: 'var(--dim)' }}>tenants</span>
              <input type="range" min="8" max="64" step="4" value={projN}
                onChange={(e) => setProjN(Number(e.target.value))} style={{ flex: 1, minWidth: 180, accentColor: '#A855F7' }} />
              <span className="mono" style={{ fontSize: 20, fontWeight: 700, color: '#d9b8ff' }}>{projN}</span>
            </div>

            <div className="basis">
              <b>Extrapolation basis:</b> AWS compute scales linearly per tenant
              (per-tenant marginal cost taken from the measured 8-tenant figure); EKS, ALB
              and RDS are held fixed because they do not scale per tenant at this size.
              This is arithmetic on today&rsquo;s measurement, not a forecast — it assumes
              tenants stay as idle as the current eight, which is the assumption most
              likely to be wrong.
            </div>

            <div className="scroll">
              <table className="ptab">
                <thead><tr><th>model</th><th>at {projN} tenants</th><th>fixed</th><th>per tenant</th></tr></thead>
                <tbody>
                  {proj.map((p) => (
                    <tr key={p.id}>
                      <td>Model {p.id}</td>
                      <td>{usd(p.at)}/mo</td>
                      <td style={{ color: 'var(--dim)' }}>{usd(p.fixed)}</td>
                      <td style={{ color: 'var(--dim)' }}>{usd(p.variable)}</td>
                    </tr>
                  ))}
                  <tr className={projN > ceilTenants ? 'over' : ''}>
                    <td>NEXUS on this node</td>
                    <td>
                      {projN > ceilTenants
                        ? `cannot host ${projN}`
                        : `₹${N.total_inr_low}–₹${N.total_inr_high}/mo`}
                    </td>
                    <td style={{ color: 'var(--dim)' }}>hard ceiling {ceilTenants}</td>
                    <td style={{ color: 'var(--dim)' }}>—</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div className="basis" style={{ borderLeftColor: 'var(--red)', color: '#ffc4cd', marginTop: 14 }}>
              <b>Hard ceiling — H3.</b> {CEIL.finding} At HPA max ({CEIL.hpa_max_replicas} replicas each)
              the current {T.tenant_count} tenants declare {CEIL.cpu_cores_required_at_hpa_max} cores
              against a {CEIL.node_cpu_cores}-core node — <b>{CEIL.pct_of_node}%</b>. The NEXUS row above
              stops at {ceilTenants} tenants rather than projecting a number this node cannot deliver.
              The AWS rows carry no such ceiling, which is a real advantage of AWS and is why
              they keep extending.
            </div>
          </div>
        </div>

        {/* ---------- PARTIAL / BLOCKED ---------- */}
        <div className="sec">
          <div className="sech"><h2>Measured but deliberately not priced</h2><span className="hid">data hygiene</span></div>
          <div className="pl">
            <div className="row">
              <div className="t"><span className="chip partial">PARTIAL</span><b>Per-tenant request counts</b></div>
              <div className="note" style={{ marginTop: 0 }}>{d.partial.request_counts.why}</div>
              <div className="note mono" style={{ fontSize: 11, color: 'var(--dim2)' }}>
                traefik_service_requests_total series present right now: {d.partial.request_counts.series_present_now}
              </div>
            </div>
            <div className="row">
              <div className="t"><span className="chip partial">PARTIAL</span><b>Egress / bytes served</b></div>
              <div className="note" style={{ marginTop: 0 }}>{d.partial.egress_bytes.why}</div>
            </div>
            <div className="row">
              <div className="t"><span className="chip blocked">BLOCKED</span><b>Host utilisation &amp; power</b></div>
              <div className="note" style={{ marginTop: 0 }}>{d.partial.host_utilisation.why}</div>
            </div>
          </div>
        </div>

        {/* ---------- PER-TENANT ---------- */}
        <div className="sec">
          <div className="sech"><h2>Per tenant, measured</h2><span className="chip live">LIVE</span><span className="hid">H13</span></div>
          <div className="panel">
            <div className="scroll">
              <table className="tt">
                <thead><tr><th>tenant</th><th>CPU used (m)</th><th>CPU declared (m)</th><th>mem used (MiB)</th><th>mem declared (MiB)</th><th>replicas</th></tr></thead>
                <tbody>
                  {d.live.tenants.map((t) => (
                    <tr key={t.schema}>
                      <td>{t.schema}</td>
                      <td>{t.measured_cpu_millicores ?? '—'}</td>
                      <td style={{ color: 'var(--dim)' }}>{t.declared_cpu_millicores ?? '—'}</td>
                      <td>{t.measured_mem_mib ?? '—'}</td>
                      <td style={{ color: 'var(--dim)' }}>{t.declared_mem_mib ?? '—'}</td>
                      <td style={{ color: 'var(--dim)' }}>{t.declared_replicas ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="note">
              <b>Counted:</b> {d.tenant_filter.counted.join(', ')}. <b>Excluded:</b> {d.tenant_filter.excluded.join(', ')}. {d.tenant_filter.why}
            </div>
          </div>
        </div>

        {/* ---------- PROVENANCE ---------- */}
        <div className="sec">
          <div className="sech"><h2>Price provenance</h2><span className="hid">every figure dated</span></div>
          <div className="panel">
            <div className="scroll">
              <table className="prov">
                <thead><tr><th>service</th><th>AWS publication date</th><th>source</th></tr></thead>
                <tbody>
                  {Object.entries(d.price_snapshot.sources).map(([k, v]) => (
                    <tr key={k}>
                      <td style={{ textTransform: 'uppercase', color: 'var(--cyan)' }}>{k}</td>
                      <td>{v.publication_date}{v.publication_date_note ? ' *' : ''}</td>
                      <td><a href={v.human_url || v.url} target="_blank" rel="noreferrer">{v.human_url || v.url}</a></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="note">
              * The EC2 feed carries no publication date of its own, so the fetch date is
              recorded instead — it is the weakest-dated source here. Prices are a
              checked-in snapshot, not fetched at page load: a runtime fetch would break
              when this node&rsquo;s internet does and would silently serve stale numbers
              if AWS reshaped a URL.
            </div>
            <div className="note">
              <b>{d.hours_per_month} hours/month</b> — {d.hours_note}
            </div>
            <div className="note">
              <b>Region:</b> {d.region.rationale} {d.region.footnote_us_east_1}
            </div>
          </div>
        </div>

        <div className="foot">
          Generated {d.generated_at} · measurements from Prometheus (cadvisor) and the
          Kubernetes API at request time; prices from the checked-in snapshot dated{' '}
          {d.price_snapshot.fetched_at}. Every comparison line states which side it prices
          from. Nothing on this page is simulated — where a figure could not be measured it
          is labelled DECLARED, PROJECTED, PARTIAL or BLOCKED rather than estimated silently.
        </div>
      </div>
    </>
  );
}
