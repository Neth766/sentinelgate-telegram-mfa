/**
 * API client. Authentication state lives exclusively in HttpOnly cookies set
 * by the server; nothing sensitive is ever written to localStorage. Every
 * unsafe request carries the CSRF token (signed double-submit).
 */

export class ApiError extends Error {
  status: number;
  code: string;
  fields: Record<string, string>;
  retryAfter?: number;
  data: Record<string, unknown>;

  constructor(status: number, body: any) {
    const err = body?.error ?? {};
    super(err.message ?? `Request failed (${status})`);
    this.status = status;
    this.code = err.code ?? "unknown_error";
    this.fields = err.fields ?? {};
    this.retryAfter = err.retry_after;
    this.data = err;
  }
}

let csrfToken: string | null = null;

async function ensureCsrf(force = false): Promise<string> {
  if (csrfToken && !force) return csrfToken;
  const r = await fetch("/api/auth/csrf", { credentials: "same-origin" });
  const body = await r.json();
  csrfToken = body.csrf_token;
  return csrfToken!;
}

type ReauthHandler = () => Promise<boolean>;
let reauthHandler: ReauthHandler | null = null;
export function setReauthHandler(h: ReauthHandler | null) {
  reauthHandler = h;
}

async function request<T>(method: string, path: string, body?: unknown, retry = true): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = await ensureCsrf();
  let res: Response;
  try {
    res = await fetch(path, {
      method,
      headers,
      credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, { error: { code: "network_error", message: "Cannot reach the SentinelGate server. Check your connection." } });
  }
  const text = await res.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    const err = new ApiError(res.status, data);
    if (retry && err.code === "csrf_failed") {
      await ensureCsrf(true);
      return request<T>(method, path, body, false);
    }
    if (retry && err.code === "reauth_required" && reauthHandler) {
      const ok = await reauthHandler();
      if (ok) return request<T>(method, path, body, false);
    }
    throw err;
  }
  return data as T;
}

export const api = {
  get: <T,>(p: string) => request<T>("GET", p),
  post: <T,>(p: string, b?: unknown) => request<T>("POST", p, b ?? {}),
  put: <T,>(p: string, b?: unknown) => request<T>("PUT", p, b ?? {}),
  del: <T,>(p: string) => request<T>("DELETE", p),
  primeCsrf: () => ensureCsrf(true),
};

export function qs(params: Record<string, string | number | boolean | undefined | null>) {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") u.set(k, String(v));
  const s = u.toString();
  return s ? `?${s}` : "";
}
