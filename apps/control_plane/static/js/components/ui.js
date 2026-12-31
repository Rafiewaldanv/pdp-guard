import { clear, el } from "../dom.js";
import { icon } from "../icons.js";

export function badge(text, kind = "") {
  return el("span", { class: `badge ${kind}`.trim(), text });
}
export function alertBox(kind, title, body) {
  return el("div", { class: `alert ${kind}`.trim(), role: kind === "danger" ? "alert" : "status" }, [
    icon(kind === "ok" ? "check" : "alert", 20),
    el("div", {}, [el("strong", { text: title }), body ? el("p", { text: body }) : null]),
  ]);
}
export function field(label, input, hint) {
  const id = input.id;
  return el("div", { class: "field" }, [
    el("label", { for: id, text: label }), input,
    hint ? el("p", { class: "hint", text: hint }) : null,
  ]);
}
export function textInput(id, attrs = {}) {
  return el("input", { id, class: "input", ...attrs });
}
export function selectInput(id, options, value) {
  const sel = el("select", { id, class: "input" },
    options.map(([v, label]) => el("option", { value: v, text: label })));
  if (value !== undefined) sel.value = value;
  return sel;
}
// Pilihan bersegmen. options: [nilai, label, jumlah?]. Memanggil onPick(nilai).
export function segmented(label, options, value, onPick) {
  const buttons = options.map(([v, text, count]) => el("button", {
    type: "button", "aria-pressed": String(v === value),
    onclick: () => {
      options.forEach(([o], i) => buttons[i].setAttribute("aria-pressed", String(o === v)));
      onPick(v);
    },
  }, [text, count === undefined ? null : el("span", { class: "num", text: count })]));
  return el("div", { class: "ruas", role: "group", "aria-label": label }, buttons);
}
export function brand() {
  return el("div", { class: "brand-name" }, [
    el("span", { class: "brand-mark", "aria-hidden": "true" }, [el("i"), el("i"), el("i")]), "PDP-Guard",
  ]);
}
export function emptyState(title, body, action) {
  return el("div", { class: "empty" }, [
    el("h3", { text: title }), el("p", { text: body }), action || null,
  ]);
}
export function loading() {
  return el("div", { class: "loading", role: "status" }, [
    el("span", { class: "sr", text: "Memuat data" }), el("i"), el("i"), el("i"),
  ]);
}
export function dataTable(headers, rows) {
  const thead = el("thead", {}, [el("tr", {}, headers.map((h) =>
    el("th", { class: h.num ? "num" : "", scope: "col", text: h.label })))]);
  const tbody = el("tbody", {}, rows.map((cells) =>
    el("tr", {}, cells.map((cell, i) =>
      el("td", { class: headers[i]?.num ? "num" : "", "data-label": headers[i]?.label },
        [cell?.nodeType ? cell : String(cell ?? "-")])))));
  return el("div", { class: "table-wrap" }, [el("table", {}, [thead, tbody])]);
}
let modalCleanup = null;
export function openModal({ title, body, actions = [], wide = false }) {
  closeModal();
  const previouslyFocused = document.activeElement;
  const closeBtn = el("button", { class: "icon-btn", "aria-label": "Tutup dialog", onclick: () => closeModal() }, [icon("close")]);
  const modal = el("div", { class: `modal${wide ? " wide" : ""}`, role: "dialog", "aria-modal": "true", "aria-label": title }, [
    el("div", { class: "modal-head" }, [el("h2", { class: "grow", text: title }), closeBtn]),
    body,
    actions.length ? el("div", { class: "modal-actions" }, actions) : null,
  ]);
  const backdrop = el("div", { class: "modal-backdrop" }, [modal]);
  backdrop.addEventListener("mousedown", (e) => { if (e.target === backdrop) closeModal(); });
  function onKey(e) {
    if (e.key === "Escape") closeModal();
    if (e.key === "Tab") {
      const focusables = modal.querySelectorAll("button,input,select,textarea,a[href]");
      if (!focusables.length) return;
      const first = focusables[0]; const last = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  }
  document.addEventListener("keydown", onKey);
  modalCleanup = () => {
    document.removeEventListener("keydown", onKey);
    backdrop.remove();
    if (previouslyFocused?.focus) previouslyFocused.focus();
  };
  document.body.append(backdrop);
  const firstInput = modal.querySelector("input,select,textarea") || closeBtn;
  firstInput.focus();
  return modal;
}
export function closeModal() { if (modalCleanup) { const fn = modalCleanup; modalCleanup = null; fn(); } }
export function confirmDialog({ title, body, confirmLabel, danger = false, onConfirm }) {
  const cancel = el("button", { class: "btn secondary", text: "Batal", onclick: () => closeModal() });
  const confirm = el("button", {
    class: `btn${danger ? " danger" : ""}`, text: confirmLabel,
    onclick: async () => {
      confirm.disabled = true;
      try { await onConfirm(); closeModal(); }
      catch (err) { confirm.disabled = false; toast(err.message, "danger"); }
    },
  });
  openModal({ title, body: el("p", { text: body }), actions: [cancel, confirm] });
}
export function toast(message, kind = "") {
  let stack = document.querySelector(".toast-stack");
  if (!stack) { stack = el("div", { class: "toast-stack", "aria-live": "polite" }); document.body.append(stack); }
  const node = el("div", { class: `toast ${kind}`.trim(), role: "status", text: message });
  stack.append(node);
  setTimeout(() => node.remove(), 6000);
}
export async function copyText(text, label = "Tersalin") {
  try { await navigator.clipboard.writeText(text); toast(label); }
  catch { toast("Gagal menyalin. Salin manual dari kotak teks.", "danger"); }
}
export function pageHead(title, desc, actions = []) {
  return el("div", { class: "page-head" }, [
    el("div", { class: "grow" }, [el("h1", { text: title }), desc ? el("p", { text: desc }) : null]),
    ...actions,
  ]);
}
export function errorState(container, err, retry) {
  clear(container);
  container.append(alertBox("danger", "Data gagal dimuat", err.message));
  if (retry) container.append(el("button", { class: "btn secondary", text: "Coba lagi", onclick: retry }));
}
