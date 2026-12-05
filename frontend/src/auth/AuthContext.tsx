import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, onAuthError, tokenStore } from "../api/client";

export type User = {
  id: string; username: string; display_name: string; role: string; role_display: string; permissions: string[];
  must_change_password: boolean; is_demo_account: boolean; account_expires_at: string | null; workspaces: string[];
  session: { id: string; expires_at: string; locked: boolean; workspace_id: string | null; idle_timeout_minutes: number };
};

type Ctx = {
  user: User | null; loading: boolean; locked: boolean; reason: string | null;
  login: (u: string, p: string) => Promise<User>; logout: () => Promise<void>; refresh: () => Promise<void>;
  lock: () => Promise<void>; unlock: (p: string) => Promise<void>; can: (perm: string) => boolean; setWorkspace: (w: string) => Promise<void>;
};
const AuthCtx = createContext<Ctx>(null as unknown as Ctx);
export const useAuth = () => useContext(AuthCtx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [locked, setLocked] = useState(false);
  const [reason, setReason] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!tokenStore.get()) { setUser(null); setLoading(false); return; }
    try {
      const u = await api<User>("/api/auth/me");
      setUser(u); setLocked(u.session.locked);
    } catch { tokenStore.clear(); setUser(null); }
    setLoading(false);
  }, []);

  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => onAuthError((e: ApiError) => {
    if (e.status === 423) { setLocked(true); return; }
    if (["SESSION_INVALID", "SESSION_EXPIRED", "SESSION_IDLE_TIMEOUT", "ACCOUNT_INACTIVE", "SESSION_REVOKED"].includes(e.code)) {
      tokenStore.clear(); setUser(null); setReason(e.message);
    }
  }), []);

  // client-side inactivity lock (server also enforces idle timeout)
  useEffect(() => {
    if (!user) return;
    let last = Date.now();
    const bump = () => { last = Date.now(); };
    const evs = ["mousemove", "keydown", "mousedown", "wheel"];
    evs.forEach((e) => window.addEventListener(e, bump, { passive: true }));
    const iv = setInterval(() => {
      if (!locked && Date.now() - last > Math.max(5, user.session.idle_timeout_minutes - 5) * 60000) {
        api("/api/auth/lock", { method: "POST" }).then(() => setLocked(true)).catch(() => undefined);
      }
    }, 15000);
    return () => { evs.forEach((e) => window.removeEventListener(e, bump)); clearInterval(iv); };
  }, [user, locked]);

  const login = async (username: string, password: string) => {
    const r = await api<{ token: string; user: User }>("/api/auth/login", { body: { username, password } });
    tokenStore.set(r.token); setUser(r.user); setLocked(false); setReason(null);
    return r.user;
  };
  const logout = async () => { try { await api("/api/auth/logout", { method: "POST" }); } catch { /* already gone */ } tokenStore.clear(); setUser(null); };
  const lock = async () => { await api("/api/auth/lock", { method: "POST" }); setLocked(true); };
  const unlock = async (password: string) => { await api("/api/auth/unlock", { body: { password } }); setLocked(false); await refresh(); };
  const can = (perm: string) => !!user?.permissions.includes(perm);
  const setWorkspace = async (w: string) => { const u = await api<User>("/api/auth/workspace", { body: { workspace_id: w } }); setUser(u); };
  return <AuthCtx.Provider value={{ user, loading, locked, reason, login, logout, refresh, lock, unlock, can, setWorkspace }}>{children}</AuthCtx.Provider>;
}
