import { api, apiDownload } from "../api.js";
import { clear, el, fmtNum } from "../dom.js";
import { icon } from "../icons.js";
import { canAudit, state } from "../state.js";
import { alertBox, emptyState, loading, pageHead, toast } from "../components/ui.js";

async function download(path, format, filename, btn) {
  btn.disabled = true;
  try {
    await apiDownload(path, { format }, filename);
    toast(`Unduhan ${filename} dimulai.`);
  } catch (err) { toast(err.message, "danger"); }
  finally { btn.disabled = false; }
}
function downloadBtn(label, path, format, filename) {
  const btn = el("button", { class: "btn secondary", onclick: () => download(path, format, filename, btn) },
    [icon("download", 16), label]);
  return btn;
}
export async function renderCompliance(root) {
  clear(root);
  root.append(pageHead("Compliance Center",
    "Paket bukti teknis untuk DPIA dan Record of Processing Activities, siap ditinjau PPDP."));
  root.append(alertBox("warn", "Batas klaim yang jujur",
    "PDP-Guard adalah technical control dan alat audit readiness. Ekspor ini adalah draf bukti teknis, bukan pengganti penilaian PPDP atau penasihat hukum, dan bukan jaminan bebas denda."));
  if (!canAudit()) {
    root.append(alertBox("warn", "Tidak ada akses ekspor",
      `Role ${state.me?.role} tidak diizinkan mengekspor bukti kepatuhan menurut RBAC backend.`));
    return;
  }
  const preview = el("section", { class: "card" }, [
    el("h2", { text: "Pratinjau ringkas" }), loading(),
  ]);
  root.append(el("div", { class: "download-grid" }, [
    el("section", { class: "card download-card" }, [
      el("h2", { text: "Paket bukti DPIA" }),
      el("p", { class: "muted", text: "Tenant, policy, upstream, dan ringkasan audit untuk penilaian dampak pemrosesan AI. Format JSON, CSV, dan PDF." }),
      downloadBtn("Unduh JSON", "/admin/v1/compliance/dpia-export", "json", "dpia-bundle.json"),
      downloadBtn("Unduh CSV", "/admin/v1/compliance/dpia-export", "csv", "dpia-bundle.csv"),
      downloadBtn("Unduh PDF", "/admin/v1/compliance/dpia-export", "pdf", "dpia-bundle.pdf"),
    ]),
    el("section", { class: "card download-card" }, [
      el("h2", { text: "Record of Processing Activities" }),
      el("p", { class: "muted", text: "Daftar aktivitas pemrosesan dan aliran transfer ke provider LLM. Format JSON dan CSV sesuai dukungan backend." }),
      downloadBtn("Unduh JSON", "/admin/v1/compliance/ropa-export", "json", "ropa.json"),
      downloadBtn("Unduh CSV", "/admin/v1/compliance/ropa-export", "csv", "ropa.csv"),
    ]),
  ]), preview);
  try {
    const bundle = await api("/admin/v1/compliance/dpia-export", {
      method: "POST", body: JSON.stringify({ format: "json" }),
    });
    clear(preview);
    preview.append(el("h2", { text: "Pratinjau ringkas" }));
    const summary = bundle.audit_summary || bundle.summary || {};
    const entries = Object.entries(summary);
    if (!entries.length && !bundle.tenant) {
      preview.append(emptyState("Pratinjau kosong",
        "Belum ada ringkasan audit. Unduhan tetap dapat dibuat dan akan menjelaskan keadaan kosong apa adanya."));
      return;
    }
    const dl = el("dl", { class: "kv" });
    if (bundle.tenant?.name) dl.append(el("dt", { text: "Tenant" }), el("dd", { text: bundle.tenant.name }));
    for (const [k, v] of entries) {
      dl.append(el("dt", { text: `Audit: ${k}` }), el("dd", { class: "num", text: fmtNum(v) }));
    }
    if (Array.isArray(bundle.policies)) {
      dl.append(el("dt", { text: "Versi policy" }), el("dd", { class: "num", text: fmtNum(bundle.policies.length) }));
    }
    if (Array.isArray(bundle.upstream_transfers)) {
      dl.append(el("dt", { text: "Transfer upstream" }), el("dd", { class: "num", text: fmtNum(bundle.upstream_transfers.length) }));
    }
    preview.append(dl);
  } catch (err) {
    clear(preview);
    preview.append(el("h2", { text: "Pratinjau ringkas" }),
      alertBox("danger", "Pratinjau gagal dimuat", err.message));
  }
}
