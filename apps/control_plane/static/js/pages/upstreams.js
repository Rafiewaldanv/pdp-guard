import { api } from "../api.js";
import { clear, el, fmtDate } from "../dom.js";
import { icon } from "../icons.js";
import { canWritePolicy } from "../state.js";
import { PROVIDERS, providerName } from "../labels.js";
import {
  alertBox, badge, closeModal, dataTable, emptyState, errorState,
  field, loading, openModal, pageHead, selectInput, textInput, toast,
} from "../components/ui.js";

export async function renderUpstreams(root) {
  clear(root);
  root.append(pageHead("Penyedia AI",
    "",
    [canWritePolicy()
      ? el("button", { class: "btn", onclick: () => openCreate(root) }, [icon("plus", 18), "Tambah penyedia"])
      : null]));
  if (!canWritePolicy()) {
    root.append(alertBox("warn", "Anda hanya bisa melihat",
      "Pemilik dan admin yang dapat menambah penyedia."));
  }
  const slot = el("div", {}, [loading()]);
  root.append(slot);
  try {
    const data = await api("/admin/v1/upstream-configs");
    const rows = data.upstream_configs || [];
    clear(slot);
    if (!rows.length) {
      slot.append(el("section", { class: "card" }, [emptyState("Memakai penyedia bawaan operator",
        "Tambahkan penyedia bila organisasi Anda punya kontrak dan kunci sendiri.",
        canWritePolicy() ? el("button", { class: "btn", text: "Tambah penyedia", onclick: () => openCreate(root) }) : null)]));
      return;
    }
    slot.append(dataTable(
      [{ label: "Penyedia" }, { label: "Alamat" }, { label: "Penyimpanan data" },
       { label: "Nomor DPA" }, { label: "Lokasi data" }, { label: "Dibuat" }],
      rows.map((u) => [
        el("strong", { text: providerName(u.provider) }),
        el("span", { class: "mono", text: u.base_url_allowlisted }),
        u.zdr_verified ? badge("Tidak menyimpan (ZDR)", "ok") : badge("Belum terbukti", "warn"),
        u.dpa_ref || "-",
        !u.data_residency || u.data_residency === "unknown" ? "Belum diketahui" : u.data_residency,
        fmtDate(u.created_at),
      ])));
  } catch (err) { errorState(slot, err, () => renderUpstreams(root)); }
}
function openCreate(root) {
  const provider = selectInput("up-provider", Object.entries(PROVIDERS), "openai_api");
  const baseUrl = textInput("up-base", { placeholder: "https://api.openai.com/v1", required: true });
  const apiKey = textInput("up-key", { type: "password", autocomplete: "off", placeholder: "sk-..." });
  const zdr = el("input", { type: "checkbox", id: "up-zdr" });
  const dpa = textInput("up-dpa", { placeholder: "DPA-2026-014" });
  const residency = textInput("up-residency", { value: "unknown" });
  const slot = el("div", { "aria-live": "polite" });
  const submit = el("button", { class: "btn", type: "submit", text: "Simpan penyedia" });
  const form = el("form", { novalidate: true }, [
    slot,
    field("Penyedia", provider),
    field("Alamat (base URL)", baseUrl, "Wajib HTTPS dan ada di daftar alamat yang diizinkan."),
    field("Kunci dari penyedia (opsional)", apiKey, "Dienkripsi AES-256-GCM dan tidak ditampilkan lagi."),
    el("div", { class: "check" }, [zdr,
      el("label", { for: "up-zdr", text: "Perjanjian tanpa penyimpanan data (ZDR) sudah terbukti" })]),
    field("Nomor DPA (opsional)", dpa),
    field("Lokasi data", residency, "Kode negara, misalnya ID atau SG. Tulis unknown bila belum tahu."),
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
      closeModal(); toast("Penyedia tersimpan"); renderUpstreams(root);
    } catch (err) {
      slot.append(alertBox("danger", "Penyedia belum tersimpan", err.message));
      submit.disabled = false;
    }
  });
  openModal({ title: "Tambah penyedia AI", body: form });
}
