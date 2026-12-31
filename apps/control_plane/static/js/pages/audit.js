import { api } from "../api.js";
import { clear, el, fmtDate, fmtNum } from "../dom.js";
import { canAudit } from "../state.js";
import { OUTCOMES, entityName, outcomeOf, providerName } from "../labels.js";
import {
  alertBox, badge, copyText, dataTable, emptyState, errorState, field,
  loading, openModal, pageHead, segmented, textInput,
} from "../components/ui.js";
import { chainCheck } from "../components/chain.js";

function outcomeBadge(ev) { return badge(...OUTCOMES[outcomeOf(ev)]); }
function found(ev) {
  const parts = Object.entries(ev.entity_counts_json || {}).filter(([, v]) => v);
  return parts.length
    ? el("div", { class: "temuan-baris" }, parts.map(([k, v]) => badge(v > 1 ? `${entityName(k)} x${v}` : entityName(k))))
    : el("span", { class: "muted", text: "-" });
}
function openDetail(ev) {
  const row = (label, value, mono) => [el("dt", { text: label }), el("dd", { class: mono ? "mono" : "" }, [value ?? "-"])];
  openModal({ title: "Rincian catatan", wide: true, body: el("div", {}, [
    el("dl", { class: "kv" }, [
      ...row("Hasil", outcomeBadge(ev)), ...row("Data ditemukan", found(ev)),
      ...row("Waktu", fmtDate(ev.occurred_at)), ...row("Penyedia AI", providerName(ev.provider)),
      ...row("Tanpa penyimpanan (ZDR)", ev.zdr_flag ? "Terverifikasi" : "Belum terverifikasi"),
      ...row("Kebijakan", ev.policy_version, true), ...row("Awalan kunci", ev.key_prefix, true),
      ...row("ID permintaan", ev.request_id, true),
      ...row("Latensi", `${fmtNum(ev.latency_ms)} ms`), ...row("Kode HTTP", String(ev.status_code ?? "-")),
    ]),
    el("div", { class: "hash-alir mono" }, [
      el("div", { text: `Sidik sebelumnya: ${ev.prev_hash || "-"}` }), el("div", { text: `Sidik catatan ini: ${ev.record_hash || "-"}` }),
    ]),
  ]) });
}
export async function renderAudit(root) {
  clear(root);
  root.append(pageHead("Jejak audit", "Isi pesan tidak pernah disimpan"));
  if (!canAudit()) {
    root.append(alertBox("warn", "Jejak audit tidak terbuka untuk peran Anda",
      "Pemilik, admin, dan auditor PPDP dapat membacanya."));
    return;
  }
  const chainSlot = el("div");
  const digestDate = textInput("digest-date", { type: "date" });
  digestDate.value = new Date().toISOString().slice(0, 10);
  const digestBtn = el("button", { class: "btn secondary", text: "Buat sidik harian" });
  const digestSlot = el("div", { "aria-live": "polite" });
  digestBtn.addEventListener("click", async () => {
    digestBtn.disabled = true; clear(digestSlot);
    try {
      const d = await api("/admin/v1/audit/daily-digest", {
        method: "POST", body: JSON.stringify({ date: digestDate.value }),
      });
      const text = JSON.stringify(d, null, 2);
      digestSlot.append(
        alertBox("ok", "Sidik harian siap disalin",
          "Simpan di luar sistem ini, misalnya di penyimpanan yang tidak bisa diubah (WORM). Di situlah gunanya sebagai pembanding."),
        el("div", { class: "secret-box mono", text }),
        el("button", { class: "btn secondary", type: "button", onclick: () => copyText(text, "Sidik tersalin") }, "Salin sidik"));
    } catch (err) { digestSlot.append(alertBox("danger", "Sidik gagal dibuat", err.message)); }
    finally { digestBtn.disabled = false; }
  });
  let outcome = "";
  const filterSlot = el("div");
  const search = textInput("audit-search", { type: "search", placeholder: "Awalan kunci, penyedia, atau ID" });
  const slot = el("div", { class: "stack" }, [loading()]);
  root.append(el("section", { class: "card" }, [el("h2", { text: "Keutuhan catatan" }), chainSlot]),
    el("div", { class: "toolbar" }, [filterSlot, field("Cari", search)]), slot,
    el("section", { class: "card" }, [
      el("h2", { text: "Sidik harian" }),
      el("p", { class: "muted", text: "Untuk disimpan pihak lain sebagai pembanding" }),
      el("div", { class: "quick-actions" }, [field("Tanggal", digestDate), digestBtn]), digestSlot,
    ]));
  let cursor = ""; let events = [];
  async function load(reset) {
    if (reset) { cursor = ""; events = []; }
    if (reset) { clear(slot); slot.append(loading()); }
    try {
      const q = new URLSearchParams({ limit: "50" });
      if (cursor) q.set("cursor", cursor);
      const data = await api(`/admin/v1/audit/events?${q}`);
      events = reset ? (data.events || []) : [...events, ...(data.events || [])];
      cursor = data.next_cursor || "";
      clear(chainSlot); chainSlot.append(...chainCheck(events));
      drawFilter(); draw();
    } catch (err) { errorState(slot, err, () => load(true)); }
  }
  function drawFilter() {
    const n = {};
    for (const ev of events) n[outcomeOf(ev)] = (n[outcomeOf(ev)] || 0) + 1;
    clear(filterSlot);
    filterSlot.append(segmented("Saring menurut hasil", [["", "Semua", fmtNum(events.length)],
      ...Object.keys(OUTCOMES).filter((k) => n[k]).map((k) => [k, OUTCOMES[k][0], fmtNum(n[k])])], outcome,
      (v) => { outcome = v; draw(); }));
  }
  function draw() {
    clear(slot);
    const term = search.value.trim().toLowerCase();
    const shown = events.filter((ev) =>
      (!outcome || outcomeOf(ev) === outcome) &&
      (!term || [ev.key_prefix, ev.provider, ev.request_id].join(" ").toLowerCase().includes(term)));
    if (!events.length) {
      slot.append(el("section", { class: "card" }, [emptyState("Belum ada catatan",
        "Catatan muncul setelah aplikasi Anda mengirim permintaan lewat gerbang.",
        el("a", { class: "btn", href: "#/api-keys", text: "Buat kunci API" }))]));
      return;
    }
    if (!shown.length) {
      slot.append(el("section", { class: "card" }, [emptyState("Tidak ada yang cocok",
        "Pilih Semua atau hapus kata pencarian.")]));
    } else {
      slot.append(dataTable(
        [{ label: "Waktu" }, { label: "Hasil" }, { label: "Data ditemukan" }, { label: "Penyedia AI" },
         { label: "Latensi", num: true }, { label: "" }],
        shown.map((ev) => [
          fmtDate(ev.occurred_at), outcomeBadge(ev), found(ev), providerName(ev.provider),
          ev.latency_ms === null || ev.latency_ms === undefined ? "-" : `${fmtNum(ev.latency_ms)} ms`,
          el("button", { class: "btn secondary small", "aria-label": `Lihat rincian ${ev.request_id}`, text: "Rincian", onclick: () => openDetail(ev) }),
        ])));
    }
    slot.append(el("p", { class: "small muted", text: `${fmtNum(shown.length)} dari ${fmtNum(events.length)} catatan` }));
    if (cursor) {
      slot.append(el("div", {}, [el("button", { class: "btn secondary", text: "Muat catatan lama",
        onclick: (e) => { e.currentTarget.disabled = true; load(false); } })]));
    }
  }
  search.addEventListener("input", draw);
  await load(true);
}
