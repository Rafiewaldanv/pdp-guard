import { api } from "../api.js";
import { clear, el, fmtNum } from "../dom.js";
import { alertBox } from "./ui.js";

// Rantai catatan terbaru, urut dari yang lebih lama. Hasil periksa berlaku untuk seluruh rantai.
export function chainCheck(events) {
  const list = el("ol", { class: "rantai", "aria-label": "Sidik catatan terbaru" }, events.slice(0, 6).reverse().map((ev) =>
    el("li", {}, [
      el("small", { text: new Date(ev.occurred_at).toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit", second: "2-digit" }) }),
      (ev.record_hash || "").slice(0, 8),
    ])));
  const slot = el("div", { "aria-live": "polite" });
  const btn = el("button", { class: "btn secondary", text: "Periksa keutuhan" });
  btn.addEventListener("click", async () => {
    btn.disabled = true; clear(slot); list.classList.remove("sah", "rusak");
    try {
      const r = await api("/admin/v1/audit/verify-chain", { method: "POST", body: JSON.stringify({}) });
      list.classList.add(r.valid ? "sah" : "rusak");
      slot.append(r.valid
        ? alertBox("ok", `${fmtNum(r.records_checked)} catatan utuh`, "Tidak ada yang diubah sejak ditulis.")
        : alertBox("danger", "Ada catatan yang berubah", "Catat sebagai insiden, dan jangan ubah data audit."));
    } catch (err) { slot.append(alertBox("danger", "Pemeriksaan gagal", err.message)); }
    finally { btn.disabled = false; }
  });
  return [events.length ? list : null, slot, btn].filter(Boolean);
}
