// ============================================================
//  NEXUS — client-side auth store
//  Holds the JWT, exposes the current user, and gives the rest
//  of the app simple helpers. Token lives in localStorage so the
//  session survives page reloads (standard for SPA dashboards).
// ============================================================

const TOKEN_KEY = 'nexus_access';
const REFRESH_KEY = 'nexus_refresh';
const USER_KEY = 'nexus_user';

// --- storage-safe helpers (localStorage only exists in the browser) ---
function ls() {
  return (typeof window !== 'undefined') ? window.localStorage : null;
}

export function saveAuth(loginResponse) {
  const store = ls();
  if (!store) return;
  store.setItem(TOKEN_KEY, loginResponse.access || '');
  store.setItem(REFRESH_KEY, loginResponse.refresh || '');
  store.setItem(USER_KEY, JSON.stringify({
    username: loginResponse.username,
    role: loginResponse.role,
    is_super_admin: loginResponse.is_super_admin,
    tenant: loginResponse.tenant,
  }));
}

export function getToken() {
  const store = ls();
  return store ? store.getItem(TOKEN_KEY) : null;
}

export function getRefresh() {
  const store = ls();
  return store ? store.getItem(REFRESH_KEY) : null;
}

export function getUser() {
  const store = ls();
  if (!store) return null;
  const raw = store.getItem(USER_KEY);
  if (!raw) return null;
  try { return JSON.parse(raw); } catch { return null; }
}

export function isLoggedIn() {
  return !!getToken();
}

export function isSuperAdmin() {
  const u = getUser();
  return !!(u && u.is_super_admin);
}

export function logout() {
  const store = ls();
  if (!store) return;
  store.removeItem(TOKEN_KEY);
  store.removeItem(REFRESH_KEY);
  store.removeItem(USER_KEY);
  if (typeof window !== 'undefined') window.location.href = '/login';
}
