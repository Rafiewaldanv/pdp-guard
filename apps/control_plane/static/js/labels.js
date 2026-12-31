// Istilah backend diterjemahkan ke bahasa kerja sehari-hari di satu tempat.
export const ENTITIES = {
  ID_NIK: "NIK", ID_NPWP_16: "NPWP 16 digit", ID_NPWP_15: "NPWP 15 digit", ID_PASSPORT: "Paspor",
  ID_BPJS_CONTEXT: "Nomor BPJS", ID_BANK_ACCOUNT: "Rekening bank", CREDIT_CARD: "Kartu kredit",
  SECRET_HIGH_ENT: "Kunci rahasia", PHONE_ID: "Nomor telepon", EMAIL: "Email",
};
export const entityName = (k) => ENTITIES[k] || k.replace(/^CUSTOM_/, "");
export const PROVIDERS = {
  openai_api: "OpenAI API", openai_enterprise_zdr: "OpenAI Enterprise ZDR",
  anthropic_api: "Anthropic API", anthropic_efs_zdr: "Anthropic Enterprise ZDR",
  vertex_ai: "Google Vertex AI", vertex_ai_enterprise: "Google Vertex AI Enterprise",
};
export const providerName = (k) => PROVIDERS[k] || k || "-";
export const ROLES = { owner: "Pemilik", admin: "Admin", auditor_ppdp: "Auditor PPDP", developer: "Pengembang" };
export const roleName = (k) => ROLES[k] || k || "-";
export const SEVERITY = { low: "Rendah", medium: "Sedang", high: "Tinggi", critical: "Kritis" };
export const OUTCOMES = {
  samar: ["Disamarkan", "sensor"], utuh: ["Tanpa data pribadi", ""], amati: ["Diamati saja", "warn"],
  tolak: ["Ditolak", "danger"], gagal: ["Penyedia gagal", "warn"],
};
export const foundCount = (ev) => Object.values(ev.entity_counts_json || {}).reduce((a, n) => a + Number(n || 0), 0);
// Nilai action persis yang ditulis apps/gateway: lihat packages/domain/audit.py.
export function outcomeOf(ev) {
  if (ev.action === "blocked" || ev.action === "rejected") return "tolak";
  if (ev.action === "upstream_error") return "gagal";
  if (!foundCount(ev)) return "utuh";
  return ev.action === "shadow_forwarded" ? "amati" : "samar";
}
