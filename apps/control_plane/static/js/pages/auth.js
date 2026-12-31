import { api } from "../api.js";
import { clear, el } from "../dom.js";
import { icon } from "../icons.js";
import { qrSvg } from "../qr.js";
import { PRIVILEGED, setSession, state } from "../state.js";
import { alertBox, badge, brand, copyText, field, segmented, textInput, toast } from "../components/ui.js";

// Contoh sintetis. Label samaran sama dengan keluaran gateway (packages/domain/entities.py).
function peraga() {
  const kertas = el("div", { class: "kertas" });
  const data = (asli, label) => el("span", { class: "data" }, [el("span", { text: asli }), el("b", { text: label })]);
  kertas.append(el("span", { class: "dari", text: "Pesan dari staf layanan pelanggan" }),
    "Buatkan balasan untuk nasabah dengan NIK ", data("3374015507880003", "[NIK_1]"),
    ". Nomor HP-nya ", data("081298765432", "[TELEPON_1]"), ", emailnya ", data("rina@contoh.id", "[EMAIL_1]"),
    ". Pengajuannya tertunda karena slip gaji belum lengkap.");
  const tampil = (tutup) => {
    kertas.classList.toggle("tertutup", tutup);
    for (const d of kertas.querySelectorAll(".data")) {
      d.firstChild.setAttribute("aria-hidden", String(tutup)); d.lastChild.setAttribute("aria-hidden", String(!tutup));
    }
  };
  tampil(false);
  const pilih = segmented("Bandingkan isi pesan", [["staf", "Yang diketik staf"], ["ai", "Yang diterima AI"]], "staf",
    (v) => { clearTimeout(timer); tampil(v === "ai"); });
  const timer = setTimeout(() => pilih.lastChild.click(), 1400);
  return el("section", { class: "peraga", "aria-label": "Cara kerja PDP-Guard" }, [
    el("h2", { text: "Data pribadi ditutup sebelum sampai ke AI" }), pilih, kertas,
    el("p", { class: "small", text: "Contoh sintetis, bukan data orang sungguhan" }),
  ]);
}
function authShell(title, subtitle, body) {
  return el("div", { class: "auth-wrap" }, [
    el("main", { class: "auth-card", id: "main" }, [
      brand(),
      el("div", { class: "auth-body" }, [el("h1", { text: title }), el("p", { class: "muted", text: subtitle }), body]),
      el("p", { class: "auth-foot", text: "Alat kendali teknis untuk mendukung kepatuhan UU PDP, bukan jaminan bebas denda." }),
    ]),
    peraga(),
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
  const otpField = field("Kode 6 digit", otp, "Lihat di aplikasi authenticator di HP Anda.");
  otpField.classList.add("hidden");
  const submit = el("button", { class: "btn", type: "submit", text: "Masuk" });
  const form = el("form", { novalidate: true }, [
    slot, field("Email", email), field("Kata sandi", password), otpField, submit,
    el("p", { class: "small muted" }, [
      "Organisasi Anda belum terdaftar? ", el("a", { href: "#/register", text: "Daftarkan" }),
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
        slot.append(alertBox("warn", "Satu langkah lagi",
          "Masukkan kode 6 digit dari aplikasi authenticator, lalu tekan Masuk."));
        otp.focus();
      } else showError(slot, err);
    } finally { submit.disabled = false; }
  });
  clear(root);
  root.append(authShell("Masuk",
    "Atur apa yang boleh dikirim ke AI, dan simpan buktinya.", form));
  email.focus();
}
export function renderRegister(root, navigate) {
  const slot = errorSlot();
  const tenant = textInput("reg-tenant", { placeholder: "PT Contoh Indonesia", required: true, maxlength: "256" });
  const email = textInput("reg-email", { type: "email", autocomplete: "username", placeholder: "nama@perusahaan.id", required: true });
  const password = textInput("reg-password", { type: "password", autocomplete: "new-password", required: true, minlength: "12" });
  const submit = el("button", { class: "btn", type: "submit", text: "Daftarkan organisasi" });
  const form = el("form", { novalidate: true }, [
    slot, field("Nama organisasi", tenant), field("Email Anda", email),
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
      toast("Organisasi terdaftar. Sekarang aktifkan MFA.");
      await afterAuth(navigate);
    } catch (err) {
      if (err.code === "registration_disabled") {
        showError(slot, new Error("Registrasi tenant baru dimatikan operator. Minta undangan dari admin tenant Anda, atau masuk bila sudah punya akun."));
      } else showError(slot, err);
    } finally { submit.disabled = false; }
  });
  clear(root);
  root.append(authShell("Daftarkan organisasi",
    "Akun pertama menjadi pemilik. Setelah ini Anda diminta mengaktifkan kode masuk kedua (MFA).", form));
  tenant.focus();
}
export function renderMfaSetup(root, navigate) {
  const slot = errorSlot();
  const body = el("div", {}, [
    slot,
  ]);
  const startBtn = el("button", { class: "btn", text: "Tampilkan kode QR" });
  body.append(startBtn);
  startBtn.addEventListener("click", async () => {
    startBtn.disabled = true; clear(slot);
    try {
      const data = await api("/admin/v1/auth/mfa/setup", { method: "POST", body: JSON.stringify({}) });
      const code = textInput("mfa-verify-code", { class: "input otp-input", inputmode: "numeric", autocomplete: "one-time-code", maxlength: "6", placeholder: "000000" });
      const verifyBtn = el("button", { class: "btn", type: "submit", text: "Aktifkan MFA" });
      const form = el("form", { novalidate: true }, [
        el("p", { text: "1. Pindai kode ini dengan aplikasi authenticator" }),
        el("div", { class: "qr-box" }, [qrSvg(data.otpauth_uri)]),
        el("p", { text: "Tidak bisa memindai? Ketik kode ini di aplikasinya" }),
        el("div", { class: "secret-box mono", text: data.secret }),
        el("button", { class: "btn secondary langkah", type: "button", onclick: () => copyText(data.secret, "Kode tersalin") },
          [icon("copy", 16), "Salin kode"]),
        field("2. Masukkan 6 digit yang muncul di aplikasi", code), verifyBtn,
      ]);
      form.addEventListener("submit", async (e) => {
        e.preventDefault(); clear(slot); verifyBtn.disabled = true;
        try {
          const tokens = await api("/admin/v1/auth/mfa/verify", {
            method: "POST", body: JSON.stringify({ code: code.value.trim() }),
          });
          setSession(tokens);
          state.me = await api("/admin/v1/auth/me");
          toast("MFA aktif");
          navigate("#/overview");
        } catch (err) { showError(slot, err); } finally { verifyBtn.disabled = false; }
      });
      startBtn.replaceWith(form);
      code.focus();
    } catch (err) { showError(slot, err); startBtn.disabled = false; }
  });
  clear(root);
  root.append(authShell("Aktifkan MFA",
    "Setiap masuk, Anda memasukkan kode 6 digit dari aplikasi authenticator di HP.", body));
}
export function mfaBadge(me) {
  return me?.mfa_enabled ? badge("MFA aktif", "ok") : badge("MFA belum aktif", "warn");
}
