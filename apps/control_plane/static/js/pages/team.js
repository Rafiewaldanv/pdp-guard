import { api, logout } from "../api.js";
import { clear, el, fmtDate } from "../dom.js";
import { icon } from "../icons.js";
import { canUsers, state } from "../state.js";
import {
  alertBox, badge, closeModal, dataTable, emptyState, errorState, field,
  loading, openModal, pageHead, selectInput, textInput, toast,
} from "../components/ui.js";
import { mfaBadge } from "./auth.js";

const ROLE_LABEL = {
  owner: "Owner", admin: "Admin", auditor_ppdp: "Auditor PPDP", developer: "Developer",
};
export async function renderTeam(root) {
  clear(root);
  root.append(pageHead("Tim dan RBAC",
    "Anggota tenant dan perannya. Owner, admin, dan auditor PPDP wajib MFA. Auditor bersifat baca saja untuk kunci dan policy.",
    [canUsers()
      ? el("button", { class: "btn", onclick: () => openCreate(root) }, [icon("plus", 16), "Tambah anggota"])
      : null]));
  const slot = el("div", {}, [loading()]);
  root.append(slot);
  try {
    const data = await api("/admin/v1/users");
    const users = data.users || [];
    clear(slot);
    if (!users.length) {
      slot.append(el("section", { class: "card" }, [emptyState("Belum ada anggota",
        "Tambahkan anggota tim dengan role paling sempit yang cukup untuk tugasnya.")])); 
      return;
    }
    slot.append(dataTable(
      [{ label: "Email" }, { label: "Role" }, { label: "MFA" }, { label: "Bergabung" }],
      users.map((u) => [
        u.email,
        badge(ROLE_LABEL[u.role] || u.role, u.role === "auditor_ppdp" ? "info" : ""),
        u.mfa_enabled ? badge("Aktif", "ok") : badge("Belum aktif", "warn"),
        fmtDate(u.created_at),
      ])));
  } catch (err) {
    if (err.status === 403) {
      clear(slot);
      slot.append(alertBox("warn", "Tidak ada akses daftar tim",
        `Role ${state.me?.role} tidak diizinkan melihat daftar anggota menurut RBAC backend.`));
    } else errorState(slot, err, () => renderTeam(root));
  }
}
function openCreate(root) {
  const email = textInput("user-email", { type: "email", placeholder: "nama@perusahaan.id", required: true });
  const password = textInput("user-password", { type: "password", autocomplete: "new-password", required: true, minlength: "12" });
  const role = selectInput("user-role", [
    ["developer", "Developer"], ["auditor_ppdp", "Auditor PPDP"],
    ["admin", "Admin"], ["owner", "Owner"],
  ], "developer");
  const slot = el("div", { "aria-live": "polite" });
  const submit = el("button", { class: "btn", type: "submit", text: "Tambah anggota" });
  const form = el("form", { novalidate: true }, [
    slot,
    field("Email", email),
    field("Kata sandi awal", password, "Minimal 12 karakter. Sampaikan lewat kanal aman, minta diganti setelah masuk."),
    field("Role", role, "Owner, admin, dan auditor PPDP wajib mengaktifkan MFA sebelum memakai endpoint sensitif."),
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
      closeModal(); toast("Anggota ditambahkan."); renderTeam(root);
    } catch (err) {
      slot.append(alertBox("danger", "Gagal menambah anggota", err.message));
      submit.disabled = false;
    }
  });
  openModal({ title: "Tambah anggota tim", body: form });
}
export async function renderAccount(root, navigate) {
  clear(root);
  root.append(pageHead("Akun dan Keamanan", "Identitas sesi, status MFA, dan keluar dari Control Plane."));
  const slot = el("div", {}, [loading()]);
  root.append(slot);
  try {
    const me = await api("/admin/v1/auth/me");
    state.me = me;
    clear(slot);
    const dl = el("dl", { class: "kv" }, [
      el("dt", { text: "User ID" }), el("dd", { class: "mono", text: me.user_id }),
      el("dt", { text: "Tenant ID" }), el("dd", { class: "mono", text: me.tenant_id }),
      el("dt", { text: "Role" }), el("dd", {}, [badge(ROLE_LABEL[me.role] || me.role)]),
      el("dt", { text: "MFA" }), el("dd", {}, [mfaBadge(me)]),
    ]);
    const logoutBtn = el("button", { class: "btn danger", onclick: async () => {
      logoutBtn.disabled = true;
      await logout();
      toast("Anda sudah keluar. Refresh token dicabut di server.");
      navigate("#/login");
    } }, [icon("logout", 16), "Keluar"]);
    slot.append(el("section", { class: "card" }, [el("h2", { text: "Profil sesi" }), dl]));
    if (!me.mfa_enabled) {
      slot.append(el("section", { class: "card" }, [
        el("h2", { text: "MFA belum aktif" }),
        el("p", { class: "muted", text: "Aktifkan MFA untuk membuka endpoint sensitif dan melindungi akun privileged." }),
        el("a", { class: "btn", href: "#/mfa-setup", text: "Aktifkan MFA" }),
      ]));
    }
    slot.append(el("section", { class: "card" }, [
      el("h2", { text: "Sesi" }),
      el("p", { class: "muted", text: "Access token hanya hidup di memori tab ini. Refresh token berotasi setiap dipakai dan dicabut saat keluar." }),
      logoutBtn,
    ]));
  } catch (err) { errorState(slot, err, () => renderAccount(root, navigate)); }
}
