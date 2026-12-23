import { clearSession, getRefresh, setSession, state } from "./state.js";

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message); this.status = status; this.code = code;
  }
}
let refreshPromise = null; // single-flight: satu refresh untuk request bersamaan
let onUnauthorized = () => {};
export function setUnauthorizedHandler(fn) { onUnauthorized = fn; }

async function rawFetch(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (state.accessToken && !options.anonymous) {
    headers.Authorization = `Bearer ${state.accessToken}`;
  }
  return fetch(path, { ...options, headers, credentials: "same-origin" });
}
async function parseError(res) {
  let code = "request_failed"; let message = "Permintaan gagal. Coba lagi.";
  try {
    const data = await res.json();
    if (data?.error) { code = data.error.code || code; message = data.error.message || message; }
    else if (Array.isArray(data?.detail)) message = "Data yang dikirim tidak valid. Periksa kembali isian form.";
  } catch { /* respons bukan JSON */ }
  return new ApiError(res.status, code, message);
}
async function refreshOnce() {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      const token = getRefresh();
      if (!token) throw new ApiError(401, "unauthorized", "Sesi berakhir.");
      const res = await fetch("/admin/v1/auth/refresh", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: token }),
      });
      if (!res.ok) throw await parseError(res);
      setSession(await res.json());
    })().finally(() => { refreshPromise = null; });
  }
  return refreshPromise;
}
export async function api(path, options = {}) {
  let res = await rawFetch(path, options);
  if (res.status === 401 && !options.anonymous && getRefresh()) {
    try { await refreshOnce(); res = await rawFetch(path, options); }
    catch { clearSession(); onUnauthorized(); throw new ApiError(401, "unauthorized", "Sesi berakhir. Masuk kembali."); }
  }
  if (!res.ok) {
    const err = await parseError(res);
    if (res.status === 401 && !options.anonymous) { clearSession(); onUnauthorized(); }
    throw err;
  }
  if (res.status === 204) return null;
  return res.json();
}
export async function apiDownload(path, body, filename) {
  let res = await rawFetch(path, { method: "POST", body: JSON.stringify(body) });
  if (res.status === 401 && getRefresh()) {
    await refreshOnce();
    res = await rawFetch(path, { method: "POST", body: JSON.stringify(body) });
  }
  if (!res.ok) throw await parseError(res);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = filename;
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export async function restoreSession() {
  if (!getRefresh()) return false;
  try {
    await refreshOnce();
    state.me = await api("/admin/v1/auth/me");
    return true;
  } catch { clearSession(); return false; }
}
export async function logout() {
  const token = getRefresh();
  try {
    if (token) {
      await fetch("/admin/v1/auth/logout", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: token }),
      });
    }
  } finally { clearSession(); }
}
