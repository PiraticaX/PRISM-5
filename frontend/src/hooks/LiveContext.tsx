import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useStream, type ConnState } from "./useStream";

/** The experiment the operator is "attached" to; shared across pages and, via BroadcastChannel, across detached windows. */
type Live = { eid: string | null; setEid: (e: string | null) => void; frame: any; state: ConnState; lastAt: number; events: any[]; evTick: number; rateHz: number | null };
const Ctx = createContext<Live>(null as unknown as Live);
export const useLive = () => useContext(Ctx);
const KEY = "prism.attached";
const chan = typeof BroadcastChannel !== "undefined" ? new BroadcastChannel("prism-lab") : null;

export function LiveProvider({ children }: { children: ReactNode }) {
  const [eid, setEidState] = useState<string | null>(() => new URLSearchParams(location.search).get("exp") ?? localStorage.getItem(KEY));
  const setEid = (e: string | null) => {
    setEidState(e);
    if (e) localStorage.setItem(KEY, e); else localStorage.removeItem(KEY);
    chan?.postMessage({ type: "attach", eid: e });
  };
  useEffect(() => {
    if (!chan) return;
    const h = (m: MessageEvent) => { if (m.data?.type === "attach") setEidState(m.data.eid); };
    chan.addEventListener("message", h); return () => chan.removeEventListener("message", h);
  }, []);
  const s = useStream(eid);
  return <Ctx.Provider value={{ eid, setEid, ...s }}>{children}</Ctx.Provider>;
}
