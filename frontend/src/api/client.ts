/* Thin fetch wrapper. Token lives in sessionStorage only (cleared with the tab); never logged. */
export class ApiError extends Error {
  status: number; code: string; details: unknown; correlationId?: string;
  constructor(status: number, code: string, message: string, details?: unknown, cid?: string) {
    super(message); this.status = status; this.code = code; this.details = details; this.correlationId = cid;
  }
}

const KEY = "prism.session";
export const tokenStore = {
  get: () => sessionStorage.getItem(KEY),
  set: (t: string) => sessionStorage.setItem(KEY, t),
  clear: () => sessionStorage.removeItem(KEY),
};

type Listener = (e: ApiError) => void;
const authListeners = new Set<Listener>();
export const onAuthError = (l: Listener) => { authListeners.add(l); return () => { authListeners.delete(l); }; };

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown; form?: FormData; raw?: boolean;
  idempotencyKey?: string } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  const t = tokenStore.get();
  if (t) headers.Authorization = `Bearer ${t}`;
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (opts.idempotencyKey) headers["Idempotency-Key"] = opts.idempotencyKey;
  let res: Response;
  try {
    res = await fetch(path, { method: opts.method ?? (opts.body !== undefined || opts.form ? "POST" : "GET"), headers,
      body: opts.form ?? (opts.body !== undefined ? JSON.stringify(opts.body) : undefined) });
  } catch {
    throw new ApiError(0, "NETWORK_UNAVAILABLE", "Backend unreachable. Check the connection indicator.");
  }
  if (!res.ok) {
    let j: any = null;
    try { j = await res.json(); } catch { /* non-JSON error */ }
    const e = j?.error ?? {};
    const err = new ApiError(res.status, e.code ?? `HTTP_${res.status}`, e.message ?? res.statusText, e.details, e.correlation_id);
    if (res.status === 401 || res.status === 423) authListeners.forEach((l) => l(err));
    throw err;
  }
  if (opts.raw) return res as unknown as T;
  const ct = res.headers.get("content-type") ?? "";
  return (ct.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

export async function download(path: string, filename: string) {
  const res = await api<Response>(path, { raw: true });
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export const fmt = {
  num(v: unknown, d = 1): string { return typeof v === "number" && Number.isFinite(v) ? v.toFixed(d) : "UNAVAILABLE"; },
  bytes(n?: number | null): string {
    if (n == null || !Number.isFinite(n)) return "UNAVAILABLE";
    const u = ["B", "kB", "MB", "GB", "TB", "PB"]; let i = 0; let x = n;
    while (Math.abs(x) >= 1000 && i < u.length - 1) { x /= 1000; i++; }
    return `${x.toFixed(i ? 2 : 0)} ${u[i]}`;
  },
  time(iso?: string | null) { return iso ? new Date(iso).toISOString().replace("T", " ").slice(0, 19) + "Z" : "—"; },
  simt(s?: number | null) {
    if (s == null) return "—";
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${x.toFixed(1).padStart(4, "0")}`;
  },
};
