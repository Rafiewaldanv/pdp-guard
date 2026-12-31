import { api, apiDownload } from "../api.js";
import { clear, el, fmtNum } from "../dom.js";
import { icon } from "../icons.js";
import { canAudit } from "../state.js";
import { OUTCOMES } from "../labels.js";
import { alertBox, emptyState, loading, pageHead, toast } from "../components/ui.js";

const ACTIONS = {
  forwarded: "Permintaan diteruskan", shadow_forwarded: "Permintaan diamati", blocked: "Ditolak karena isinya",
  rejected: "Ditolak karena aturan akses", upstream_error: OUTCOMES.gagal[0],
};
async function download(path, format, filename, btn) {
  btn.disabled = true;
  try {
    await apiDownload(path, { format }, filename);
    toast(`${filename} diunduh`);
  } catch (err) { toast(err.message, "danger"); }
  finally { btn.disabled = false; }
}
function downloadBtn(label, path, format, filename) {
  const btn = el("button", { class: "btn secondary small", "aria-label": `Unduh ${filename}`, onclick: () => download(path, format, filename, btn) },
    [icon("download", 18), label]);
  return btn;
}
export async function renderCompliance(root) {
  clear(root);
  root.append(pageHead("Bukti kepatuhan",
    "Draf untuk ditinjau PPDP dan penasihat hukum"));
  if (!canAudit()) {
    root.append(alertBox("warn", "Unduhan tidak terbuka untuk peran Anda",
      "Pemilik, admin, dan auditor PPDP dapat mengunduhnya."));
    return;
  }
  const lembar = (title, lines) => el("div", { class: "lembar", "aria-hidden": "true" },
    [el("b", { text: title }), ...lines.split("").map((c) => {
      const line = el("i", { class: c === "s" || c === "m" ? c : "" }); line.style.width = { a: "100%", b: "82%", c: "56%", s: "64%", m: "44%" }[c];
      return line;
    })]);
  const preview = el("section", { class: "card" }, [el("h2", { text: "Isi berkas saat ini" }), loading()]);
  const dpia = "/admin/v1/compliance/dpia-export"; const ropa = "/admin/v1/compliance/ropa-export";
  root.append(el("div", { class: "berkas" }, [
    el("section", { class: "card" }, [lembar("DPIA", "abcsabmabc"), el("div", {}, [
      el("h2", { text: "Penilaian dampak (DPIA)" }),
      el("p", { class: "muted", text: "Risiko pemakaian AI di organisasi Anda" }),
      el("div", { class: "quick-actions" }, [
        downloadBtn("PDF", dpia, "pdf", "dpia-bundle.pdf"), downloadBtn("CSV", dpia, "csv", "dpia-bundle.csv"),
        downloadBtn("JSON", dpia, "json", "dpia-bundle.json"),
      ]),
    ])]),
    el("section", { class: "card" }, [lembar("RoPA", "amasabasab"), el("div", {}, [
      el("h2", { text: "Catatan pemrosesan (RoPA)" }),
      el("p", { class: "muted", text: "Data apa diproses, dan dikirim ke mana" }),
      el("div", { class: "quick-actions" }, [
        downloadBtn("CSV", ropa, "csv", "ropa.csv"), downloadBtn("JSON", ropa, "json", "ropa.json"),
      ]),
    ])]),
  ]), preview);
  try {
    const bundle = await api("/admin/v1/compliance/dpia-export", {
      method: "POST", body: JSON.stringify({ format: "json" }),
    });
    clear(preview);
    preview.append(el("h2", { text: "Isi berkas saat ini" }));
    const summary = bundle.audit_summary || bundle.summary || {};
    const entries = Object.entries(summary);
    if (!entries.length && !bundle.tenant) {
      preview.append(emptyState("Belum ada yang dirangkum",
        "Berkas tetap bisa diunduh dan akan menyebut bahwa datanya kosong."));
      return;
    }
    const dl = el("dl", { class: "kv" });
    if (bundle.tenant?.name) dl.append(el("dt", { text: "Organisasi" }), el("dd", { text: bundle.tenant.name }));
    for (const [k, v] of entries) {
      dl.append(el("dt", { text: ACTIONS[k] || k }), el("dd", { class: "num", text: fmtNum(v) }));
    }
    if (Array.isArray(bundle.policies)) {
      dl.append(el("dt", { text: "Versi kebijakan" }), el("dd", { class: "num", text: fmtNum(bundle.policies.length) }));
    }
    if (Array.isArray(bundle.upstream_transfers)) {
      dl.append(el("dt", { text: "Penyedia AI terdaftar" }), el("dd", { class: "num", text: fmtNum(bundle.upstream_transfers.length) }));
    }
    preview.append(dl);
  } catch (err) {
    clear(preview);
    preview.append(el("h2", { text: "Isi berkas saat ini" }),
      alertBox("danger", "Isi berkas gagal dimuat", err.message));
  }
}
