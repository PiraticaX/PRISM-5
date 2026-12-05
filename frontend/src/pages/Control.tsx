import { useMemo, useState } from "react";
import { api, ApiError, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { LineChart } from "../components/charts";
import { ExpState, Lifecycle, NoRun } from "../components/exp";
import { EventLog, FlightCommand } from "../components/live";
import { DetachBtn } from "../components/Shell";
import { Btn, Empty, ErrorBox, Field, KV, PageHead, Panel, Table, Tag } from "../components/ui";
import { useLive } from "../hooks/LiveContext";
import { useApi } from "../hooks/useApi";
import { useEffect, useRef } from "react";

export function Control() {
  const { eid, frame, events } = useLive();
  const { can } = useAuth();
  const exp = useApi<any>(eid ? `/api/experiments/${eid}` : null, 3000);
  const meta = useApi<any>("/api/scenarios/meta");
  if (!eid) return <div><PageHead title="PRISM-CONTROL" /><NoRun what="the controller console" /></div>;
  const status = frame?.state ?? exp.data?.status ?? "UNAVAILABLE";
  return (
    <div>
      <PageHead title="PRISM-CONTROL" sub={<>Simulation controller console for <b>{eid}</b> ({exp.data?.workspace_id}). Fault tests are laboratory data-path tests on synthetic observations; they never alter the reference model. Every action is audited.</>}>
        <DetachBtn view="control" />
      </PageHead>
      <div className="grid g2">
        <Panel title={<>Run lifecycle <ExpState s={status} /></>}>
          {exp.data && <Lifecycle exp={{ id: eid, status }} onChange={exp.reload} />}
          <div className="hr" />
          <KV rows={[["Sim time", frame ? `${fmt.simt(frame.sim_time_s)} / ${fmt.simt(frame.duration_s)}` : "—"], ["Scenario", exp.data?.scenario_version_id], ["Seed", exp.data?.seed],
            ["Recording", frame ? (frame.recording.enabled ? `ON · ${frame.recording.frames_written} frames` : "OFF") : "—"]]} />
          <Recording eid={eid} enabled={!!frame?.recording.enabled} status={status} />
          <Bookmark eid={eid} />
          <div className="hr" />
          <FlightCommand eid={eid} frame={frame} />
        </Panel>
        <TruthPanel frame={frame} />
        {can("truth.view") && <FaultPanel eid={eid} meta={meta.data} frame={frame} />}
        {can("truth.view") && <ConditionPanel eid={eid} meta={meta.data} frame={frame} />}
        <EnvironmentPanel eid={eid} meta={meta.data} frame={frame} />
        <Panel title="Event log (live)" flush><EventLog events={events} max={340} /></Panel>
      </div>
    </div>
  );
}

function Recording({ eid, enabled, status }: { eid: string; enabled: boolean; status: string }) {
  const [err, setErr] = useState<ApiError | null>(null);
  return <div className="row" style={{ marginTop: 6 }}>
    <Btn sm reason={["RUNNING", "PAUSED", "INITIALISED"].includes(status) ? null : "Recording can be toggled only for a live run"}
      confirm={enabled ? "Disable recording? Frames after this point will not be replayable; the gap is recorded as an event." : undefined}
      onClick={async () => { setErr(null); try { await api(`/api/experiments/${eid}/commands/record`, { body: { enabled: !enabled } }); } catch (e) { setErr(e as ApiError); } }}>{enabled ? "Disable recording" : "Enable recording"}</Btn>
    <ErrorBox error={err} />
  </div>;
}

function Bookmark({ eid }: { eid: string }) {
  const [l, setL] = useState(""); const [err, setErr] = useState<ApiError | null>(null); const [ok, setOk] = useState<string | null>(null);
  return <form className="row" style={{ marginTop: 6 }} onSubmit={async (e) => { e.preventDefault(); setErr(null); try { const b = await api(`/api/experiments/${eid}/bookmarks`, { body: { label: l } }); setOk(`Bookmark at t=${b.sim_time_s.toFixed(1)} s`); setL(""); } catch (x) { setErr(x as ApiError); } }}>
    <input className="grow" value={l} onChange={(e) => setL(e.target.value)} placeholder="Bookmark label" maxLength={200} aria-label="Bookmark label" />
    <button className="btn sm" type="submit" disabled={!l.trim()} title={!l.trim() ? "Enter a label" : undefined}>Add bookmark</button>
    {ok && <span className="small muted">{ok}</span>}<ErrorBox error={err} />
  </form>;
}

/** Observed (validated) vs hidden reference truth, controller only. */
function TruthPanel({ frame }: { frame: any }) {
  const { can } = useAuth();
  const hist = useRef<{ t: number; ias: number | null; tias: number; alt: number | null; talt: number }[]>([]);
  useEffect(() => {
    if (!frame?.controller) return;
    const T = frame.controller.truth, I = frame.instruments;
    const h = hist.current;
    if (h.length && frame.sim_time_s < h[h.length - 1].t) h.length = 0;
    h.push({ t: frame.sim_time_s, ias: I.IAS?.value ?? null, tias: T.air_data.IAS_KT, alt: I.ALT?.value ?? null, talt: T.air_data.ALT_FT });
    if (h.length > 600) h.shift();
  }, [frame]);
  if (!can("truth.view")) return <Panel title="Reference truth"><Empty>Reference truth is restricted to controller, engineer, reviewer and administrator roles.</Empty></Panel>;
  if (!frame?.controller) return <Panel title="Observed vs reference truth"><Empty>Waiting for frames…</Empty></Panel>;
  const T = frame.controller.truth, I = frame.instruments, h = hist.current;
  const rows: [string, any, number][] = [["IAS kt", I.IAS, T.air_data.IAS_KT], ["ALT ft", I.ALT, T.air_data.ALT_FT], ["VS ft/min", I.VS, T.air_data.VS_FPM], ["PITCH °", I.PITCH, T.air_data.PITCH], ["ROLL °", I.ROLL, T.air_data.ROLL], ["HDG °", I.HDG, T.air_data.HDG], ["MACH", I.MACH, T.air_data.MACH]];
  return (
    <Panel title="Observed vs reference truth (RESTRICTED)" actions={<Tag s="accent" label="CONTROLLER VIEW" />}>
      <Table rows={rows.map(([k, o, t]) => ({ id: k, k, o, t }))} cols={[{ k: "k", h: "Parameter" }, { k: "o", h: "Displayed (validated)", num: true, r: (r) => r.o?.value == null ? <Tag s="UNAVAILABLE" /> : <>{r.o.value.toFixed(2)} <Tag s={r.o.validity} /></> },
        { k: "t", h: "Reference truth", num: true, r: (r) => r.t.toFixed(2) }, { k: "e", h: "Error", num: true, r: (r) => r.o?.value == null ? "—" : (r.o.value - r.t).toFixed(2) }]} />
      <div className="small muted" style={{ margin: "6px 0" }}>Target ({T.target.mode === "COMMAND" ? "commanded" : "flight plan"}): alt {Math.round(T.target.altitude_m)} m · IAS {T.target.ias_kt} kt · hdg {Math.round(T.target.heading_deg)}° · throttle {(T.throttle * 100).toFixed(0)}% · active conditions {T.conditions.length}</div>
      {h.length > 2 && <LineChart height={150} xLabel="sim s" yLabel="kt" series={[{ name: "IAS displayed", points: h.map((p) => [p.t, p.ias]) }, { name: "IAS truth", points: h.map((p) => [p.t, p.tias]) }]} />}
    </Panel>
  );
}

function FaultPanel({ eid, meta, frame }: { eid: string; meta: any; frame: any }) {
  const cases = useApi<any[]>("/api/fault-cases");
  const results = useApi<any[]>(`/api/experiments/${eid}/fault-results`, 2000);
  const [cid, setCid] = useState("FT-AVAIL-01"); const [target, setTarget] = useState(""); const [pct, setPct] = useState(100); const [dur, setDur] = useState(10);
  const [err, setErr] = useState<ApiError | null>(null);
  const c = cases.data?.find((x) => x.id === cid);
  const targets = useMemo(() => {
    if (!c || !meta) return [];
    if (c.target_kind === "source") return meta.sources.filter((s: any) => cid !== "FT-CONS-01" || s.redundancy_group).map((s: any) => s.id);
    if (c.target_kind === "node") return meta.nodes;
    if (c.target_kind === "service") return ["ecop", "research", "crypto"];
    if (c.target_kind === "compute") return ["host"];
    return ["recording"];
  }, [c, meta, cid]);
  useEffect(() => { if (targets.length && !targets.includes(target)) setTarget(targets[0]); }, [targets, target]);
  const live = ["RUNNING", "PAUSED"].includes(frame?.state);
  return (
    <Panel title="Laboratory fault tests" actions={<Btn sm variant="danger" reason={live ? null : "Run must be RUNNING or PAUSED"} confirm="Clear all active fault tests?" onClick={async () => { try { await api(`/api/experiments/${eid}/faults/clear`, { method: "POST" }); results.reload(); } catch (e) { setErr(e as ApiError); } }}>Clear all</Btn>}>
      <div className="grid g2">
        <Field label="Test case"><select value={cid} onChange={(e) => { setCid(e.target.value); const d = cases.data?.find((x) => x.id === e.target.value); if (d) { setPct(d.default_intensity); setDur(Math.min(60, d.default_duration_s)); } }}>
          {cases.data?.map((x) => <option key={x.id} value={x.id}>{x.id} · {x.name}</option>)}</select></Field>
        <Field label={`Target (${c?.target_kind ?? "…"})`}><select value={target} onChange={(e) => setTarget(e.target.value)}>{targets.map((t: string) => <option key={t}>{t}</option>)}</select></Field>
        <Field label={`Intensity ${pct}%`}><input type="range" min={0} max={100} step={5} value={pct} onChange={(e) => setPct(+e.target.value)} /></Field>
        <Field label="Duration (s, 1–60)"><input type="number" min={1} max={60} value={dur} onChange={(e) => setDur(+e.target.value)} /></Field>
      </div>
      {c && <div className="small muted" style={{ margin: "6px 0" }}>{c.description} Expected detection: {c.expected_detection}</div>}
      <Btn variant="primary" reason={!live ? "Run must be RUNNING or PAUSED" : !target ? "Select a target" : null} testid="inject"
        onClick={async () => { setErr(null); try { await api(`/api/experiments/${eid}/faults`, { body: { case_id: cid, target, intensity_pct: pct, duration_s: dur } }); results.reload(); } catch (e) { setErr(e as ApiError); } }}>Inject fault test</Btn>
      <ErrorBox error={err} />
      <div className="hr" />
      <Table rows={results.data} max={260} empty="No fault tests in this run."
        cols={[{ k: "test_case_id", h: "Case" }, { k: "target", h: "Target" }, { k: "intensity_pct", h: "%", num: true }, { k: "status", h: "Status", r: (r) => <Tag s={r.status === "active" ? "caution" : "COMPLETED"} label={r.status} /> },
          { k: "affected_records", h: "Affected", num: true }, { k: "detected_records", h: "Detected", num: true }, { k: "detection", h: "Detection outcome", r: (r) => <span className="small">{r.detection ?? "—"}</span> }]} />
    </Panel>
  );
}

function ConditionPanel({ eid, meta, frame }: { eid: string; meta: any; frame: any }) {
  const [kind, setKind] = useState(""); const [inten, setInten] = useState(0.6); const [dur, setDur] = useState<number | "">("");
  const [err, setErr] = useState<ApiError | null>(null);
  const live = ["RUNNING", "PAUSED"].includes(frame?.state);
  const active = frame?.controller?.truth?.conditions ?? [];
  return (
    <Panel title="Synthetic subsystem conditions (reference model)">
      <div className="small muted" style={{ marginBottom: 6 }}>Conditions change the fictional GRAM-1 reference model (e.g. a slow oil-pressure decline), so that advisories can be evaluated against known truth. Labels are hidden from the pilot role.</div>
      <div className="grid g3">
        <Field label="Condition"><select value={kind} onChange={(e) => setKind(e.target.value)}><option value="">Select…</option>{meta?.subsystem_conditions?.map((c: any) => <option key={c.kind} value={c.kind}>{c.label}</option>)}</select></Field>
        <Field label={`Intensity ${inten.toFixed(2)}`}><input type="range" min={0.05} max={1} step={0.05} value={inten} onChange={(e) => setInten(+e.target.value)} /></Field>
        <Field label="Duration s (blank = until cleared)"><input type="number" min={1} max={3600} value={dur} onChange={(e) => setDur(e.target.value ? +e.target.value : "")} /></Field>
      </div>
      <div className="row" style={{ marginTop: 6 }}>
        <Btn variant="primary" reason={!live ? "Run must be RUNNING or PAUSED" : !kind ? "Select a condition" : null} onClick={async () => { setErr(null); try { await api(`/api/experiments/${eid}/conditions`, { body: { kind, intensity: inten, duration_s: dur || null } }); } catch (e) { setErr(e as ApiError); } }}>Apply condition</Btn>
        <Btn reason={active.length ? null : "No active conditions"} confirm="Clear all active subsystem conditions?" onClick={async () => { try { await api(`/api/experiments/${eid}/conditions/clear`, { body: {} }); } catch (e) { setErr(e as ApiError); } }}>Clear all</Btn>
      </div>
      <ErrorBox error={err} />
      <div className="hr" />
      {active.length ? <Table rows={active} cols={[{ k: "id", h: "ID" }, { k: "kind", h: "Kind" }, { k: "intensity", h: "Intensity", num: true }, { k: "start_s", h: "Start s", num: true }]} /> : <div className="small muted">No active conditions.</div>}
    </Panel>
  );
}

function EnvironmentPanel({ eid, meta, frame }: { eid: string; meta: any; frame: any }) {
  const { can } = useAuth();
  const cfg = frame?.environment?.configured;
  const [d, setD] = useState<Record<string, any>>({});
  const [err, setErr] = useState<ApiError | null>(null); const [ok, setOk] = useState<string | null>(null);
  const [tc, setTc] = useState(2);
  const lim = meta?.environment_limits ?? {};
  const v = (k: string) => d[k] ?? cfg?.[k] ?? "";
  if (!can("environment.control")) return <Panel title="Environment"><Empty>Requires environment.control.</Empty></Panel>;
  return (
    <Panel title={`Synthetic environment ${frame?.environment ? `(revision ${frame.environment.revision})` : ""}`}>
      {!cfg ? <Empty>Configured environment is controller reference data; waiting for frames.</Empty> : <>
        <div className="grid g3">
          {Object.entries(lim).map(([k, [lo, hi]]: any) => <Field key={k} label={`${k} [${lo}–${hi}]`}><input type="number" min={lo} max={hi} step="any" value={v(k)} onChange={(e) => setD({ ...d, [k]: e.target.value === "" ? undefined : +e.target.value })} /></Field>)}
          <Field label="turbulence"><select value={v("turbulence")} onChange={(e) => setD({ ...d, turbulence: e.target.value })}>{meta?.turbulence_levels?.map((x: string) => <option key={x}>{x}</option>)}</select></Field>
          <Field label="precipitation"><select value={v("precipitation")} onChange={(e) => setD({ ...d, precipitation: e.target.value })}>{meta?.precipitation_levels?.map((x: string) => <option key={x}>{x}</option>)}</select></Field>
          <Field label="terrain (fixed per run)"><input value={cfg.terrain} disabled title="Terrain is fixed for the duration of an experiment" /></Field>
        </div>
        <div className="row" style={{ marginTop: 6 }}>
          <Btn variant="primary" reason={Object.keys(d).filter((k) => d[k] !== undefined).length ? null : "No changes entered"} onClick={async () => {
            setErr(null); setOk(null);
            const changes = Object.fromEntries(Object.entries(d).filter(([, x]) => x !== undefined));
            try { const r = await api(`/api/experiments/${eid}/environment`, { body: { changes } }); setOk(`Applied (revision ${r.revision}).`); setD({}); } catch (e) { setErr(e as ApiError); }
          }}>Apply environment changes</Btn>
          <Btn onClick={() => setD({})} reason={Object.keys(d).length ? null : "Nothing to discard"}>Discard</Btn>
          <span className="grow" />
          <Field label="Synthetic civil traffic (0–12)"><input type="number" min={0} max={12} value={tc} onChange={(e) => setTc(+e.target.value)} style={{ width: 80 }} /></Field>
          <Btn onClick={async () => { try { await api(`/api/experiments/${eid}/traffic`, { body: { count: tc } }); setOk(`Traffic set to ${tc}.`); } catch (e) { setErr(e as ApiError); } }}>Set traffic</Btn>
        </div>
        {ok && <div className="banner">{ok}</div>}<ErrorBox error={err} />
      </>}
    </Panel>
  );
}
