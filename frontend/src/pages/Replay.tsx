import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { AdvisoryList, QualitySummary, SourcesTable } from "../components/live";
import { Btn, Empty, ErrorBox, KV, PageHead, Panel, Tabs, Tag, Val } from "../components/ui";
import { useLive } from "../hooks/LiveContext";
import { useApi } from "../hooks/useApi";
import { Pfd } from "../instruments/Pfd";

/** Replay of recorded frames (role-filtered by the server exactly as live frames are). Data label: RECORDED SYNTHETIC SIMULATION. */
export function Replay() {
  const { eid: attached } = useLive();
  const { can } = useAuth();
  const exps = useApi<any[]>("/api/experiments?limit=200");
  const [eid, setEid] = useState<string>(attached ?? "");
  const idx = useApi<any>(eid ? `/api/experiments/${eid}/replay/index` : null);
  const [t, setT] = useState(0);
  const [frame, setFrame] = useState<any>(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [err, setErr] = useState<ApiError | null>(null);
  const [tab, setTab] = useState("flight");
  const buf = useRef<any[]>([]);
  const [label, setLabel] = useState("");
  const I = idx.data;
  useEffect(() => { if (I?.t_start != null) { setT(I.t_start); buf.current = []; } }, [I?.experiment_id, I?.t_start]);
  const fetchAt = useCallback(async (tt: number, count = 1, stride = 1) => {
    try { const r = await api(`/api/experiments/${eid}/replay/frames?t=${tt}&count=${count}&stride=${stride}`); return r.frames as any[]; }
    catch (e) { setErr(e as ApiError); setPlaying(false); return []; }
  }, [eid]);
  // seek (paused)
  useEffect(() => {
    if (!eid || !I || playing) return;
    const h = setTimeout(async () => { const f = await fetchAt(t); if (f[0]) setFrame(f[0]); }, 120);
    return () => clearTimeout(h);
  }, [t, eid, I, playing, fetchAt]);
  // play loop: 10 Hz recorded frames, speed = stride
  useEffect(() => {
    if (!playing || !I) return;
    let stop = false; let cur = t;
    const tick = async () => {
      if (stop) return;
      if (!buf.current.length) buf.current = await fetchAt(cur, 50, speed);
      const f = buf.current.shift();
      if (!f || f.sim_time_s >= I.t_end) { setPlaying(false); if (f) { setFrame(f); setT(f.sim_time_s); } return; }
      setFrame(f); setT(f.sim_time_s); cur = f.sim_time_s + 0.1 * speed;
      setTimeout(tick, 100);
    };
    tick();
    return () => { stop = true; buf.current = []; };
  }, [playing, speed]); // eslint-disable-line react-hooks/exhaustive-deps
  const span = I && I.t_end != null ? Math.max(0.1, I.t_end - I.t_start) : 1;
  const pct = (x: number) => `${(100 * (x - (I?.t_start ?? 0))) / span}%`;
  return (
    <div>
      <PageHead title="Recording & Replay" sub="Frame-accurate replay of recorded runs. Replayed frames carry the label RECORDED SYNTHETIC SIMULATION and are filtered by role exactly like live frames (reference truth only for authorised roles).">
        <select value={eid} onChange={(e) => { setEid(e.target.value); setPlaying(false); setFrame(null); setErr(null); }} aria-label="Experiment"><option value="">Select experiment…</option>{exps.data?.filter((x) => x.recording_enabled).map((x) => <option key={x.id} value={x.id}>{x.id} · {x.status} · {x.title ?? ""}</option>)}</select>
      </PageHead>
      <ErrorBox error={idx.error ?? err} />
      {!eid ? <Empty>Select an experiment with a recording.</Empty> : !I ? <Empty>Loading index…</Empty> : !I.frames ? <Empty>The recording contains no frames.</Empty> : <>
        <Panel title={<>Timeline · {I.frames} frames · {fmt.simt(I.t_start)} – {fmt.simt(I.t_end)} <Tag s="ESTIMATED" label={I.data_label} /></>}>
          <div className="row">
            <Btn sm onClick={() => { setPlaying(false); setT(I.t_start); }}>⏮</Btn>
            <Btn sm onClick={() => { setPlaying(false); setT(Math.max(I.t_start, t - 0.1)); }} title="Previous frame">◀ 0.1 s</Btn>
            <Btn sm variant="primary" onClick={() => setPlaying(!playing)} testid="replay-play">{playing ? "❚❚ Pause" : "▶ Play"}</Btn>
            <Btn sm onClick={() => { setPlaying(false); setT(Math.min(I.t_end, t + 0.1)); }} title="Next frame">0.1 s ▶</Btn>
            <select value={speed} onChange={(e) => setSpeed(+e.target.value)} aria-label="Replay speed">{[1, 2, 5, 10, 20].map((s) => <option key={s} value={s}>{s}×</option>)}</select>
            <b className="mono">{fmt.simt(t)}</b>
            <span className="grow" />
            <input placeholder="Bookmark label" value={label} onChange={(e) => setLabel(e.target.value)} maxLength={200} aria-label="Replay bookmark label" />
            <Btn sm reason={!can("experiment.bookmark") ? "Requires experiment.bookmark" : !label ? "Enter a label" : null} onClick={async () => { try { await api(`/api/experiments/${eid}/bookmarks`, { body: { label, sim_time_s: t } }); setLabel(""); idx.reload(); } catch (e) { setErr(e as ApiError); } }}>Bookmark here</Btn>
          </div>
          <div style={{ position: "relative", marginTop: 14 }}>
            <input type="range" min={I.t_start} max={I.t_end} step={0.1} value={t} onChange={(e) => { setPlaying(false); setT(+e.target.value); }} style={{ width: "100%" }} aria-label="Replay position" />
            <div style={{ position: "relative", height: 18 }}>
              {I.markers.map((m: any, i: number) => <span key={i} title={`${m.sim_time_s.toFixed(1)} s · ${m.kind}: ${m.message}`} onClick={() => { setPlaying(false); setT(m.sim_time_s); }}
                style={{ position: "absolute", left: pct(m.sim_time_s), top: 0, width: 2, height: 10, cursor: "pointer", background: m.severity === "warning" ? "var(--critical-red)" : "var(--caution-amber)" }} />)}
              {I.bookmarks.map((b: any) => <span key={b.id} title={`Bookmark: ${b.label} @ ${b.sim_time_s.toFixed(1)} s`} onClick={() => { setPlaying(false); setT(b.sim_time_s); }}
                style={{ position: "absolute", left: pct(b.sim_time_s), top: 8, cursor: "pointer", fontSize: 10, color: "var(--instrument-white)" }}>▲</span>)}
            </div>
            <div className="small muted">Ticks: caution/warning events (amber/red, also listed below). ▲ bookmarks. Click to seek.</div>
          </div>
        </Panel>
        <div className="grid" style={{ gridTemplateColumns: "minmax(380px,0.9fr) minmax(0,1.3fr)", marginTop: 10 }}>
          <Panel title="PFD (replay)" flush><div style={{ height: 470 }}><Pfd frame={frame} /></div></Panel>
          <Panel title={frame ? `Frame t=${frame.sim_time_s.toFixed(1)} s · seq ${frame.seq}` : "Frame"}>
            <Tabs tabs={["flight", "sources", "quality", "advisories", "events", ...(can("truth.view") ? ["truth"] : [])]} value={tab} onChange={setTab} />
            <div style={{ marginTop: 8, maxHeight: 420, overflow: "auto" }}>{!frame ? <Empty>No frame loaded.</Empty> : <>
              {tab === "flight" && <KV rows={Object.keys(frame.instruments).map((k) => [k, <Val m={frame.instruments[k]} d={k === "MACH" ? 3 : 1} />])} />}
              {tab === "sources" && <SourcesTable frame={frame} max={400} />}
              {tab === "quality" && <QualitySummary q={frame.quality} />}
              {tab === "advisories" && <AdvisoryList eid={null} advisories={frame.advisories} />}
              {tab === "events" && <KV rows={I.markers.map((m: any) => [`${m.sim_time_s.toFixed(1)} s`, `${m.kind} — ${m.message}`])} />}
              {tab === "truth" && frame.controller && <KV rows={Object.entries(frame.controller.truth.air_data).map(([k, v]: any) => [k, typeof v === "number" ? v.toFixed(2) : String(v)])} />}
            </>}</div>
          </Panel>
        </div>
      </>}
    </div>
  );
}
