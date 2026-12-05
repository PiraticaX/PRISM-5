import { useEffect, useRef, useState } from "react";
import { tokenStore } from "../api/client";

export type ConnState = "connecting" | "live" | "ended" | "closed" | "unauthorised" | "idle";

/** Live experiment frames over WebSocket. First message authenticates; frames arrive role-filtered from the server. */
export function useStream(eid: string | null | undefined) {
  const [frame, setFrame] = useState<any>(null);
  const [state, setState] = useState<ConnState>("idle");
  const [lastAt, setLastAt] = useState<number>(0);
  const events = useRef<any[]>([]);
  const [evTick, setEvTick] = useState(0);
  const arrivals = useRef<number[]>([]);
  const [rateHz, setRateHz] = useState<number | null>(null);
  useEffect(() => {
    if (!eid) { setState("idle"); setFrame(null); return; }
    let ws: WebSocket | null = null; let stop = false; let retry = 0; let timer: any;
    events.current = [];
    const open = () => {
      setState("connecting");
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws/experiments/${eid}`);
      ws.onopen = () => { ws!.send(JSON.stringify({ type: "auth", token: tokenStore.get() })); };
      ws.onmessage = (m) => {
        const d = JSON.parse(m.data);
        if (d.type === "frame") {
          retry = 0; setFrame(d); setLastAt(Date.now()); setState("live");
          const now = performance.now(); const a = arrivals.current; a.push(now); while (a.length && now - a[0] > 3000) a.shift();
          if (a.length > 2) setRateHz(((a.length - 1) * 1000) / (now - a[0]));
          if (d.events?.length) { events.current = [...events.current, ...d.events].slice(-400); setEvTick((x) => x + 1); }
        } else if (d.type === "ended") setState("ended");
        else if (d.type === "error") setState("unauthorised");
      };
      ws.onclose = (e) => {
        if (stop) return;
        if (e.code === 4403 || e.code === 4401) { setState("unauthorised"); return; }
        setState((s) => (s === "ended" ? "ended" : "closed"));
        timer = setTimeout(open, Math.min(8000, 500 * 2 ** retry++));
      };
    };
    open();
    const ping = setInterval(() => { if (ws?.readyState === 1) ws.send("ping"); }, 20000);
    return () => { stop = true; clearInterval(ping); clearTimeout(timer); ws?.close(); };
  }, [eid]);
  return { frame, state, lastAt, events: events.current, evTick, rateHz };
}
