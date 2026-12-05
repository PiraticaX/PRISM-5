import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";

/** GET a resource; optional polling. Errors are surfaced, never swallowed. */
export function useApi<T = any>(path: string | null, pollMs?: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(!!path);
  const seq = useRef(0);
  const load = useCallback(async () => {
    if (!path) { setData(null); setLoading(false); return; }
    const my = ++seq.current;
    try {
      const d = await api<T>(path);
      if (my === seq.current) { setData(d); setError(null); }
    } catch (e) {
      if (my === seq.current) setError(e as ApiError);
    } finally {
      if (my === seq.current) setLoading(false);
    }
  }, [path]);
  useEffect(() => {
    setLoading(!!path); load();
    if (!pollMs || !path) return;
    const iv = setInterval(load, pollMs);
    return () => clearInterval(iv);
  }, [load, pollMs, path]);
  return { data, error, loading, reload: load, setData };
}

/** Run an action with busy/error state. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const run = useCallback(async <T,>(fn: () => Promise<T>): Promise<T | undefined> => {
    setBusy(true); setError(null);
    try { return await fn(); } catch (e) { setError(e as ApiError); return undefined; } finally { setBusy(false); }
  }, []);
  return { busy, error, run, setError };
}
