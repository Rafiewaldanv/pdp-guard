import { api } from "../api.js";
import { clear, el, fmtDate } from "../dom.js";
import { icon } from "../icons.js";
import { canIncidents, state } from "../state.js";
import {
  alertBox, badge, closeModal, dataTable, emptyState, errorState, field,
  loading, openModal, pageHead, selectInput, textInput, toast,
} from "../components/ui.js";

function severityBadge(s) {
  const kind = s === "critical" || s === "high" ? "danger" : s === "medium" ? "warn" : "info";
  return badge(s, kind);
}
function summaryText(meta) {
  if (!meta || typeof meta !== "object") return "-";
  return meta.title || meta.summary || meta.description ||
    Object.entries(meta).map(([k, v]) => `${k}: ${v}`).join(", ") || "-";
}
export async function renderIncidents(root) {
  clear(root);
  root.append(pageHead("Insiden",
    "Pencatatan insiden dengan tenggat notifikasi 3 x 24 jam sejak kegagalan diketahui. Isi metadata saja, jangan masukkan PII mentah.",
    [canIncidents()
      ? el("button", { class: "btn", onclick: () => openCreate(root) }, [icon("plus", 16), "Catat insiden"])
      : null]));
  if (!canIncidents()) {
    root.append(alertBox("warn", "Tidak ada akses insiden",
      `Role ${state.me?.role} tidak diizinkan mengelola insiden menurut RBAC backend.`));
    return;
  }
  const slot = el("div", {}, [loading()]);
  root.append(slot);
  try {
    const data = await api("/admin/v1/incidents");
    const rows = data.incidents || [];
    clear(slot);
    if (!rows.length) {
      slot.append(el("section", { class: "card" }, [emptyState("Belum ada insiden tercatat",
        "Catat insiden segera saat kegagalan perlindungan data diketahui agar tenggat 72 jam terlacak sejak awal.",
        el("button", { class: "btn", text: "Catat insiden", onclick: () => openCreate(root) }))]));
      return;
    }
    slot.append(dataTable(
      [{ label: "Severity" }, { label: "Ringkasan" }, { label: "Terdeteksi" },
       { label: "Tenggat 72 jam" }, { label: "Status" }, { label: "Aksi" }],
      rows.map((i) => [
        severityBadge(i.severity),
        summaryText(i.summary_meta),
        fmtDate(i.detected_at),
        fmtDate(i.deadline_at),
        badge(i.status, i.status === "open" ? "warn" : "ok"),
        el("button", { class: "btn secondary small", text: "Unduh bundle",
          onclick: async (e) => {
            e.currentTarget.disabled = true;
            try {
              const bundle = await api(`/admin/v1/incidents/${i.id}/export-bundle`,
                { method: "POST", body: JSON.stringify({}) });
              const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
              const url = URL.createObjectURL(blob);
              const a = document.createElement("a");
              a.href = url; a.download = `incident-${i.id}.json`;
              document.body.append(a); a.click(); a.remove();
              setTimeout(() => URL.revokeObjectURL(url), 1000);
              toast("Bundle insiden diunduh.");
            } catch (err) { toast(err.message, "danger"); }
            finally { e.currentTarget.disabled = false; }
          } }),
      ])));
  } catch (err) { errorState(slot, err, () => renderIncidents(root)); }
}
function openCreate(root) {
  const severity = selectInput("inc-severity", [
    ["low", "low"], ["medium", "medium"], ["high", "high"], ["critical", "critical"],
  ], "high");
  const title = textInput("inc-title", { placeholder: "Dugaan kebocoran lewat upstream", required: true, maxlength: "200" });
  const category = textInput("inc-category", { placeholder: "NIK, email, secret" });
  const provider = textInput("inc-provider", { placeholder: "openai_api" });
  const slot = el("div", { "aria-live": "polite" });
  const submit = el("button", { class: "btn", type: "submit", text: "Catat insiden" });
  const form = el("form", { novalidate: true }, [
    alertBox("warn", "Metadata saja",
      "Jangan tulis PII mentah, prompt, atau secret di form ini. Tulis kategori dan perkiraan jumlah saja."),
    slot,
    field("Severity", severity),
    field("Judul insiden", title),
    field("Kategori data terdampak (opsional)", category),
    field("Provider upstream terdampak (opsional)", provider),
    el("div", { class: "modal-actions" }, [
      el("button", { class: "btn secondary", type: "button", text: "Batal", onclick: () => closeModal() }),
      submit,
    ]),
  ]);
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); clear(slot); submit.disabled = true;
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
      closeModal(); toast("Insiden tercatat. Tenggat 72 jam mulai berjalan.");
      renderIncidents(root);
    } catch (err) {
      slot.append(alertBox("danger", "Gagal mencatat insiden", err.message));
      submit.disabled = false;
    }
  });
  openModal({ title: "Catat insiden", body: form });
}
