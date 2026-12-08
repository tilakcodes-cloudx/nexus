import { getToken, logout } from './auth';

// Baked in at build time (the Dockerfile refuses to build without it). No fallback:
// a silent default to another machine's LAN address is how the pilot ended up
// depending on orcab. Local dev must set NEXT_PUBLIC_API_BASE.
export const API_BASE = process.env.NEXT_PUBLIC_API_BASE;
if (!API_BASE) throw new Error('NEXT_PUBLIC_API_BASE is not set');

// ------------------------------------------------------------
// Central authed fetch. Every call in this file goes through here,
// so the JWT is attached automatically and a 401 kicks the user
// back to login. One choke point instead of 15 copies.
// ------------------------------------------------------------
async function authedFetch(url, options = {}) {
  const token = getToken();
  const headers = { ...(options.headers || {}) };
  if (token) headers['Authorization'] = `Bearer ${token}`;

  const res = await fetch(url, { ...options, headers });

  // If the token is missing/expired, bounce to login (browser only).
  if (res.status === 401 && typeof window !== 'undefined') {
    logout();
  }
  return res;
}

export async function listTenants() {
  try {
    const r = await authedFetch(`${API_BASE}/api/tenants/`, { cache: 'no-store' });
    if (!r.ok) throw new Error('bad status ' + r.status);
    return { ok: true, data: await r.json() };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function createTenant({ name, admin_email, theme_color, logo, subdomain, site_html, country, image, container_port, health_path, env, database, secret_env, volume_gb, volume_path, services }) {
  try {
    const r = await authedFetch(`${API_BASE}/api/tenants/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      // `logo` is sent only when set. Omitting it lets the model default ('🏢')
      // apply, rather than writing an empty string that would render as a blank
      // tile. This argument was missing entirely until 2026-08-04, which is why
      // the picker's choice never survived a refresh.
      body: JSON.stringify({ name, admin_email, theme_color, subdomain, site_html, country: country || 'India', ...(logo ? { logo } : {}), ...(image ? { image, container_port, health_path, env, database: !!database, volume_gb: volume_gb || 0, volume_path: volume_path || '/data', services: services || [], ...(secret_env && Object.keys(secret_env).length ? { secret_env } : {}) } : {}) }),
    });
    const data = await r.json().catch(() => ({}));
    return { ok: r.ok, status: r.status, data };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function getMySite() {
  try {
    // Deliberately NOT authedFetch: a 401 here (e.g. super-admin with no
    // tenant) must not nuke the session and log the user out.
    const token = getToken();
    const r = await fetch(`${API_BASE}/api/tenants/mine/`, {
      cache: 'no-store',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!r.ok) return { ok: false, status: r.status, data: null };
    return { ok: true, data: await r.json() };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function deleteTenant(id) {
  try {
    const r = await authedFetch(`${API_BASE}/api/tenants/${id}/`, { method: 'DELETE' });
    const data = await r.json().catch(() => ({}));
    return { ok: r.ok, status: r.status, data };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function tenantStatus(id) {
  try {
    const r = await authedFetch(`${API_BASE}/api/tenants/${id}/status/`, { cache: 'no-store' });
    return { ok: r.ok, data: await r.json() };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function infraMetrics() {
  try {
    const r = await authedFetch(`${API_BASE}/api/infra/metrics`, { cache: 'no-store' });
    if (!r.ok) throw new Error('status ' + r.status);
    return { ok: true, data: await r.json() };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function killPod(namespace, pod) {
  try {
    const r = await authedFetch(`${API_BASE}/api/infra/kill-pod`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ namespace, pod }),
    });
    return { ok: r.ok, data: await r.json().catch(() => ({})) };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function surgeTenant(schema, duration = 70) {
  try {
    const r = await authedFetch(`${API_BASE}/api/infra/surge`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ schema, duration }),
    });
    return { ok: r.ok, data: await r.json().catch(() => ({})) };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function scaleTenant(schema, replicas) {
  try {
    const r = await authedFetch(`${API_BASE}/api/infra/scale`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ schema, replicas }),
    });
    return { ok: r.ok, data: await r.json().catch(() => ({})) };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function resetScale(schema) {
  try {
    const r = await authedFetch(`${API_BASE}/api/infra/reset-scale`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ schema }),
    });
    return { ok: r.ok, data: await r.json().catch(() => ({})) };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function securityAttack() {
  try {
    const r = await authedFetch(`${API_BASE}/api/security/simulate-attack`, { method: 'POST', headers: { 'Content-Type': 'application/json' } });
    return { ok: r.ok, data: await r.json().catch(() => ({})) };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function containersList() {
  try {
    const r = await authedFetch(`${API_BASE}/api/containers/list`, { cache: 'no-store' });
    if (!r.ok) throw new Error('status ' + r.status);
    return { ok: true, data: await r.json() };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function containersExec(command) {
  try {
    const r = await authedFetch(`${API_BASE}/api/containers/exec`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ command }),
    });
    return { ok: r.ok, data: await r.json().catch(() => ({})) };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function nodesList() {
  try {
    const r = await authedFetch(`${API_BASE}/api/infra/nodes`, { cache: 'no-store' });
    if (!r.ok) throw new Error('status ' + r.status);
    return { ok: true, data: await r.json() };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

// AWS cost comparison. The endpoint returns ok:false with a real error when
// Prometheus or kubectl is unreachable — surface it, never render zeros.
export async function costReport() {
  try {
    const r = await authedFetch(`${API_BASE}/api/infra/cost`, { cache: 'no-store' });
    if (!r.ok) throw new Error('status ' + r.status);
    return { ok: true, data: await r.json() };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

// Drift detector. Returns ok:false when the detector cannot be TRUSTED —
// stale cache, unreachable cluster, unreadable state. Note the distinction the
// page has to preserve: ok:true + verdict DRIFT is a SUCCESSFUL detection and
// must render as red-but-trustworthy, while ok:false means "we cannot tell",
// which is a different and worse thing than "something drifted".
export async function driftReport() {
  try {
    const r = await authedFetch(`${API_BASE}/api/infra/drift`, { cache: 'no-store' });
    if (!r.ok) throw new Error('status ' + r.status);
    return { ok: true, data: await r.json() };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

// Live status of the six /security defence layers. Those badges rendered a
// hardcoded ACTIVE until 2026-08-07 — nothing checked anything.
export async function securityPosture() {
  try {
    const r = await authedFetch(`${API_BASE}/api/security/posture`, { cache: 'no-store' });
    if (!r.ok) throw new Error('status ' + r.status);
    return { ok: true, data: await r.json() };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function cordonNode(node, action) {
  try {
    const r = await authedFetch(`${API_BASE}/api/infra/cordon`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ node, action }),
    });
    return { ok: r.ok, data: await r.json().catch(() => ({})) };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function drainNode(node) {
  try {
    const r = await authedFetch(`${API_BASE}/api/infra/drain`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ node }),
    });
    return { ok: r.ok, data: await r.json().catch(() => ({})) };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

// WebSocket: pass the JWT as a query param (browsers can't set headers on WS).
// The consumer can read it from the query string to authenticate the socket.
export function connectThreatFeed(onEvent, onOpen, onClose) {
  const wsBase = API_BASE.replace(/^http/, 'ws');
  const token = getToken();
  const suffix = token ? `?token=${encodeURIComponent(token)}` : '';
  try {
    const ws = new WebSocket(`${wsBase}/ws/threat-feed/${suffix}`);
    ws.onopen = () => onOpen && onOpen();
    ws.onmessage = (m) => { try { onEvent && onEvent(JSON.parse(m.data)); } catch {} };
    ws.onclose = () => onClose && onClose();
    return ws;
  } catch (e) { onClose && onClose(); return null; }
}

// Login helper (used by the login page).
export async function login(username, password) {
  try {
    const r = await fetch(`${API_BASE}/api/auth/login/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password }),
    });
    const data = await r.json().catch(() => ({}));
    return { ok: r.ok, status: r.status, data };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}

export async function getTenantLogs(id, { pod, previous, tail } = {}) {
  const q = new URLSearchParams();
  if (pod) q.set('pod', pod);
  if (previous) q.set('previous', '1');
  if (tail) q.set('tail', String(tail));
  try {
    const r = await authedFetch(`${API_BASE}/api/tenants/${id}/logs/?${q.toString()}`);
    const data = await r.json().catch(() => ({}));
    return { ok: r.ok, status: r.status, data };
  } catch (e) { return { ok: false, error: String(e), data: null }; }
}


export async function startBuild({ git_url, ref, subdomain }) {
  try {
    const r = await authedFetch(`${API_BASE}/api/builds/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ git_url, ref, subdomain }),
    });
    const data = await r.json().catch(() => ({}));
    return { ok: r.ok, status: r.status, data };
  } catch (e) { return { ok: false, status: 0, data: { detail: 'network error' } }; }
}

export async function getBuild(id) {
  try {
    const r = await authedFetch(`${API_BASE}/api/builds/${encodeURIComponent(id)}/`);
    const data = await r.json().catch(() => ({}));
    return { ok: r.ok, status: r.status, data };
  } catch (e) { return { ok: false, status: 0, data: { detail: 'network error' } }; }
}


// ---------------- College project submissions ----------------
// Student calls are PUBLIC on purpose (plain fetch, no token): a 401 must never log anyone out.
async function pubJson(url, options = {}) {
  try {
    const r = await fetch(url, { cache: 'no-store', ...options, headers: { 'Content-Type': 'application/json', ...(options.headers || {}) } });
    const data = await r.json().catch(() => ({}));
    return { ok: r.ok, status: r.status, data };
  } catch (e) { return { ok: false, status: 0, error: String(e), data: null }; }
}
export const submitProject = (body) => pubJson(`${API_BASE}/api/submissions/`, { method: 'POST', body: JSON.stringify(body) });
export const getSubmissionStatus = (token) => pubJson(`${API_BASE}/api/submissions/status/${encodeURIComponent(token)}/`);
export const resubmitProject = (token, body) => pubJson(`${API_BASE}/api/submissions/status/${encodeURIComponent(token)}/resubmit/`, { method: 'POST', body: JSON.stringify(body) });

async function adminJson(url, options = {}) {
  try {
    const r = await authedFetch(url, { cache: 'no-store', ...options, headers: { 'Content-Type': 'application/json', ...(options.headers || {}) } });
    const data = await r.json().catch(() => ({}));
    return { ok: r.ok, status: r.status, data };
  } catch (e) { return { ok: false, status: 0, error: String(e), data: null }; }
}
export const listSubmissions = (status) => adminJson(`${API_BASE}/api/submissions/${status ? '?status=' + encodeURIComponent(status) : ''}`);
export const reviewSubmission = (id, action, note) => adminJson(`${API_BASE}/api/submissions/${id}/review/`, { method: 'POST', body: JSON.stringify({ action, note: note || '' }) });
export const linkSubmission = (id, schema_name) => adminJson(`${API_BASE}/api/submissions/${id}/link/`, { method: 'POST', body: JSON.stringify({ schema_name }) });
export const getShowcase = () => pubJson(`${API_BASE}/api/submissions/showcase/`);
export const renewSubmission = (id) => adminJson(`${API_BASE}/api/submissions/${id}/renew/`, { method: 'POST', body: '{}' });
export const reportSite = (body) => pubJson(`${API_BASE}/api/submissions/report/`, { method: 'POST', body: JSON.stringify(body) });
export const resolveReport = (id, action) => adminJson(`${API_BASE}/api/submissions/reports/${id}/resolve/`, { method: 'POST', body: JSON.stringify({ action }) });
export const getAuditLog = () => adminJson(`${API_BASE}/api/audit/`);
