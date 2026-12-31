import { api } from "../api.js";
import { clear, el, fmtDate, fmtNum } from "../dom.js";
import { icon } from "../icons.js";
import { canWriteKeys } from "../state.js";
import {
  alertBox, badge, closeModal, confirmDialog, copyText, dataTable,
  emptyState, errorState, field, loading, openModal, pageHead, selectInput, textInput, toast,
} from "../components/ui.js";

export async function renderKeys(root) {
  clear(root);
  const createBtn = canWriteKeys()
    ? el("button", { class: "btn", onclick: () => openCreate(root) }, [icon("plus", 18), "Buat kunci"])
    : null;
  root.append(pageHead("Kunci API",
    "Pakai satu kunci untuk satu aplikasi",
    [createBtn]));
  if (!canWriteKeys()) {
    root.append(alertBox("warn", "Anda hanya bisa melihat",
      "Pemilik, admin, dan pengembang yang dapat membuat atau mencabut kunci."));
  }
  const slot = el("div", {}, [loading()]);
  root.append(slot);
  try {
    const [data, polData] = await Promise.all([api("/admin/v1/api-keys"), api("/admin/v1/policies").catch(() => null)]);
    const keys = data.api_keys || [];
    const policyName = Object.fromEntries((polData?.policies || []).map((p) => [p.id, `${p.policy_key} v${p.version}`]));
    clear(slot);
    if (!keys.length) {
      slot.append(el("section", { class: "card" }, [emptyState("Belum ada kunci",
        "Buat kunci pertama, lalu pasang di aplikasi Anda.",
        canWriteKeys() ? el("button", { class: "btn", text: "Buat kunci", onclick: () => openCreate(root) }) : null)]));
      return;
    }
    slot.append(dataTable(
      [{ label: "Awalan kunci" }, { label: "Status" }, { label: "Per menit", num: true },
       { label: "Token per hari", num: true }, { label: "Kebijakan" }, { label: "Dibuat" }, { label: "" }],
      keys.map((k) => [
        el("span", { class: "mono", text: k.key_prefix }),
        k.revoked_at ? badge("Dicabut") : badge("Aktif", "ok"),
        fmtNum(k.rpm_limit),
        k.daily_token_cap ? fmtNum(k.daily_token_cap) : "Tanpa batas",
        k.policy_id ? policyName[k.policy_id] || k.policy_id.slice(0, 8) : "Yang sedang aktif",
        fmtDate(k.created_at),
        canWriteKeys() && !k.revoked_at
          ? el("button", { class: "btn secondary small", text: "Cabut", "aria-label": `Cabut kunci ${k.key_prefix}`, onclick: () => confirmDialog({
              title: `Cabut kunci ${k.key_prefix}?`,
              body: "Aplikasi yang memakainya langsung ditolak sampai dipasangi kunci baru. Kunci yang dicabut tidak bisa dihidupkan lagi.",
              confirmLabel: "Cabut kunci", danger: true,
              onConfirm: async () => {
                await api(`/admin/v1/api-keys/${k.id}`, { method: "DELETE" });
                toast("Kunci dicabut");
                renderKeys(root);
              },
            }) })
          : "",
      ])));
  } catch (err) { errorState(slot, err, () => renderKeys(root)); }
}
async function openCreate(root) {
  const rpm = textInput("key-rpm", { type: "number", min: "0", max: "1000000", value: "600" });
  const cap = textInput("key-cap", { type: "number", min: "0", value: "0" });
  const policies = (await api("/admin/v1/policies").catch(() => null))?.policies || [];
  const policyId = selectInput("key-policy", [["", "Yang sedang aktif"], ...policies.map((p) => [p.id, `${p.policy_key} versi ${p.version}`])], "");
  const scopes = textInput("key-scopes", { placeholder: "chat, embeddings" });
  const slot = el("div", { "aria-live": "polite" });
  const submit = el("button", { class: "btn", type: "submit", text: "Buat kunci" });
  const form = el("form", { novalidate: true }, [
    slot,
    field("Permintaan per menit", rpm, "0 berarti semua permintaan ditolak."),
    field("Token per hari", cap, "0 berarti tanpa batas."),
    field("Kebijakan", policyId),
    field("Cakupan (opsional)", scopes, "Pisahkan dengan koma. Kosong berarti cakupan bawaan."),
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
      slot.append(alertBox("danger", "Kunci belum dibuat", err.message));
      submit.disabled = false;
    }
  });
  openModal({ title: "Buat kunci", body: form });
}
function showRawKey(root, data) {
  const ack = el("input", { type: "checkbox", id: "key-ack" });
  const done = el("button", { class: "btn", text: "Selesai", disabled: true,
    onclick: () => { closeModal(); renderKeys(root); } });
  ack.addEventListener("change", () => { done.disabled = !ack.checked; });
  openModal({
    title: "Simpan kunci ini sekarang",
    body: el("div", {}, [
      alertBox("warn", "Kunci hanya tampil sekali",
        "Bila hilang, cabut lalu buat yang baru."),
      el("div", { class: "secret-box mono", text: data.api_key || "" }),
      el("button", { class: "btn secondary", type: "button",
        onclick: () => copyText(data.api_key || "", "Kunci tersalin") },
        [icon("copy", 18), "Salin kunci"]),
      el("h3", { class: "sambung", text: "Pasang di aplikasi Anda" }),
      el("pre", { class: "secret-box mono", text: `base_url = "${location.origin}/v1"\napi_key  = "${(data.api_key || "").slice(0, 12)}..."` }),
      el("div", { class: "check" }, [ack,
        el("label", { for: "key-ack", text: "Kunci sudah saya simpan di tempat aman" })]),
    ]),
    actions: [done],
  });
}
