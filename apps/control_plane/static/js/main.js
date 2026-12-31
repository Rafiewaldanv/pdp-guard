import { logout, restoreSession, setUnauthorizedHandler } from "./api.js";
import { clear, el } from "./dom.js";
import { icon } from "./icons.js";
import { currentRoute, navigate } from "./router.js";
import { PRIVILEGED, state } from "./state.js";
import { alertBox, brand, toast } from "./components/ui.js";
import { renderLogin, renderMfaSetup, renderRegister } from "./pages/auth.js";
import { renderOverview } from "./pages/overview.js";
import { renderKeys } from "./pages/keys.js";
import { renderPolicies } from "./pages/policies.js";
import { renderUpstreams } from "./pages/upstreams.js";
import { renderAudit } from "./pages/audit.js";
import { renderCompliance } from "./pages/compliance.js";
import { renderIncidents } from "./pages/incidents.js";
import { renderAccount, renderTeam } from "./pages/team.js";

const NAV = [
  [null, [["#/overview", "Ringkasan", "home"]]],
  ["Gerbang", [
    ["#/api-keys", "Kunci API", "key"],
    ["#/policies", "Kebijakan", "policy"],
    ["#/upstreams", "Penyedia AI", "server"],
  ]],
  ["Kepatuhan", [
    ["#/audit", "Jejak audit", "audit"],
    ["#/incidents", "Insiden", "incident"],
    ["#/compliance", "Bukti kepatuhan", "download"],
  ]],
  ["Organisasi", [
    ["#/team", "Anggota tim", "users"],
    ["#/account", "Akun saya", "user"],
  ]],
];
const PAGES = {
  "/overview": renderOverview,
  "/api-keys": renderKeys,
  "/policies": renderPolicies,
  "/upstreams": renderUpstreams,
  "/audit": renderAudit,
  "/compliance": renderCompliance,
  "/incidents": renderIncidents,
  "/team": renderTeam,
  "/account": renderAccount,
};
function applyTheme() {
  let theme = "light";
  try { theme = localStorage.getItem("pdp_theme") || "light"; } catch { /* abaikan */ }
  document.documentElement.dataset.theme = theme === "dark" ? "dark" : "light";
}
function themeButton() {
  const btn = el("button", { class: "icon-btn", onclick: () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("pdp_theme", next); } catch { /* abaikan */ }
    document.documentElement.dataset.theme = next;
    sync();
  } });
  function sync() {
    const dark = document.documentElement.dataset.theme === "dark";
    const label = dark ? "Pakai tampilan terang" : "Pakai tampilan gelap";
    btn.setAttribute("aria-label", label); btn.title = label;
    btn.replaceChildren(icon(dark ? "sun" : "moon"));
  }
  sync();
  return btn;
}
async function healthState() {
  try {
    const [live, ready] = await Promise.all([
      fetch("/health/live"), fetch("/health/ready"),
    ]);
    return live.ok && ready.ok;
  } catch { return false; }
}
function shell(route, content) {
  const sidebar = el("aside", { class: "sidebar", id: "sidebar", "aria-label": "Navigasi utama" });
  sidebar.append(el("div", { class: "brand" }, [brand()]));
  const nav = el("nav", { class: "nav" });
  for (const [group, items] of NAV) {
    if (group) nav.append(el("p", { class: "nav-group", text: group }));
    for (const [href, label, iconName] of items) {
      nav.append(el("a", {
        href, class: `#${route}` === href ? "active" : "",
        "aria-current": `#${route}` === href ? "page" : null,
      }, [icon(iconName), label]));
    }
  }
  const scrim = el("div", { class: "scrim hidden" });
  const setMenu = (open) => {
    sidebar.classList.toggle("open", open);
    scrim.classList.toggle("hidden", !open);
    menuBtn.setAttribute("aria-expanded", String(open));
    if (open) nav.querySelector("a").focus();
  };
  const menuBtn = el("button", { class: "icon-btn menu-btn", "aria-label": "Buka menu", "aria-controls": "sidebar",
    "aria-expanded": "false", onclick: () => setMenu(true) }, [icon("menu")]);
  scrim.addEventListener("click", () => setMenu(false));
  sidebar.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && sidebar.classList.contains("open")) { setMenu(false); menuBtn.focus(); }
  });
  sidebar.append(nav, el("div", { class: "sidebar-foot" }, [
    el("button", { class: "keluar", onclick: async () => {
      await logout(); toast("Anda sudah keluar"); navigate("#/login");
    } }, [icon("logout"), "Keluar"]),
    themeButton(),
  ]));
  // Keadaan gerbang hanya disebut saat ada masalah.
  const gateAlert = el("div", { role: "status" });
  healthState().then((ok) => {
    if (!ok) gateAlert.append(alertBox("danger", "Gerbang bermasalah", "Permintaan ke AI mungkin tidak terkirim. Hubungi operator."));
  });
  return el("div", { class: "shell" }, [
    sidebar, scrim,
    el("div", { class: "main" }, [
      el("header", { class: "topbar" }, [menuBtn, brand()]),
      el("main", { class: "content", id: "main" }, [gateAlert, content]),
    ]),
  ]);
}
async function render() {
  applyTheme();
  const root = document.getElementById("app");
  const route = currentRoute();
  if (route === "/login") { renderLogin(root, navigate); return; }
  if (route === "/register") { renderRegister(root, navigate); return; }
  if (!state.accessToken) {
    const ok = await restoreSession();
    if (!ok) { navigate("#/login"); return; }
  }
  if (route === "/mfa-setup") { renderMfaSetup(root, navigate); return; }
  if (PRIVILEGED.includes(state.me?.role) && !state.me?.mfa_enabled) {
    navigate("#/mfa-setup"); return;
  }
  const page = PAGES[route] || renderOverview;
  const content = el("div", {});
  clear(root);
  root.append(shell(PAGES[route] ? route : "/overview", content));
  await page(content, navigate);
}
setUnauthorizedHandler(() => {
  if (!["/login", "/register"].includes(currentRoute())) navigate("#/login");
});
window.addEventListener("hashchange", render);
render();
// Hash dipakai untuk rute, jadi tautan lewati harus memindahkan fokus sendiri.
document.querySelector(".skip-link").addEventListener("click", (e) => {
  e.preventDefault();
  const main = document.getElementById("main");
  if (main) { main.tabIndex = -1; main.focus(); }
});
