import { api } from "../api.js";
import { clear, el } from "../dom.js";
import { icon } from "../icons.js";
import { qrSvg } from "../qr.js";
import { PRIVILEGED, setSession, state } from "../state.js";
import { alertBox, badge, copyText, field, textInput, toast } from "../components/ui.js";

function authShell(title, subtitle, body, foot) {
  return el("div", { class: "auth-wrap" }, [
    el("main", { class: "auth-card", id: "main" }, [
      el("div", { class: "brand-name" }, [
        el("span", { class: "brand-mark" }, [icon("shield", 16)]), "PDP-Guard",
      ]),
      el("h1", { text: title }),
      el("p", { class: "muted", text: subtitle }),
      body,
      el("p", { class: "auth-foot", text: foot ||
        "Technical control dan audit readiness untuk UU PDP. Bukan jaminan bebas denda." }),
    ]),
  ]);
}
function errorSlot() { return el("div", { "aria-live": "polite" }); }
function showError(slot, err) {
  clear(slot);
  slot.append(alertBox("danger", "Tidak berhasil", err.message));
}
async function afterAuth(navigate) {
  state.me = await api("/admin/v1/auth/me");
  if (PRIVILEGED.includes(state.me.role) && !state.me.mfa_enabled) {
    navigate("#/mfa-setup");
  } else navigate("#/overview");
}
export function renderLogin(root, navigate) {
  const slot = errorSlot();
  const email = textInput("login-email", { type: "email", autocomplete: "username", placeholder: "nama@perusahaan.id", required: true });
  const password = textInput("login-password", { type: "password", autocomplete: "current-password", required: true });
  const otp = textInput("login-otp", { class: "input otp-input", inputmode: "numeric", autocomplete: "one-time-code", maxlength: "6", placeholder: "000000" });
  const otpField = field("Kode MFA 6 digit", otp, "Buka aplikasi authenticator Anda, lalu masukkan kode yang berlaku.");
  otpField.classList.add("hidden");
  const submit = el("button", { class: "btn", type: "submit", text: "Masuk" });
  const form = el("form", { novalidate: true }, [
    slot, field("Email", email), field("Kata sandi", password), otpField, submit,
    el("p", { class: "small muted" }, [
      "Belum punya tenant? ", el("a", { href: "#/register", text: "Daftar tenant baru" }),
    ]),
  ]);
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); clear(slot); submit.disabled = true;
    try {
      const tokens = await api("/admin/v1/auth/login", {
        method: "POST", anonymous: true,
        body: JSON.stringify({ email: email.value.trim(), password: password.value, totp_code: otp.value.trim() || null }),
      });
      setSession(tokens);
      await afterAuth(navigate);
    } catch (err) {
      if (err.code === "mfa_invalid" && otpField.classList.contains("hidden")) {
        otpField.classList.remove("hidden");
        clear(slot);
        slot.append(alertBox("warn", "Verifikasi MFA diperlukan",
          "Akun ini memakai MFA. Masukkan kode 6 digit dari authenticator, lalu tekan Masuk lagi."));
        otp.focus();
      } else showError(slot, err);
    } finally { submit.disabled = false; }
  });
  clear(root);
  root.append(authShell("Masuk ke Control Plane",
    "Kelola API key, policy, audit, dan bukti kepatuhan tenant Anda.", form));
  email.focus();
}
export function renderRegister(root, navigate) {
  const slot = errorSlot();
  const tenant = textInput("reg-tenant", { placeholder: "PT Contoh Indonesia", required: true, maxlength: "256" });
  const email = textInput("reg-email", { type: "email", autocomplete: "username", placeholder: "nama@perusahaan.id", required: true });
  const password = textInput("reg-password", { type: "password", autocomplete: "new-password", required: true, minlength: "12" });
  const submit = el("button", { class: "btn", type: "submit", text: "Buat tenant" });
  const form = el("form", { novalidate: true }, [
    slot, field("Nama tenant", tenant), field("Email owner", email),
    field("Kata sandi", password, "Minimal 12 karakter. Gunakan frasa sandi panjang yang unik."),
    submit,
    el("p", { class: "small muted" }, ["Sudah punya akun? ", el("a", { href: "#/login", text: "Masuk" })]),
  ]);
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); clear(slot);
    if (password.value.length < 12) {
      showError(slot, new Error("Kata sandi minimal 12 karakter."));
      password.setAttribute("aria-invalid", "true"); password.focus(); return;
    }
    submit.disabled = true;
    try {
      const tokens = await api("/admin/v1/auth/register", {
        method: "POST", anonymous: true,
        body: JSON.stringify({ tenant_name: tenant.value.trim(), email: email.value.trim(), password: password.value }),
      });
      setSession(tokens);
      toast("Tenant dibuat. Langkah berikutnya: aktifkan MFA.");
      await afterAuth(navigate);
    } catch (err) {
      if (err.code === "registration_disabled") {
        showError(slot, new Error("Registrasi tenant baru dimatikan operator. Minta undangan dari admin tenant Anda, atau masuk bila sudah punya akun."));
      } else showError(slot, err);
    } finally { submit.disabled = false; }
  });
  clear(root);
  root.append(authShell("Daftar tenant baru",
    "Akun pertama menjadi owner. MFA wajib diaktifkan setelah pendaftaran.", form));
  tenant.focus();
}
export function renderMfaSetup(root, navigate) {
  const slot = errorSlot();
  const body = el("div", {}, [
    alertBox("warn", "MFA belum aktif",
      "Role owner, admin, dan auditor PPDP wajib MFA. Endpoint sensitif mengembalikan 403 mfa_required sebelum langkah ini selesai."),
    slot,
  ]);
  const startBtn = el("button", { class: "btn", text: "Mulai setup MFA" });
  body.append(startBtn);
  startBtn.addEventListener("click", async () => {
    startBtn.disabled = true; clear(slot);
    try {
      const data = await api("/admin/v1/auth/mfa/setup", { method: "POST", body: JSON.stringify({}) });
      const code = textInput("mfa-verify-code", { class: "input otp-input", inputmode: "numeric", autocomplete: "one-time-code", maxlength: "6", placeholder: "000000" });
      const verifyBtn = el("button", { class: "btn", type: "submit", text: "Verifikasi dan aktifkan" });
      const form = el("form", { novalidate: true }, [
        el("p", { text: "1. Pindai QR ini dengan aplikasi authenticator. QR dibuat lokal di browser Anda." }),
        el("div", { class: "qr-box" }, [qrSvg(data.otpauth_uri)]),
        el("p", { text: "2. Atau masukkan kode secret manual ini:" }),
        el("div", { class: "secret-box mono", text: data.secret }),
        el("button", { class: "btn secondary", type: "button", onclick: () => copyText(data.secret, "Secret MFA tersalin.") },
          [icon("copy", 16), "Salin secret"]),
        el("p", { text: "3. Masukkan kode 6 digit dari authenticator untuk membuktikan setup berhasil." }),
        field("Kode verifikasi MFA", code), verifyBtn,
      ]);
      form.addEventListener("submit", async (e) => {
        e.preventDefault(); clear(slot); verifyBtn.disabled = true;
        try {
          const tokens = await api("/admin/v1/auth/mfa/verify", {
            method: "POST", body: JSON.stringify({ code: code.value.trim() }),
          });
          setSession(tokens);
          state.me = await api("/admin/v1/auth/me");
          toast("MFA aktif. Selamat datang di Control Plane.");
          navigate("#/overview");
        } catch (err) { showError(slot, err); } finally { verifyBtn.disabled = false; }
      });
      startBtn.replaceWith(form);
      code.focus();
    } catch (err) { showError(slot, err); startBtn.disabled = false; }
  });
  clear(root);
  root.append(authShell("Aktifkan MFA",
    "Lindungi akun privileged dengan kode sekali pakai berbasis waktu (TOTP).", body));
}
export function mfaBadge(me) {
  return me?.mfa_enabled ? badge("MFA aktif", "ok") : badge("MFA belum aktif", "warn");
}
