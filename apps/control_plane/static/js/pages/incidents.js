import { api } from "../api.js";
import { clear, el, fmtDate } from "../dom.js";
import { icon } from "../icons.js";
import { canIncidents } from "../state.js";
import { SEVERITY, providerName } from "../labels.js";
import {
  alertBox, badge, closeModal, emptyState, errorState, field,
  loading, openModal, pageHead, selectInput, textInput, toast,
} from "../components/ui.js";

function severityBadge(s) {
  const kind = s === "critical" || s === "high" ? "danger" : s === "medium" ? "warn" : "info";
  return badge(SEVERITY[s] || s, kind);
}
function summaryText(meta) {
  if (!meta || typeof meta !== "object") return "-";
  return meta.title || meta.summary || meta.description ||
    Object.entries(meta).map(([k, v]) => `${k}: ${v}`).join(", ") || "-";
}
const HOUR = 3600000;
export function remaining(incident, now = Date.now()) {
  const left = new Date(incident.deadline_at) - now;
  const h = Math.floor(Math.abs(left) / HOUR); const m = Math.floor((Math.abs(left) % HOUR) / 60000);
  const text = h ? `${h} jam ${m} menit` : `${m} menit`;
  return { late: left < 0, hours: left / HOUR, text: left < 0 ? `Lewat ${text}` : `Sisa ${text}` };
}
// Tiga ruas, satu ruas 24 jam, terisi sesuai waktu yang sudah terpakai.
function clock(i) {
  const r = remaining(i); const used = Math.min(72, Math.max(0, 72 - r.hours));
  return el("div", {}, [
    el("p", { class: `sisa${r.late ? " lewat" : ""}`, text: r.text }),
    el("div", { class: `jam${r.hours < 24 ? " genting" : ""}`, "aria-hidden": "true" }, [0, 1, 2].map((d) => {
      const fill = el("i"); fill.style.transform = `scaleX(${Math.min(1, Math.max(0, used / 24 - d))})`;
      return el("span", {}, [fill]);
    })),
    el("p", { class: "small muted", text: `Lapor paling lambat ${fmtDate(i.deadline_at)}` }),
  ]);
}
export async function renderIncidents(root) {
  clear(root);
  root.append(pageHead("Insiden",
    "Lapor paling lambat 3 x 24 jam",
    [canIncidents()
      ? el("button", { class: "btn", onclick: () => openCreate(root) }, [icon("plus", 16), "Catat insiden"])
      : null]));
  if (!canIncidents()) {
    root.append(alertBox("warn", "Insiden tidak terbuka untuk peran Anda",
      "Pemilik, admin, dan auditor PPDP dapat mengelolanya."));
    return;
  }
  const slot = el("div", {}, [loading()]);
  root.append(slot);
  try {
    const data = await api("/admin/v1/incidents");
    const rows = data.incidents || [];
    clear(slot);
    if (!rows.length) {
      slot.append(el("section", { class: "card" }, [emptyState("Tidak ada insiden",
        "Bila data pribadi bocor atau diduga bocor, catat segera supaya tenggat 72 jam terpantau.",
        el("button", { class: "btn", text: "Catat insiden", onclick: () => openCreate(root) }))]));
      return;
    }
    const downloadBundle = (i) =>
      el("button", { class: "btn secondary small", text: "Unduh berkas laporan",
          onclick: async (e) => {
            const btn = e.currentTarget; btn.disabled = true;
            try {
              const bundle = await api(`/admin/v1/incidents/${i.id}/export-bundle`,
                { method: "POST", body: JSON.stringify({}) });
              const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
              const url = URL.createObjectURL(blob);
              const a = document.createElement("a");
              a.href = url; a.download = `incident-${i.id}.json`;
              document.body.append(a); a.click(); a.remove();
              setTimeout(() => URL.revokeObjectURL(url), 1000);
              toast("Berkas insiden diunduh");
            } catch (err) { toast(err.message, "danger"); }
            finally { btn.disabled = false; }
          } });
    slot.append(el("div", { class: "insiden" }, [...rows].sort((a, b) => (b.status === "open") - (a.status === "open") || new Date(a.deadline_at) - new Date(b.deadline_at)).map((i) => {
      const meta = i.summary_meta || {};
      const about = [meta.data_categories, meta.provider ? providerName(meta.provider) : null].filter(Boolean).join(", lewat ");
      return el("section", { class: "card" }, [
        el("div", {}, [
          el("div", { class: "quick-actions" }, [severityBadge(i.severity), badge(i.status === "open" ? "Terbuka" : i.status, i.status === "open" ? "" : "ok")]),
          el("h2", { text: summaryText(meta) }),
          el("p", { class: "muted", text: `${about ? `${about}. ` : ""}Dicatat ${fmtDate(i.detected_at)}` }),
          downloadBundle(i),
        ]),
        i.status === "open" ? clock(i) : null,
      ]);
    })));
  } catch (err) { errorState(slot, err, () => renderIncidents(root)); }
}
function openCreate(root) {
  const severity = selectInput("inc-severity", [
    ...Object.entries(SEVERITY),
  ], "high");
  const title = textInput("inc-title", { placeholder: "Dugaan kebocoran lewat upstream", required: true, maxlength: "200" });
  const category = textInput("inc-category", { placeholder: "NIK, email, secret" });
  const provider = textInput("inc-provider", { placeholder: "openai_api" });
  const slot = el("div", { "aria-live": "polite" });
  const submit = el("button", { class: "btn", type: "submit", text: "Catat insiden" });
  const form = el("form", { novalidate: true }, [
    alertBox("warn", "Jangan tulis data pribadi di sini",
      "Cukup jenis datanya, misalnya NIK, dan perkiraan jumlahnya."),
    slot,
    field("Apa yang terjadi", title),
    field("Tingkat keparahan", severity),
    field("Jenis data (opsional)", category),
    field("Penyedia AI (opsional)", provider),
    el("div", { class: "modal-actions" }, [
      el("button", { class: "btn secondary", type: "button", text: "Batal", onclick: () => closeModal() }),
      submit,
    ]),
  ]);
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); clear(slot);
    if (!title.value.trim()) {
      title.setAttribute("aria-invalid", "true"); title.focus();
      slot.append(alertBox("danger", "Tulis dulu apa yang terjadi")); return;
    }
    submit.disabled = true;
    try {
      await api("/admin/v1/incidents", {
        method: "POST",
        body: JSON.stringify({
          severity: severity.value,
          summary_meta: {
            title: title.value.trim(),
            data_categories: category.value.trim(),
            provider: provider.value.trim(),
          },
        }),
      });
      closeModal(); toast("Insiden tercatat. Tenggat 72 jam berjalan.");
      renderIncidents(root);
    } catch (err) {
      slot.append(alertBox("danger", "Gagal mencatat insiden", err.message));
      submit.disabled = false;
    }
  });
  openModal({ title: "Catat insiden", body: form });
}
