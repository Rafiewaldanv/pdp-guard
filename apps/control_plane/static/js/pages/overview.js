import { api } from "../api.js";
import { clear, el, fmtNum } from "../dom.js";
import { canAudit, state } from "../state.js";
import { alertBox, badge, emptyState, errorState, loading, pageHead } from "../components/ui.js";

function kpi(label, value, note) {
  return el("section", { class: "card" }, [
    el("p", { class: "kpi-label", text: label }),
    el("p", { class: "kpi-value", text: value }),
    note ? el("p", { class: "kpi-note", text: note }) : null,
  ]);
}
export async function renderOverview(root) {
  clear(root);
  root.append(pageHead("Ringkasan",
    "Keadaan gateway dan bukti audit tenant Anda, langsung dari endpoint nyata. Tidak ada angka contoh."));
  const slot = el("div", {}, [loading()]);
  root.append(slot);
  try {
    const [live, ready] = await Promise.all([
      fetch("/health/live").then((r) => r.ok).catch(() => false),
      fetch("/health/ready").then((r) => r.ok).catch(() => false),
    ]);
    const jobs = {
      keys: api("/admin/v1/api-keys").catch(() => null),
      upstreams: api("/admin/v1/upstream-configs").catch(() => null),
      policies: api("/admin/v1/policies").catch(() => null),
    };
    if (canAudit()) {
      jobs.audit = api("/admin/v1/audit/events?limit=200").catch(() => null);
      jobs.incidents = api("/admin/v1/incidents").catch(() => null);
    }
    const data = {};
    for (const [k, p] of Object.entries(jobs)) data[k] = await p;
    const events = data.audit?.events || [];
    const actions = {};
    for (const ev of events) actions[ev.action] = (actions[ev.action] || 0) + 1;
    const activeKeys = (data.keys?.api_keys || []).filter((k) => !k.revoked_at).length;
    const zdr = (data.upstreams?.upstream_configs || []).filter((u) => u.zdr_verified).length;
    const upstreamTotal = (data.upstreams?.upstream_configs || []).length;
    const openIncidents = (data.incidents?.incidents || []).filter((i) => i.status === "open").length;
    clear(slot);
    if (!state.me?.mfa_enabled && ["owner", "admin", "auditor_ppdp"].includes(state.me?.role)) {
      slot.append(alertBox("warn", "MFA belum aktif",
        "Aktifkan MFA agar endpoint sensitif dapat dipakai. Buka menu Akun dan Keamanan."));
    }
    slot.append(el("div", { class: "grid kpi" }, [
      kpi("Status gateway", live && ready ? "Siap" : "Periksa", live ? "Health live dan ready merespons." : "Health tidak merespons."),
      kpi("API key aktif", fmtNum(activeKeys), "Dari daftar API key tenant."),
      kpi("Upstream ZDR terverifikasi", `${fmtNum(zdr)} dari ${fmtNum(upstreamTotal)}`, "Flag hanya sah setelah verifikasi vendor."),
      canAudit()
        ? kpi("Insiden terbuka", fmtNum(openIncidents), "Tenggat notifikasi 3 x 24 jam sejak terdeteksi.")
        : kpi("Role Anda", state.me?.role || "-", "Akses mengikuti matriks RBAC backend."),
    ]));
    const auditCard = el("section", { class: "card" }, [el("h2", { text: "Aktivitas audit terakhir" })]);
    if (!canAudit()) {
      auditCard.append(el("p", { class: "muted", text: "Audit trail tersedia untuk owner, admin, dan auditor PPDP." }));
    } else if (!events.length) {
      auditCard.append(emptyState("Belum ada trafik data-plane",
        "Log audit diisi otomatis saat aplikasi klien mengirim request lewat gateway. Buat API key, arahkan base_url aplikasi ke gateway, lalu kembali ke halaman ini.",
        el("a", { class: "btn", href: "#/api-keys", text: "Buat API key pertama" })));
    } else {
      const total = events.length;
      const rows = ["allow", "redact", "block", "rejected"].filter((a) => actions[a]);
      const other = Object.keys(actions).filter((a) => !rows.includes(a));
      for (const action of [...rows, ...other]) {
        const pct = Math.round((actions[action] / total) * 100);
        const fill = el("div", { class: `bar-fill${action === "block" || action === "rejected" ? " danger" : action === "redact" ? " warn" : ""}` });
        fill.style.width = `${pct}%`;
        auditCard.append(el("div", { class: "bar-row" }, [
          el("span", { class: "mono", text: action }),
          el("div", { class: "bar-track" }, [fill]),
          el("span", { class: "num", text: `${fmtNum(actions[action])} (${pct}%)` }),
        ]));
      }
      auditCard.append(el("p", { class: "small muted", text: `Berdasarkan ${fmtNum(total)} event audit terbaru. Metadata saja, tanpa isi prompt.` }));
      const verifyBtn = el("button", { class: "btn secondary", text: "Verifikasi rantai hash" });
      const verifySlot = el("div", { "aria-live": "polite" });
      verifyBtn.addEventListener("click", async () => {
        verifyBtn.disabled = true;
        try {
          const r = await api("/admin/v1/audit/verify-chain", { method: "POST", body: JSON.stringify({}) });
          clear(verifySlot);
          verifySlot.append(r.valid
            ? alertBox("ok", "Rantai hash valid", `${fmtNum(r.records_checked)} record diperiksa, tidak ada yang berubah.`)
            : alertBox("danger", "Rantai hash tidak valid", "Ada record yang tidak cocok. Eskalasikan sebagai insiden."));
        } catch (err) {
          clear(verifySlot); verifySlot.append(alertBox("danger", "Verifikasi gagal", err.message));
        } finally { verifyBtn.disabled = false; }
      });
      auditCard.append(verifyBtn, verifySlot);
    }
    const policyCard = el("section", { class: "card" }, [el("h2", { text: "Policy" })]);
    const policies = data.policies?.policies || [];
    if (!policies.length) {
      policyCard.append(emptyState("Belum ada policy tenant",
        "Gateway memakai policy bawaan operator. Buat versi policy tenant untuk shadow lalu promote.",
        el("a", { class: "btn secondary", href: "#/policies", text: "Lihat policy" })));
    } else {
      const active = policies.filter((p) => p.status === "active");
      policyCard.append(el("p", {}, [
        `${fmtNum(policies.length)} versi tersimpan, ${fmtNum(active.length)} aktif. `,
        active.length ? badge(active[0].policy_key, "ok") : badge("belum ada yang aktif", "warn"),
      ]));
    }
    slot.append(el("div", { class: "grid two" }, [auditCard, policyCard]));
    slot.append(el("section", { class: "card" }, [
      el("h2", { text: "Tindakan cepat" }),
      el("div", { class: "quick-actions" }, [
        el("a", { class: "btn secondary", href: "#/api-keys", text: "API Keys" }),
        el("a", { class: "btn secondary", href: "#/policies", text: "Policies" }),
        canAudit() ? el("a", { class: "btn secondary", href: "#/compliance", text: "Ekspor DPIA" }) : null,
        canAudit() ? el("a", { class: "btn secondary", href: "#/audit", text: "Audit Trail" }) : null,
      ]),
    ]));
  } catch (err) { errorState(slot, err, () => renderOverview(root)); }
}
