import { useEffect, useRef, useState } from "react";
import { api, tokenStore } from "../api/client";

/** Client timing (TR-10): clock offset by round trip to /api/system/time; per-frame transport (server send -> receipt),
 *  render (receipt -> next animation frame) and end-to-end (frame build -> render). Reported every 5 s; values are
 *  medians of this window's samples and are labelled MEASURED (in this browser) by the server. */
const clientId = `w${Math.random().toString(36).slice(2, 10)}`;
async function clockOffset(): Promise<{ off: number; rtt: number } | null> {
  try { const t0 = Date.now(); const r = await api<any>("/api/system/time"); const t1 = Date.now(); return { off: r.wall_time * 1000 - (t0 + t1) / 2, rtt: t1 - t0 }; }
  catch { return null; }
}
const median = (a: number[]) => { if (!a.length) return null; const b = [...a].sort((x, y) => x - y); return +b[Math.floor(b.length / 2)].toFixed(2); };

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
    let clk: { off: number; rtt: number } | null = null; let lastSeq = 0; let fpsCount = 0;
    const smp = { transport: [] as number[], render: [] as number[], e2e: [] as number[] };
    const sync = () => clockOffset().then((c) => { clk = c; });
    sync(); const syncIv = setInterval(sync, 60000);
    const report = setInterval(() => {
      if (document.hidden || !clk || !smp.transport.length) return;
      const body = { client_id: clientId, frame_seq: lastSeq, transport_ms: median(smp.transport), render_ms: median(smp.render), end_to_end_ms: median(smp.e2e),
        clock_offset_ms: +clk.off.toFixed(2), rtt_ms: clk.rtt, fps: fpsCount / 5 };
      smp.transport = []; smp.render = []; smp.e2e = []; fpsCount = 0;
      api(`/api/experiments/${eid}/timing`, { method: "POST", body }).catch(() => undefined);   // reporting is best-effort; never blocks display
    }, 5000);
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
          const rx = Date.now(); lastSeq = d.seq ?? lastSeq; fpsCount++;
          if (clk && d.ws_send_wall) {
            const c = clk;
            smp.transport.push(rx - (d.ws_send_wall * 1000 - c.off));
            requestAnimationFrame(() => { const r = Date.now(); smp.render.push(r - rx); if (d.wall_time) smp.e2e.push(r - (d.wall_time * 1000 - c.off)); });
          }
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
    return () => { stop = true; clearInterval(ping); clearInterval(syncIv); clearInterval(report); clearTimeout(timer); ws?.close(); };
  }, [eid]);
  return { frame, state, lastAt, events: events.current, evTick, rateHz };
}
