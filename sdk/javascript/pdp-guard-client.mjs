// Client tipis PDP-Guard untuk JavaScript memakai fetch bawaan runtime.
// Berjalan di Node.js 18 atau lebih baru dan runtime lain yang menyediakan
// fetch global. Jangan menaruh API key di kode browser publik karena siapa
// pun dapat membacanya. Untuk aplikasi web, panggil gateway dari backend.
//
// Contoh pakai:
//   import { PdpGuardClient } from "./pdp-guard-client.mjs";
//
//   const client = new PdpGuardClient({
//     baseUrl: process.env.PDP_BASE_URL,
//     apiKey: process.env.PDP_API_KEY,
//   });
//   console.log(await client.healthReady());
//   const hasil = await client.chatCompletions({
//     model: process.env.PDP_MODEL ?? "model-contoh",
//     messages: [{ role: "user", content: "Halo, balas singkat." }],
//   });
//   console.log(hasil.choices[0].message.content);

export class PdpGuardError extends Error {
  constructor(status, body) {
    const code =
      body && typeof body === "object" && body.error && typeof body.error.code === "string"
        ? body.error.code
        : "";
    super(`PDP-Guard mengembalikan HTTP ${status}${code ? ` (${code})` : ""}`);
    this.name = "PdpGuardError";
    this.status = status;
    this.body = body;
  }
}

export class PdpGuardClient {
  constructor({ baseUrl, apiKey, timeoutMs = 120000, fetchImpl = globalThis.fetch } = {}) {
    if (!baseUrl || !String(baseUrl).trim()) {
      throw new Error("baseUrl wajib diisi");
    }
    if (!apiKey || !String(apiKey).trim()) {
      throw new Error("apiKey wajib diisi");
    }
    if (typeof fetchImpl !== "function") {
      throw new Error("fetch tidak tersedia di runtime ini");
    }
    this.baseUrl = String(baseUrl).replace(/\/+$/, "");
    this.apiKey = apiKey;
    this.timeoutMs = timeoutMs;
    this.fetchImpl = fetchImpl;
  }

  async healthLive() {
    return this.#requestJson("GET", "/health/live", { authenticated: false });
  }

  async healthReady() {
    return this.#requestJson("GET", "/health/ready", { authenticated: false });
  }

  async chatCompletions({ model, messages, ...options } = {}) {
    if (options.stream) {
      throw new Error("stream: true memakai streamChatCompletions, bukan chatCompletions");
    }
    return this.#requestJson("POST", "/v1/chat/completions", {
      payload: { model, messages, ...options },
    });
  }

  // Menghasilkan event SSE terparse. Hanya berguna pada versi gateway yang
  // mendukung streaming. Versi yang belum mendukung mengembalikan error dan
  // client mengangkat PdpGuardError, tanpa jalan pintas ke upstream.
  async *streamChatCompletions({ model, messages, ...options } = {}) {
    const response = await this.#fetch("POST", "/v1/chat/completions", {
      payload: { model, messages, ...options, stream: true },
      accept: "text/event-stream",
    });
    if (!response.ok) {
      throw new PdpGuardError(response.status, await readErrorBody(response));
    }
    if (!response.body || typeof response.body.getReader !== "function") {
      throw new Error("respons streaming tidak menyediakan body yang dapat dibaca");
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let newlineIndex = buffer.indexOf("\n");
      while (newlineIndex >= 0) {
        const line = buffer.slice(0, newlineIndex).trim();
        buffer = buffer.slice(newlineIndex + 1);
        if (line.startsWith("data:")) {
          const data = line.slice("data:".length).trim();
          if (data === "[DONE]") return;
          if (data) yield JSON.parse(data);
        }
        newlineIndex = buffer.indexOf("\n");
      }
    }
  }

  async postJson(path, payload) {
    if (!path || !path.startsWith("/")) {
      throw new Error("path harus diawali garis miring");
    }
    return this.#requestJson("POST", path, { payload });
  }

  async #requestJson(method, path, { payload, authenticated = true } = {}) {
    const response = await this.#fetch(method, path, { payload, authenticated });
    if (!response.ok) {
      throw new PdpGuardError(response.status, await readErrorBody(response));
    }
    const text = await response.text();
    if (!text) return {};
    const parsed = JSON.parse(text);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new PdpGuardError(502, { error: { code: "respons_tidak_valid" } });
    }
    return parsed;
  }

  async #fetch(method, path, { payload, authenticated = true, accept = "application/json" } = {}) {
    const headers = { Accept: accept };
    if (authenticated) {
      headers.Authorization = `Bearer ${this.apiKey}`;
    }
    const init = { method, headers };
    if (payload !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(payload);
    }
    if (this.timeoutMs > 0 && typeof AbortSignal !== "undefined" && AbortSignal.timeout) {
      init.signal = AbortSignal.timeout(this.timeoutMs);
    }
    return this.fetchImpl(`${this.baseUrl}${path}`, init);
  }
}

async function readErrorBody(response) {
  try {
    const text = await response.text();
    if (!text) return {};
    return JSON.parse(text);
  } catch {
    // Jangan teruskan badan mentah yang tidak terstruktur ke log pemanggil.
    return { error: { code: "http_error" } };
  }
}
