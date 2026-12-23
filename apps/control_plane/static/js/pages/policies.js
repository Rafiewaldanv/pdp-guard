import { api } from "../api.js";
import { clear, el, fmtDate, fmtNum } from "../dom.js";
import { icon } from "../icons.js";
import { canWritePolicy, state } from "../state.js";
import {
  alertBox, badge, closeModal, confirmDialog, dataTable, emptyState,
  errorState, field, loading, openModal, pageHead, toast,
} from "../components/ui.js";

const TEMPLATE = {
  policy_id: "id-tenant-v1", schema_version: 1, mode: "shadow",
  on_detector_error: "fail_closed", require_upstream_zdr: false,
  allowed_providers: ["openai_api"], max_request_bytes: 1048576,
  max_stream_buffer_chars: 128,
  entities: {
    ID_NIK: { action: "redact", enabled: true },
    CREDIT_CARD: { action: "block_request", enabled: true },
    SECRET_HIGH_ENT: { action: "block_request", enabled: true },
    EMAIL: { action: "redact", enabled: true },
    PHONE_ID: { action: "redact", enabled: true },
  },
  stream_guard: { cancel_upstream_on_leak: true, fallback_action: "terminate_stream_error_frame" },
  custom_rules: [],
};
function statusBadge(s) {
  return s === "active" ? badge("Aktif", "ok") : s === "shadow" ? badge("Shadow", "warn") : badge(s || "-");
}
export async function renderPolicies(root) {
  clear(root);
  root.append(pageHead("Policies",
    "Versi policy deteksi PII. Versi baru mulai sebagai shadow, lalu di-promote menjadi aktif. Rollback mengaktifkan kembali versi lama.",
    [canWritePolicy()
      ? el("button", { class: "btn", onclick: () => openCreate(root) }, [icon("plus", 16), "Buat versi policy"])
      : null]));
  if (!canWritePolicy()) {
    root.append(alertBox("warn", "Mode baca saja",
      `Role ${state.me?.role} dapat melihat policy, tetapi hanya owner dan admin yang dapat membuat, promote, atau rollback.`));
  }
  const slot = el("div", {}, [loading()]);
  root.append(slot);
  try {
    const data = await api("/admin/v1/policies");
    const policies = data.policies || [];
    clear(slot);
    if (!policies.length) {
      slot.append(el("section", { class: "card" }, [emptyState("Belum ada policy tenant",
        "Mulai dari template shadow, amati hasil deteksi tanpa mengubah payload, lalu promote setelah yakin.",
        canWritePolicy() ? el("button", { class: "btn", text: "Buat versi policy", onclick: () => openCreate(root) }) : null)]));
      return;
    }
    slot.append(dataTable(
      [{ label: "Policy" }, { label: "Versi", num: true }, { label: "Mode" },
       { label: "Status" }, { label: "Dibuat" }, { label: "Aksi" }],
      policies.map((p) => [
        el("span", { class: "mono", text: p.policy_key }),
        fmtNum(p.version),
        badge(p.mode, p.mode === "enforce" ? "info" : "warn"),
        statusBadge(p.status),
        fmtDate(p.created_at),
        canWritePolicy() && p.status !== "active"
          ? el("span", { class: "quick-actions" }, [
              el("button", { class: "btn secondary small", text: "Promote", onclick: () => confirmDialog({
                title: "Promote policy ini?",
                body: `${p.policy_key} versi ${p.version} menjadi aktif dan versi aktif sebelumnya pensiun. Perubahan berlaku untuk request berikutnya.`,
                confirmLabel: "Promote",
                onConfirm: async () => {
                  await api(`/admin/v1/policies/${p.id}/promote`, { method: "POST", body: JSON.stringify({}) });
                  toast("Policy aktif diperbarui."); renderPolicies(root);
                },
              }) }),
              el("button", { class: "btn secondary small", text: "Rollback ke versi ini", onclick: () => confirmDialog({
                title: "Rollback ke versi ini?",
                body: `${p.policy_key} versi ${p.version} diaktifkan kembali sebagai rollback instan.`,
                confirmLabel: "Rollback",
                onConfirm: async () => {
                  await api(`/admin/v1/policies/${p.id}/rollback`, { method: "POST", body: JSON.stringify({}) });
                  toast("Rollback selesai."); renderPolicies(root);
                },
              }) }),
            ])
          : "-",
      ])));
  } catch (err) { errorState(slot, err, () => renderPolicies(root)); }
}
function openCreate(root) {
  const editor = el("textarea", { id: "policy-json", class: "input policy-editor", spellcheck: "false" });
  editor.value = JSON.stringify(TEMPLATE, null, 2);
  const slot = el("div", { "aria-live": "polite" });
  const submit = el("button", { class: "btn", type: "submit", text: "Simpan sebagai shadow" });
  const form = el("form", { novalidate: true }, [
    alertBox("warn", "Mulai dari shadow",
      "Mode shadow mengamati tanpa mengubah payload. Peringatan: shadow ke upstream non-ZDR berarti PII mentah tetap terkirim ke vendor. Gunakan hanya untuk validasi singkat dengan data sintetis."),
    slot,
    field("Policy JSON", editor, "Skema divalidasi server, termasuk kompatibilitas custom rule dengan RE2. on_detector_error wajib fail_closed."),
    el("div", { class: "modal-actions" }, [
      el("button", { class: "btn secondary", type: "button", text: "Batal", onclick: () => closeModal() }),
      submit,
    ]),
  ]);
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); clear(slot);
    let parsed;
    try { parsed = JSON.parse(editor.value); }
    catch { slot.append(alertBox("danger", "JSON tidak valid", "Periksa koma dan kurung kurawal, lalu coba lagi.")); editor.focus(); return; }
    submit.disabled = true;
    try {
      const data = await api("/admin/v1/policies", { method: "POST", body: JSON.stringify({ policy: parsed }) });
      closeModal();
      toast(`Policy ${data.policy_key} versi ${data.version} tersimpan sebagai shadow.`);
      renderPolicies(root);
    } catch (err) {
      slot.append(alertBox("danger", "Policy ditolak server", err.message));
      submit.disabled = false;
    }
  });
  openModal({ title: "Buat versi policy", body: form, wide: true });
}
