import { api } from "../api.js";
import { clear, el, fmtDate, fmtNum } from "../dom.js";
import { icon } from "../icons.js";
import { canWriteKeys, state } from "../state.js";
import {
  alertBox, badge, closeModal, confirmDialog, copyText, dataTable,
  emptyState, errorState, field, loading, openModal, pageHead, textInput, toast,
} from "../components/ui.js";

export async function renderKeys(root) {
  clear(root);
  const createBtn = canWriteKeys()
    ? el("button", { class: "btn", onclick: () => openCreate(root) }, [icon("plus", 16), "Buat API key"])
    : null;
  root.append(pageHead("API Keys",
    "Kunci untuk aplikasi klien mengakses gateway. Kunci mentah hanya tampil satu kali saat dibuat.",
    [createBtn]));
  if (!canWriteKeys()) {
    root.append(alertBox("warn", "Mode baca saja",
      `Role ${state.me?.role} tidak dapat membuat atau mencabut API key menurut RBAC backend.`));
  }
  const slot = el("div", {}, [loading()]);
  root.append(slot);
  try {
    const data = await api("/admin/v1/api-keys");
    const keys = data.api_keys || [];
    clear(slot);
    if (!keys.length) {
      slot.append(el("section", { class: "card" }, [emptyState("Belum ada API key",
        "Buat kunci pertama, lalu arahkan base_url aplikasi klien ke gateway ini.",
        canWriteKeys() ? el("button", { class: "btn", text: "Buat API key", onclick: () => openCreate(root) }) : null)]));
      return;
    }
    slot.append(dataTable(
      [{ label: "Prefix" }, { label: "Status" }, { label: "RPM", num: true },
       { label: "Batas token harian", num: true }, { label: "Policy" },
       { label: "Scopes" }, { label: "Dibuat" }, { label: "Aksi" }],
      keys.map((k) => [
        el("span", { class: "mono", text: k.key_prefix }),
        k.revoked_at ? badge("Dicabut", "danger") : badge("Aktif", "ok"),
        fmtNum(k.rpm_limit),
        k.daily_token_cap ? fmtNum(k.daily_token_cap) : "Tanpa batas",
        k.policy_id ? el("span", { class: "mono", text: String(k.policy_id).slice(0, 8) }) : "Bawaan",
        (k.scopes || []).length ? (k.scopes || []).join(", ") : "-",
        fmtDate(k.created_at),
        canWriteKeys() && !k.revoked_at
          ? el("button", { class: "btn secondary small", text: "Cabut", onclick: () => confirmDialog({
              title: "Cabut API key ini?",
              body: `Kunci prefix ${k.key_prefix} langsung ditolak gateway di semua replika. Aplikasi yang memakainya akan gagal sampai diganti kunci baru.`,
              confirmLabel: "Cabut kunci", danger: true,
              onConfirm: async () => {
                await api(`/admin/v1/api-keys/${k.id}`, { method: "DELETE" });
                toast("API key dicabut.");
                renderKeys(root);
              },
            }) })
          : "-",
      ])));
  } catch (err) { errorState(slot, err, () => renderKeys(root)); }
}
async function openCreate(root) {
  const rpm = textInput("key-rpm", { type: "number", min: "0", max: "1000000", value: "600" });
  const cap = textInput("key-cap", { type: "number", min: "0", value: "0" });
  const policyId = textInput("key-policy", { placeholder: "UUID policy, kosongkan untuk bawaan" });
  const scopes = textInput("key-scopes", { placeholder: "chat, embeddings" });
  const slot = el("div", { "aria-live": "polite" });
  const submit = el("button", { class: "btn", type: "submit", text: "Buat kunci" });
  const form = el("form", { novalidate: true }, [
    slot,
    field("Batas request per menit (RPM)", rpm, "0 berarti tidak ada request yang diizinkan."),
    field("Batas token harian", cap, "0 berarti tanpa batas harian."),
    field("Policy ID (opsional)", policyId, "UUID versi policy tenant. Kosong memakai policy bawaan operator."),
    field("Scopes (opsional)", scopes, "Pisahkan dengan koma. Kosong berarti scope bawaan."),
    el("div", { class: "modal-actions" }, [
      el("button", { class: "btn secondary", type: "button", text: "Batal", onclick: () => closeModal() }),
      submit,
    ]),
  ]);
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); clear(slot); submit.disabled = true;
    try {
      const data = await api("/admin/v1/api-keys", {
        method: "POST",
        body: JSON.stringify({
          rpm_limit: Number(rpm.value || 600),
          daily_token_cap: Number(cap.value || 0),
          policy_id: policyId.value.trim() || null,
          scopes: scopes.value.split(",").map((s) => s.trim()).filter(Boolean),
        }),
      });
      showRawKey(root, data);
    } catch (err) {
      slot.append(alertBox("danger", "Gagal membuat kunci", err.message));
      submit.disabled = false;
    }
  });
  openModal({ title: "Buat API key", body: form });
}
function showRawKey(root, data) {
  const ack = el("input", { type: "checkbox", id: "key-ack" });
  const done = el("button", { class: "btn", text: "Selesai", disabled: true,
    onclick: () => { closeModal(); renderKeys(root); } });
  ack.addEventListener("change", () => { done.disabled = !ack.checked; });
  openModal({
    title: "Simpan API key sekarang",
    body: el("div", {}, [
      alertBox("warn", "Kunci ini hanya tampil satu kali",
        "Server hanya menyimpan hash HMAC. Bila hilang, cabut kunci ini dan buat yang baru."),
      el("div", { class: "secret-box mono", text: data.api_key || "" }),
      el("button", { class: "btn secondary", type: "button",
        onclick: () => copyText(data.api_key || "", "API key tersalin.") },
        [icon("copy", 16), "Salin API key"]),
      el("div", { class: "check" }, [ack,
        el("label", { for: "key-ack", text: "Saya sudah menyimpan kunci ini di secret manager." })]),
    ]),
    actions: [done],
  });
}
