import { api } from "../api.js";
import { clear, el, fmtDate } from "../dom.js";
import { icon } from "../icons.js";
import { canWritePolicy, state } from "../state.js";
import {
  alertBox, badge, closeModal, dataTable, emptyState, errorState,
  field, loading, openModal, pageHead, selectInput, textInput, toast,
} from "../components/ui.js";

const PROVIDERS = [
  ["openai_api", "OpenAI API (default, ZDR perlu persetujuan)"],
  ["openai_enterprise_zdr", "OpenAI Enterprise ZDR"],
  ["anthropic_api", "Anthropic API"],
  ["anthropic_efs_zdr", "Anthropic Enterprise / EFS ZDR"],
  ["vertex_ai", "Google Vertex AI"],
  ["vertex_ai_enterprise", "Google Vertex AI Enterprise"],
];
export async function renderUpstreams(root) {
  clear(root);
  root.append(pageHead("Upstream Providers",
    "Penyedia LLM tujuan gateway per tenant. API key upstream disimpan terenkripsi envelope dan tidak pernah ditampilkan kembali.",
    [canWritePolicy()
      ? el("button", { class: "btn", onclick: () => openCreate(root) }, [icon("plus", 16), "Tambah upstream"])
      : null]));
  if (!canWritePolicy()) {
    root.append(alertBox("warn", "Mode baca saja",
      `Role ${state.me?.role} dapat melihat upstream, tetapi hanya owner dan admin yang dapat menambah.`));
  }
  const slot = el("div", {}, [loading()]);
  root.append(slot);
  try {
    const data = await api("/admin/v1/upstream-configs");
    const rows = data.upstream_configs || [];
    clear(slot);
    if (!rows.length) {
      slot.append(el("section", { class: "card" }, [emptyState("Belum ada upstream tenant",
        "Gateway memakai upstream bawaan operator. Tambahkan konfigurasi BYOK bila tenant membawa API key vendor sendiri.",
        canWritePolicy() ? el("button", { class: "btn", text: "Tambah upstream", onclick: () => openCreate(root) }) : null)]));
      return;
    }
    slot.append(dataTable(
      [{ label: "Provider" }, { label: "Base URL" }, { label: "ZDR" },
       { label: "Referensi DPA" }, { label: "Residensi data" }, { label: "Dibuat" }],
      rows.map((u) => [
        el("span", { class: "mono", text: u.provider }),
        el("span", { class: "mono", text: u.base_url_allowlisted }),
        u.zdr_verified ? badge("ZDR Verified", "ok") : badge("Unverified", "warn"),
        u.dpa_ref || "-",
        u.data_residency || "unknown",
        fmtDate(u.created_at),
      ])));
    slot.append(el("p", { class: "small muted", text:
      "Badge ZDR Verified adalah flag operator. Nyalakan hanya setelah persetujuan ZDR atau DPA enterprise vendor benar-benar terverifikasi." }));
  } catch (err) { errorState(slot, err, () => renderUpstreams(root)); }
}
function openCreate(root) {
  const provider = selectInput("up-provider", PROVIDERS, "openai_api");
  const baseUrl = textInput("up-base", { placeholder: "https://api.openai.com/v1", required: true });
  const apiKey = textInput("up-key", { type: "password", autocomplete: "off", placeholder: "Kunci vendor, disimpan terenkripsi" });
  const zdr = el("input", { type: "checkbox", id: "up-zdr" });
  const dpa = textInput("up-dpa", { placeholder: "Nomor atau tautan internal DPA" });
  const residency = textInput("up-residency", { placeholder: "unknown, ID, SG, US", value: "unknown" });
  const slot = el("div", { "aria-live": "polite" });
  const submit = el("button", { class: "btn", type: "submit", text: "Simpan upstream" });
  const form = el("form", { novalidate: true }, [
    slot,
    field("Provider", provider),
    field("Base URL", baseUrl, "Wajib HTTPS dan hostname harus lolos allowlist egress gateway."),
    field("API key vendor (BYOK, opsional)", apiKey, "Dienkripsi AES-256-GCM per tenant. Tidak akan ditampilkan lagi."),
    el("div", { class: "check" }, [zdr,
      el("label", { for: "up-zdr", text: "ZDR atau DPA enterprise sudah terverifikasi dengan vendor" })]),
    field("Referensi DPA (opsional)", dpa),
    field("Residensi data", residency),
    el("div", { class: "modal-actions" }, [
      el("button", { class: "btn secondary", type: "button", text: "Batal", onclick: () => closeModal() }),
      submit,
    ]),
  ]);
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); clear(slot); submit.disabled = true;
    try {
      await api("/admin/v1/upstream-configs", {
        method: "POST",
        body: JSON.stringify({
          provider: provider.value, base_url: baseUrl.value.trim(),
          api_key: apiKey.value || null, zdr_verified: zdr.checked,
          dpa_ref: dpa.value.trim() || null,
          data_residency: residency.value.trim() || "unknown",
        }),
      });
      apiKey.value = "";
      closeModal(); toast("Upstream tersimpan."); renderUpstreams(root);
    } catch (err) {
      slot.append(alertBox("danger", "Gagal menyimpan upstream", err.message));
      submit.disabled = false;
    }
  });
  openModal({ title: "Tambah upstream provider", body: form });
}
