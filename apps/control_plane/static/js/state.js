// State sesi. Access token HANYA di memori. Refresh token di sessionStorage
// agar reload tab tidak memaksa login ulang, tetapi hilang saat tab ditutup
// dan tidak pernah masuk localStorage. Trade-off lengkap di
// docs/UI_UX_RESEARCH_AND_DESIGN_SYSTEM.md.
const REFRESH_KEY = "pdp_refresh_token";
export const state = {
  accessToken: null,
  me: null,
  health: null,
};
export function getRefresh() {
  try { return sessionStorage.getItem(REFRESH_KEY); } catch { return null; }
}
export function setSession(tokens) {
  state.accessToken = tokens.access_token || null;
  if (tokens.refresh_token) {
    try { sessionStorage.setItem(REFRESH_KEY, tokens.refresh_token); } catch { /* abaikan */ }
  }
  if (tokens.role || tokens.tenant_id) {
    state.me = {
      ...(state.me || {}),
      role: tokens.role, tenant_id: tokens.tenant_id,
      mfa_enabled: tokens.mfa_enabled,
    };
  }
}
export function clearSession() {
  state.accessToken = null;
  state.me = null;
  try { sessionStorage.removeItem(REFRESH_KEY); } catch { /* abaikan */ }
}
export const PRIVILEGED = ["owner", "admin", "auditor_ppdp"];
export function canWriteKeys() { return ["owner", "admin", "developer"].includes(state.me?.role); }
export function canWritePolicy() { return ["owner", "admin"].includes(state.me?.role); }
export function canAudit() { return PRIVILEGED.includes(state.me?.role); }
export function canUsers() { return ["owner", "admin"].includes(state.me?.role); }
export function canIncidents() { return PRIVILEGED.includes(state.me?.role); }
