import { logout, restoreSession, setUnauthorizedHandler } from "./api.js";
import { clear, el } from "./dom.js";
import { icon } from "./icons.js";
import { currentRoute, navigate } from "./router.js";
import { PRIVILEGED, state } from "./state.js";
import { badge, toast } from "./components/ui.js";
import { mfaBadge, renderLogin, renderMfaSetup, renderRegister } from "./pages/auth.js";
import { renderOverview } from "./pages/overview.js";
import { renderKeys } from "./pages/keys.js";
import { renderPolicies } from "./pages/policies.js";
import { renderUpstreams } from "./pages/upstreams.js";
import { renderAudit } from "./pages/audit.js";
import { renderCompliance } from "./pages/compliance.js";
import { renderIncidents } from "./pages/incidents.js";
import { renderAccount, renderTeam } from "./pages/team.js";

const NAV = [
  ["Utama", [["#/overview", "Ringkasan", "home"]]],
  ["Gateway", [
    ["#/api-keys", "API Keys", "key"],
    ["#/policies", "Policies", "policy"],
    ["#/upstreams", "Upstream Providers", "server"],
  ]],
  ["Kepatuhan", [
    ["#/audit", "Audit Trail", "audit"],
    ["#/compliance", "Compliance Center", "compliance"],
    ["#/incidents", "Insiden", "incident"],
  ]],
  ["Tenant", [
    ["#/team", "Tim dan RBAC", "users"],
    ["#/account", "Akun dan Keamanan", "user"],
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
function toggleTheme() {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem("pdp_theme", next); } catch { /* abaikan */ }
  render();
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
  sidebar.append(el("div", { class: "brand" }, [
    el("div", { class: "brand-name" }, [
      el("span", { class: "brand-mark" }, [icon("shield", 16)]), "PDP-Guard",
    ]),
    el("p", { class: "brand-sub", text: "Control Plane" }),
  ]));
  const nav = el("nav", { class: "nav" });
  for (const [group, items] of NAV) {
    nav.append(el("p", { class: "nav-group", text: group }));
    for (const [href, label, iconName] of items) {
      nav.append(el("a", {
        href, class: `#${route}` === href ? "active" : "",
        "aria-current": `#${route}` === href ? "page" : null,
      }, [icon(iconName), label]));
    }
  }
  sidebar.append(nav, el("div", { class: "sidebar-foot" }, [
    el("p", { text: "Technical control dan audit readiness." }),
    el("p", { text: "Bukan jaminan bebas denda." }),
  ]));
  const scrim = el("div", { class: "scrim hidden" });
  const menuBtn = el("button", { class: "icon-btn menu-btn", "aria-label": "Buka menu navigasi",
    "aria-expanded": "false", onclick: () => {
      const open = sidebar.classList.toggle("open");
      scrim.classList.toggle("hidden", !open);
      menuBtn.setAttribute("aria-expanded", String(open));
    } }, [icon("menu")]);
  scrim.addEventListener("click", () => {
    sidebar.classList.remove("open"); scrim.classList.add("hidden");
    menuBtn.setAttribute("aria-expanded", "false");
  });
  const healthDot = el("span", { class: "health-dot", "aria-hidden": "true" });
  const healthText = el("span", { class: "small muted health-text", text: "Memeriksa gateway..." });
  healthState().then((ok) => {
    healthDot.classList.toggle("down", !ok);
    healthText.textContent = ok ? "Gateway siap" : "Gateway belum siap";
  });
  const dark = document.documentElement.dataset.theme === "dark";
  const topbar = el("header", { class: "topbar" }, [
    menuBtn,
    el("div", { class: "tenant-chip" }, [
      el("span", { class: "small muted tenant-label", text: "Tenant" }),
      el("span", { class: "mono", title: state.me?.tenant_id || "", text: (state.me?.tenant_id || "").slice(0, 13) }),
      badge(state.me?.role || "-", "info"),
      mfaBadge(state.me),
    ]),
    el("div", { class: "spacer" }),
    el("div", { class: "tenant-chip", role: "status" }, [healthDot, healthText]),
    el("button", { class: "icon-btn", "aria-label": dark ? "Mode terang" : "Mode gelap",
      title: dark ? "Mode terang" : "Mode gelap", onclick: toggleTheme },
      [icon(dark ? "sun" : "moon")]),
    el("button", { class: "btn secondary small", onclick: async () => {
      await logout(); toast("Anda sudah keluar."); navigate("#/login");
    } }, [icon("logout", 16), "Keluar"]),
  ]);
  return el("div", { class: "shell" }, [
    sidebar, scrim,
    el("div", { class: "main" }, [topbar, el("main", { class: "content", id: "main" }, [content])]),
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
