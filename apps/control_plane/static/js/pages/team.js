import { api } from "../api.js";
import { clear, el, fmtDate } from "../dom.js";
import { icon } from "../icons.js";
import { canUsers, state } from "../state.js";
import {
  alertBox, badge, closeModal, dataTable, emptyState, errorState, field,
  loading, openModal, pageHead, selectInput, textInput, toast,
} from "../components/ui.js";
import { mfaBadge } from "./auth.js";
import { ROLES, roleName } from "../labels.js";

export async function renderTeam(root) {
  clear(root);
  root.append(pageHead("Anggota tim",
    "",
    [canUsers()
      ? el("button", { class: "btn", onclick: () => openCreate(root) }, [icon("plus", 18), "Tambah anggota"])
      : null]));
  const slot = el("div", {}, [loading()]);
  root.append(slot);
  try {
    const data = await api("/admin/v1/users");
    const users = data.users || [];
    clear(slot);
    if (!users.length) {
      slot.append(el("section", { class: "card" }, [emptyState("Belum ada anggota",
        "Tambahkan orang pertama yang ikut mengelola.")])); 
      return;
    }
    slot.append(dataTable(
      [{ label: "Email" }, { label: "Peran" }, { label: "MFA" }, { label: "Bergabung" }],
      users.map((u) => [
        u.email,
        badge(roleName(u.role), u.role === "auditor_ppdp" ? "info" : ""),
        u.mfa_enabled ? badge("Aktif", "ok") : badge("Belum aktif", "warn"),
        fmtDate(u.created_at),
      ])));
  } catch (err) {
    if (err.status === 403) {
      clear(slot);
      slot.append(alertBox("warn", "Daftar anggota tidak terbuka untuk peran Anda",
        "Pemilik, admin, dan auditor PPDP dapat melihatnya."));
    } else errorState(slot, err, () => renderTeam(root));
  }
}
function openCreate(root) {
  const email = textInput("user-email", { type: "email", placeholder: "nama@perusahaan.id", required: true });
  const password = textInput("user-password", { type: "password", autocomplete: "new-password", required: true, minlength: "12" });
  const role = selectInput("user-role", Object.entries(ROLES).reverse(), "developer");
  const slot = el("div", { "aria-live": "polite" });
  const submit = el("button", { class: "btn", type: "submit", text: "Tambah anggota" });
  const form = el("form", { novalidate: true }, [
    slot,
    field("Email", email),
    field("Kata sandi awal", password, "Minimal 12 karakter. Sampaikan lewat jalur yang aman."),
    field("Peran", role, "Auditor PPDP hanya bisa melihat kunci dan kebijakan. Pengembang tidak melihat jejak audit."),
    el("div", { class: "modal-actions" }, [
      el("button", { class: "btn secondary", type: "button", text: "Batal", onclick: () => closeModal() }),
      submit,
    ]),
  ]);
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); clear(slot);
    if (password.value.length < 12) {
      slot.append(alertBox("danger", "Kata sandi terlalu pendek", "Minimal 12 karakter."));
      return;
    }
    submit.disabled = true;
    try {
      await api("/admin/v1/users", {
        method: "POST",
        body: JSON.stringify({ email: email.value.trim(), password: password.value, role: role.value }),
      });
      closeModal(); toast("Anggota ditambahkan"); renderTeam(root);
    } catch (err) {
      slot.append(alertBox("danger", "Anggota belum ditambahkan", err.message));
      submit.disabled = false;
    }
  });
  openModal({ title: "Tambah anggota tim", body: form });
}
export async function renderAccount(root, navigate) {
  clear(root);
  root.append(pageHead("Akun saya"));
  const slot = el("div", {}, [loading()]);
  root.append(slot);
  try {
    const me = await api("/admin/v1/auth/me");
    state.me = me;
    clear(slot);
    const dl = el("dl", { class: "kv" }, [
      el("dt", { text: "ID pengguna" }), el("dd", { class: "mono", text: me.user_id }),
      el("dt", { text: "ID organisasi" }), el("dd", { class: "mono", text: me.tenant_id }),
      el("dt", { text: "Peran" }), el("dd", {}, [badge(roleName(me.role))]),
      el("dt", { text: "MFA" }), el("dd", {}, [mfaBadge(me)]),
    ]);
    slot.append(el("section", { class: "card" }, [el("h2", { text: "Identitas" }), dl]));
    if (!me.mfa_enabled) {
      slot.append(el("section", { class: "card" }, [
        el("h2", { text: "MFA belum aktif" }),
        el("p", { class: "muted", text: "Kode masuk kedua melindungi akun bila kata sandinya bocor." }),
        el("a", { class: "btn", href: "#/mfa-setup", text: "Aktifkan MFA" }),
      ]));
    }
  } catch (err) { errorState(slot, err, () => renderAccount(root, navigate)); }
}
