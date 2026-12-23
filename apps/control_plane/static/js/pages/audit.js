import { api } from "../api.js";
import { clear, el, fmtDate, fmtNum } from "../dom.js";
import { canAudit, state } from "../state.js";
import {
  alertBox, badge, copyText, dataTable, emptyState, errorState, field,
  loading, pageHead, selectInput, textInput, toast,
} from "../components/ui.js";

function actionBadge(action) {
  const kind = action === "block" || action === "rejected" ? "danger"
    : action === "redact" ? "warn" : action === "allow" ? "ok" : "info";
  return badge(action, kind);
}
function entityText(counts) {
  if (!counts || typeof counts !== "object") return "-";
  const parts = Object.entries(counts).filter(([, v]) => v).map(([k, v]) => `${k}: ${v}`);
  return parts.length ? parts.join(", ") : "-";
}
export async function renderAudit(root) {
  clear(root);
  root.append(pageHead("Audit Trail",
    "Metadata pemrosesan saja: tanpa prompt, tanpa PII mentah, tanpa response. Setiap record terikat rantai hash HMAC."));
  if (!canAudit()) {
    root.append(alertBox("warn", "Tidak ada akses audit",
      `Role ${state.me?.role} tidak diizinkan membaca audit trail menurut RBAC backend.`));
    return;
  }
  const verifySlot = el("div", { "aria-live": "polite" });
  const verifyBtn = el("button", { class: "btn", text: "Verifikasi rantai hash" });
  verifyBtn.addEventListener("click", async () => {
    verifyBtn.disabled = true; clear(verifySlot);
    try {
      const r = await api("/admin/v1/audit/verify-chain", { method: "POST", body: JSON.stringify({}) });
      verifySlot.append(r.valid
        ? alertBox("ok", "Rantai hash valid", `${fmtNum(r.records_checked)} record diperiksa. Tidak ada record yang berubah sejak ditulis.`)
        : alertBox("danger", "Rantai hash tidak valid", "Ada record yang tidak cocok dengan hash-nya. Eskalasikan sebagai insiden dan jangan ubah data audit."));
    } catch (err) { verifySlot.append(alertBox("danger", "Verifikasi gagal", err.message)); }
    finally { verifyBtn.disabled = false; }
  });
  const digestDate = textInput("digest-date", { type: "date" });
  digestDate.value = new Date().toISOString().slice(0, 10);
  const digestBtn = el("button", { class: "btn secondary", text: "Buat daily digest" });
  const digestSlot = el("div", { "aria-live": "polite" });
  digestBtn.addEventListener("click", async () => {
    digestBtn.disabled = true; clear(digestSlot);
    try {
      const d = await api("/admin/v1/audit/daily-digest", {
        method: "POST", body: JSON.stringify({ date: digestDate.value }),
      });
      const text = JSON.stringify(d, null, 2);
      digestSlot.append(
        alertBox("ok", "Daily digest dibuat",
          "Salin digest ini ke storage WORM atau sistem eksternal. Digest hanya berguna sebagai jangkar bila disimpan di luar database ini."),
        el("div", { class: "secret-box mono", text }),
        el("button", { class: "btn secondary", type: "button", onclick: () => copyText(text, "Digest tersalin.") }, "Salin digest"));
    } catch (err) { digestSlot.append(alertBox("danger", "Digest gagal dibuat", err.message)); }
    finally { digestBtn.disabled = false; }
  });
  root.append(el("section", { class: "card" }, [
    el("h2", { text: "Integritas rantai" }),
    el("p", { class: "muted", text: "Verifikasi memeriksa ulang hash setiap record dari awal rantai tenant ini." }),
    el("div", { class: "quick-actions" }, [verifyBtn]),
    verifySlot,
    el("div", { class: "toolbar" }, [field("Tanggal digest", digestDate), digestBtn]),
    digestSlot,
  ]));
  const actionFilter = selectInput("audit-action", [
    ["", "Semua aksi"], ["allow", "allow"], ["redact", "redact"],
    ["block", "block"], ["rejected", "rejected"],
  ], "");
  const search = textInput("audit-search", { placeholder: "Prefix key, provider, request ID" });
  const slot = el("div", {}, [loading()]);
  root.append(el("div", { class: "toolbar" }, [
    field("Filter aksi", actionFilter), field("Cari di halaman ini", search),
  ]), slot);
  let cursor = ""; let events = [];
  async function load(reset) {
    if (reset) { cursor = ""; events = []; }
    clear(slot); slot.append(loading());
    try {
      const q = new URLSearchParams({ limit: "50" });
      if (cursor) q.set("cursor", cursor);
      const data = await api(`/admin/v1/audit/events?${q}`);
      events = reset ? (data.events || []) : [...events, ...(data.events || [])];
      cursor = data.next_cursor || "";
      draw();
    } catch (err) { errorState(slot, err, () => load(true)); }
  }
  function draw() {
    clear(slot);
    const term = search.value.trim().toLowerCase();
    const shown = events.filter((ev) =>
      (!actionFilter.value || ev.action === actionFilter.value) &&
      (!term || [ev.key_prefix, ev.provider, ev.request_id].join(" ").toLowerCase().includes(term)));
    if (!events.length) {
      slot.append(el("section", { class: "card" }, [emptyState("Belum ada event audit",
        "Event muncul setelah aplikasi klien mengirim request lewat gateway. Metadata saja yang dicatat, isi prompt tidak pernah disimpan.",
        el("a", { class: "btn", href: "#/api-keys", text: "Buat API key" }))]));
      return;
    }
    if (!shown.length) {
      slot.append(el("section", { class: "card" }, [emptyState("Tidak ada hasil untuk filter ini",
        "Longgarkan filter aksi atau kata pencarian untuk melihat event lain.")]));
    } else {
      slot.append(dataTable(
        [{ label: "Waktu" }, { label: "Aksi" }, { label: "Provider" },
         { label: "Entitas terdeteksi" }, { label: "Latensi", num: true },
         { label: "Status", num: true }, { label: "Record hash" }],
        shown.map((ev) => [
          fmtDate(ev.occurred_at), actionBadge(ev.action),
          el("span", { class: "mono", text: ev.provider || "-" }),
          entityText(ev.entity_counts_json),
          ev.latency_ms === null || ev.latency_ms === undefined ? "-" : `${fmtNum(ev.latency_ms)} ms`,
          fmtNum(ev.status_code),
          el("span", { class: "mono hash-cell", title: ev.record_hash || "", text: (ev.record_hash || "").slice(0, 16) }),
        ])));
    }
    slot.append(el("p", { class: "small muted", text: `Menampilkan ${fmtNum(shown.length)} dari ${fmtNum(events.length)} event yang sudah dimuat.` }));
    if (cursor) {
      slot.append(el("button", { class: "btn secondary", text: "Muat halaman berikutnya",
        onclick: () => load(false) }));
    }
  }
  actionFilter.addEventListener("change", draw);
  search.addEventListener("input", draw);
  await load(true);
}
