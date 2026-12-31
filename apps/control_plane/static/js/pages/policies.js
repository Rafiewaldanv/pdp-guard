import { api } from "../api.js";
import { clear, el, fmtDate, fmtNum } from "../dom.js";
import { icon } from "../icons.js";
import { canWritePolicy } from "../state.js";
import { ENTITIES, PROVIDERS } from "../labels.js";
import {
  alertBox, badge, closeModal, confirmDialog, dataTable, emptyState,
  errorState, field, loading, openModal, pageHead, segmented, selectInput, textInput, toast,
} from "../components/ui.js";

const TEMPLATE = {
  policy_id: "standar-kantor", schema_version: 1, mode: "shadow",
  on_detector_error: "fail_closed", require_upstream_zdr: false,
  allowed_providers: ["openai_api"], max_request_bytes: 1048576,
  max_stream_buffer_chars: 128,
  entities: Object.fromEntries(Object.keys(ENTITIES).map((k) => [k, {
    action: k === "CREDIT_CARD" || k === "SECRET_HIGH_ENT" ? "block_request" : "redact", enabled: true,
  }])),
  stream_guard: { cancel_upstream_on_leak: true, fallback_action: "terminate_stream_error_frame" },
  custom_rules: [],
};
const CHOICES = [
  ["redact", "Tutup, lalu kirim"], ["tokenize_request_only", "Tutup, buka di jawaban"],
  ["block_request", "Tolak permintaan"], ["off", "Biarkan lewat"],
];
function statusBadge(s) {
  return s === "active" ? badge("Aktif", "ok") : s === "shadow" ? badge("Menunggu", "warn") : badge(s === "retired" ? "Pernah aktif" : s || "-");
}
export async function renderPolicies(root) {
  clear(root);
  root.append(pageHead("Kebijakan",
    "Data mana yang ditutup, dan mana yang ditolak",
    [canWritePolicy()
      ? el("button", { class: "btn", onclick: () => openCreate(root) }, [icon("plus", 18), "Buat versi baru"])
      : null]));
  if (!canWritePolicy()) {
    root.append(alertBox("warn", "Anda hanya bisa melihat",
      "Pemilik dan admin yang dapat membuat dan mengaktifkan kebijakan."));
  }
  const slot = el("div", {}, [loading()]);
  root.append(slot);
  try {
    const data = await api("/admin/v1/policies");
    const policies = data.policies || [];
    clear(slot);
    if (!policies.length) {
      slot.append(el("section", { class: "card" }, [emptyState("Memakai aturan bawaan operator",
        "Buat versi sendiri bila perlu aturan yang berbeda untuk NIK, kartu, atau data lain.",
        canWritePolicy() ? el("button", { class: "btn", text: "Buat versi baru", onclick: () => openCreate(root) }) : null)]));
      return;
    }
    const activeVersion = {};
    for (const p of policies) if (p.status === "active") activeVersion[p.policy_key] = p.version;
    const activate = (p) => {
      const back = p.version < (activeVersion[p.policy_key] || 0);
      const label = back ? "Kembalikan" : "Aktifkan";
      return el("button", { class: "btn secondary small", "aria-label": `${label} ${p.policy_key} versi ${p.version}`, text: label, onclick: () => confirmDialog({
        title: `${label} versi ${p.version}?`,
        body: `${p.policy_key} versi ${p.version} berlaku mulai permintaan berikutnya. ${activeVersion[p.policy_key] ? `Versi ${activeVersion[p.policy_key]} berhenti dipakai dan bisa dikembalikan kapan saja.` : ""}${p.mode === "shadow" ? " Versi ini hanya mengamati, jadi data pribadi tetap terkirim apa adanya." : ""}`,
        confirmLabel: label,
        onConfirm: async () => {
          await api(`/admin/v1/policies/${p.id}/${back ? "rollback" : "promote"}`, { method: "POST", body: JSON.stringify({}) });
          toast(`Versi ${p.version} sekarang aktif`); renderPolicies(root);
        },
      }) });
    };
    slot.append(dataTable(
      [{ label: "Kebijakan" }, { label: "Versi", num: true }, { label: "Status" }, { label: "Cara kerja" },
       { label: "Dibuat" }, { label: "" }],
      policies.map((p) => [
        el("strong", { text: p.policy_key }), fmtNum(p.version), statusBadge(p.status),
        p.mode === "enforce" ? "Menutup dan menolak" : "Mengamati saja", fmtDate(p.created_at),
        canWritePolicy() && p.status !== "active" ? activate(p) : "",
      ])));
  } catch (err) { errorState(slot, err, () => renderPolicies(root)); }
}
function openCreate(root) {
  let policy = structuredClone(TEMPLATE);
  const editor = el("textarea", { id: "policy-json", class: "input policy-editor", spellcheck: "false" });
  const slot = el("div", { "aria-live": "polite" });
  const builder = el("div");
  const sync = () => { editor.value = JSON.stringify(policy, null, 2); };
  // Isian dan JSON menampilkan kebijakan yang sama. JSON adalah yang dikirim.
  function drawBuilder() {
    const name = textInput("policy-name", { maxlength: "128" }); name.value = policy.policy_id || "";
    name.addEventListener("input", () => { policy.policy_id = name.value.trim(); sync(); });
    const modeNote = el("div", { "aria-live": "polite" });
    const drawNote = () => {
      clear(modeNote);
      if (policy.mode === "shadow") modeNote.append(alertBox("warn", "Data pribadi tetap terkirim apa adanya",
        "Pakai mode ini sebentar saja, dengan data buatan, untuk melihat apa yang tertangkap."));
    };
    drawNote();
    const zdr = el("input", { type: "checkbox", id: "policy-zdr" }); zdr.checked = Boolean(policy.require_upstream_zdr);
    zdr.addEventListener("change", () => { policy.require_upstream_zdr = zdr.checked; sync(); });
    const providers = Object.entries(PROVIDERS).map(([k, label]) => {
      const box = el("input", { type: "checkbox", id: `prov-${k}` }); box.checked = (policy.allowed_providers || []).includes(k);
      box.addEventListener("change", () => {
        const rest = (policy.allowed_providers || []).filter((x) => x !== k);
        policy.allowed_providers = box.checked ? [...rest, k] : rest; sync();
      });
      return el("div", { class: "check" }, [box, el("label", { for: `prov-${k}`, text: label })]);
    });
    const rules = Object.entries(ENTITIES).map(([k, label]) => {
      const rule = policy.entities?.[k];
      const pick = selectInput(`rule-${k}`, CHOICES, !rule || !rule.enabled || rule.action === "allow" ? "off" : rule.action);
      pick.addEventListener("change", () => {
        policy.entities = { ...policy.entities, [k]: pick.value === "off" ? { action: "allow", enabled: false } : { action: pick.value, enabled: true } }; sync();
      });
      return el("li", {}, [el("label", { for: `rule-${k}`, text: label }), pick]);
    });
    clear(builder);
    builder.append(
      field("Nama kebijakan", name, "Pakai nama yang sama untuk menambah versi baru."),
      el("fieldset", { class: "field" }, [el("legend", { text: "Cara kerja" }),
        segmented("Cara kerja", [["shadow", "Mengamati saja"], ["enforce", "Menutup dan menolak"]], policy.mode,
          (v) => { policy.mode = v; sync(); drawNote(); })]),
      modeNote,
      el("fieldset", { class: "field" }, [el("legend", { text: "Yang dilakukan saat data ditemukan" }), el("ul", { class: "aturan" }, rules)]),
      el("fieldset", { class: "field" }, [el("legend", { text: "Penyedia AI yang diizinkan" }), ...providers]),
      el("div", { class: "check" }, [zdr, el("label", { for: "policy-zdr", text: "Hanya kirim ke penyedia yang terbukti tidak menyimpan data (ZDR)" })]));
  }
  sync(); drawBuilder();
  editor.addEventListener("change", () => {
    try { policy = JSON.parse(editor.value); drawBuilder(); } catch { /* pesan muncul saat disimpan */ }
  });
  const submit = el("button", { class: "btn", type: "submit", text: "Simpan versi" });
  const form = el("form", { novalidate: true }, [
    builder,
    el("details", {}, [el("summary", { text: "Ubah lewat JSON" }), field("Isi kebijakan", editor, "Untuk aturan pola sendiri (custom_rules). Diperiksa server saat disimpan.")]),
    slot,
    el("div", { class: "modal-actions" }, [
      el("button", { class: "btn secondary", type: "button", text: "Batal", onclick: () => closeModal() }),
      submit,
    ]),
  ]);
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); clear(slot);
    let parsed;
    try { parsed = JSON.parse(editor.value); }
    catch { slot.append(alertBox("danger", "JSON tidak valid", "Periksa koma dan kurung kurawal.")); editor.closest("details").open = true; editor.focus(); return; }
    submit.disabled = true;
    try {
      const data = await api("/admin/v1/policies", { method: "POST", body: JSON.stringify({ policy: parsed }) });
      closeModal();
      toast(`${data.policy_key} versi ${data.version} tersimpan, belum aktif`);
      renderPolicies(root);
    } catch (err) {
      slot.append(alertBox("danger", "Kebijakan belum tersimpan", err.message));
      submit.disabled = false;
    }
  });
  openModal({ title: "Buat versi baru", body: form, wide: true });
}
