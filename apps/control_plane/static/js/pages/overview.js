import { api } from "../api.js";
import { clear, el, fmtNum } from "../dom.js";
import { canAudit, canWriteKeys } from "../state.js";
import { entityName, foundCount, outcomeOf } from "../labels.js";
import { emptyState, errorState, loading, pageHead } from "../components/ui.js";
import { remaining } from "./incidents.js";

function svgEl(tag, attrs, children = []) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  node.append(...children);
  return node;
}
// Diagram arus: tebal pita sebanding dengan jumlah permintaan. Yang ditolak berhenti di gerbang.
function flow(events) {
  const n = { samar: 0, utuh: 0, amati: 0, tolak: 0, gagal: 0 };
  for (const ev of events) n[outcomeOf(ev)] += 1;
  const total = events.length;
  const rows = [
    ["samar", "Data ditutup, lalu dikirim", "p-stabilo", "p-sensor"],
    ["amati", "Diamati, dikirim apa adanya", "p-stabilo", "p-stabilo"],
    ["utuh", "Tanpa data pribadi", "p-polos", "p-polos"],
    ["tolak", "Ditolak di gerbang", "p-tolak", null],
    ["gagal", "Penyedia AI gagal", "p-polos", "p-polos"],
  ].filter(([k]) => n[k] || k === "samar" || k === "tolak");
  const H = 300; const gap = 200 / rows.length; const thick = (k) => (n[k] ? Math.max(4, (n[k] / total) * (H - gap * (rows.length - 1) - 20)) : 0);
  const sum = rows.reduce((a, [k]) => a + thick(k), 0);
  let y0 = (H - sum) / 2; let y1 = (H - sum - gap * (rows.length - 1)) / 2;
  const before = []; const after = []; const labels = [];
  for (const [k, text, a, b] of rows) {
    const t = thick(k); const mid = (y0 + y1) / 2;
    const band = (x0, p, x1, q) => { const c = (x0 + x1) / 2; return `M${x0} ${p}C${c} ${p} ${c} ${q} ${x1} ${q}V${q + t}C${c} ${q + t} ${c} ${p + t} ${x0} ${p + t}Z`; };
    if (t) {
      before.push(svgEl("path", { d: band(0, y0, 500, mid), class: a }));
      if (b) after.push(svgEl("path", { d: band(500, mid, 1000, y1), class: b }));
    }
    const li = el("li", {}, [el("strong", { class: "angka", text: fmtNum(n[k]) }), el("span", { class: "small", text })]);
    li.style.top = `${((y1 + t / 2) / H) * 100}%`;
    labels.push(li);
    y0 += t; y1 += t + gap;
  }
  return el("section", { class: "card arus" }, [
    el("div", { class: "arus-kepala" }, [
      el("h2", { text: "Perjalanan permintaan ke AI" }),
      total === 200 ? el("p", { class: "small muted", text: "200 permintaan terakhir" }) : null,
    ]),
    el("div", { class: "arus-isi" }, [
      el("p", { class: "arus-masuk" }, [el("strong", { class: "angka", text: fmtNum(total) }), el("span", { class: "small", text: "Masuk dari aplikasi Anda" })]),
      el("div", { class: "arus-tengah" }, [
        svgEl("svg", { viewBox: `0 0 1000 ${H}`, preserveAspectRatio: "none", "aria-hidden": "true" },
          [svgEl("g", { class: "arus-masuk-g" }, before), svgEl("g", { class: "arus-keluar-g" }, after)]),
        el("div", { class: "gerbang", "aria-hidden": "true" }, [el("span", { text: "PDP-Guard" })]),
      ]),
      el("ul", { class: "arus-keluar" }, labels),
    ]),
  ]);
}
function findings(events) {
  const sums = {}; const blocked = new Set();
  for (const ev of events) for (const [k, v] of Object.entries(ev.entity_counts_json || {})) {
    sums[k] = (sums[k] || 0) + Number(v || 0);
  }
  for (const ev of events) if (ev.action === "blocked" && Object.keys(ev.entity_counts_json || {}).length === 1) blocked.add(Object.keys(ev.entity_counts_json)[0]);
  const rows = Object.entries(sums).filter(([, v]) => v).sort((a, b) => b[1] - a[1]);
  const max = rows[0]?.[1] || 1;
  return el("section", { class: "card" }, [
    el("h2", { text: `${fmtNum(events.reduce((a, ev) => a + foundCount(ev), 0))} data pribadi tertangkap` }),
    rows.length ? el("ul", { class: "temuan" }, rows.map(([k, v]) => {
      const bar = el("div", { class: `bilah${blocked.has(k) ? " tolak" : ""}` });
      bar.style.width = `${Math.max(2, (v / max) * 100)}%`;
      return el("li", {}, [el("span", { text: entityName(k) }), el("div", {}, [bar]), el("span", { class: "num", text: fmtNum(v) })]);
    })) : el("p", { class: "muted", text: "Belum ada data pribadi dalam permintaan yang tercatat." }),
    blocked.size ? el("p", { class: "small muted", text: "Merah: permintaan ditolak" }) : null,
  ]);
}
function firstSteps(keys, policies) {
  const step = (done, title, body, href, label) => el("li", { class: done ? "beres" : "" }, [
    el("div", {}, [el("h3", { text: done ? `${title} (selesai)` : title }), el("p", { class: "muted", text: body })]),
    done || !href ? null : el("a", { class: "btn secondary", href, text: label }),
  ]);
  return el("section", { class: "card" }, [
    el("h2", { text: "Belum ada permintaan yang lewat" }),
    el("ol", { class: "mulai" }, [
      step(keys > 0, "Buat kunci API", "Kunci ini dipasang di aplikasi Anda sebagai pengganti kunci penyedia AI.", canWriteKeys() ? "#/api-keys" : null, "Buat kunci"),
      step(policies > 0, "Pilih data yang ditutup", "Tanpa kebijakan sendiri, gerbang memakai aturan bawaan operator.", "#/policies", "Atur kebijakan"),
      step(false, "Arahkan aplikasi ke gerbang", `Ganti base_url di aplikasi Anda menjadi ${location.origin}/v1`),
    ]),
  ]);
}
export async function renderOverview(root) {
  clear(root);
  root.append(pageHead("Ringkasan"));
  const slot = el("div", { class: "stack" }, [loading()]);
  root.append(slot);
  try {
    const failed = [];
    const get = (name, path) => api(path).catch(() => { failed.push(name); return null; });
    const [keyData, upData, polData, audit, incData] = await Promise.all([
      get("kunci API", "/admin/v1/api-keys"), get("penyedia AI", "/admin/v1/upstream-configs"), get("kebijakan", "/admin/v1/policies"),
      canAudit() ? get("jejak audit", "/admin/v1/audit/events?limit=200") : null,
      canAudit() ? get("insiden", "/admin/v1/incidents") : null,
    ]);
    if (failed.length === (canAudit() ? 5 : 3)) throw new Error("Server tidak menjawab. Coba lagi sebentar.");
    const events = audit?.events || [];
    const keys = (keyData?.api_keys || []).filter((k) => !k.revoked_at).length;
    const ups = upData?.upstream_configs || [];
    const policies = polData?.policies || [];
    const active = policies.find((p) => p.status === "active");
    const open = (incData?.incidents || []).filter((i) => i.status === "open")
      .sort((a, b) => new Date(a.deadline_at) - new Date(b.deadline_at));
    const row = (label, value, href) => el("li", {}, [el("a", { href, text: label }), el("strong", { text: value })]);
    const na = "Gagal dimuat";
    const stateCard = el("section", { class: "card" }, [
      el("h2", { text: "Keadaan sekarang" }),
      el("ul", { class: "keadaan" }, [
        row("Kebijakan aktif", polData ? (active ? `${active.policy_key} v${active.version}` : "Bawaan operator") : na, "#/policies"),
        row("Kunci API aktif", keyData ? fmtNum(keys) : na, "#/api-keys"),
        row("Penyedia AI terverifikasi ZDR", upData ? (ups.length ? `${ups.filter((u) => u.zdr_verified).length} dari ${ups.length}` : "Bawaan operator") : na, "#/upstreams"),
        canAudit() ? row("Insiden terbuka", incData ? fmtNum(open.length) : na, "#/incidents") : null,
        open.length ? row("Tenggat lapor terdekat", remaining(open[0]).text, "#/incidents") : null,
      ]),
    ]);
    clear(slot);
    if (!canAudit()) {
      slot.append(stateCard, el("section", { class: "card" }, [emptyState("Jejak audit tidak terbuka untuk peran Anda",
        "Pemilik, admin, dan auditor PPDP dapat melihat arus permintaan.")]));
      return;
    }
    if (!audit) { errorState(slot, new Error("Jejak audit tidak terbaca."), () => renderOverview(root)); slot.append(stateCard); return; }
    if (!events.length) { slot.append(firstSteps(keys, policies.length), stateCard); return; }
    slot.append(flow(events), el("div", { class: "dua" }, [findings(events), stateCard]));
  } catch (err) { errorState(slot, err, () => renderOverview(root)); }
}
