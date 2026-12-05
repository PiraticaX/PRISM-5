import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { DetachBtn } from "../components/Shell";
import { AdvisoryList, EcopPanel, EventLog, FlightCommand, QualitySummary, SourcesTable, SubsystemGrid } from "../components/live";
import { NoRun } from "../components/exp";
import { Empty, KV, Panel, Tag, Val } from "../components/ui";
import { useLive } from "../hooks/LiveContext";
import { useApi } from "../hooks/useApi";
import { Environment3D } from "../instruments/Environment3D";
import { Pfd } from "../instruments/Pfd";
import { LinkView, NavigationView, NoticesView, PILOT_WINDOWS, TerrainView, TimingView, TrafficView, WeatherView } from "../components/windows";

const TABS = ["FLIGHT", "NAV", "TERRAIN", "TRAFFIC", "WEATHER", "ENVIRONMENT", "SENSE", "HEALTH", "FUEL", "LINK", "NOTICES", "E-COP", "CONFIDENCE", "DATA", "SECURITY", "SYSTEM", "TIMING", "LOGS"];

export function Cockpit() {
  const { frame, eid } = useLive();
  return (
    <div style={{ margin: "-14px -16px -24px" }}>
      <div className="cockpit">
        <Panel title={<>PFD {frame && <Tag s={frame.state} />}</>} className="pfd" actions={<DetachBtn view="pfd" />} flush><Pfd frame={frame} /></Panel>
        <Panel title="Environment" actions={<DetachBtn view="environment" />} flush>{eid ? <Environment3D frame={frame} /> : <NoRun what="the environment view" />}</Panel>
        <Panel title="MFD" actions={<DetachBtn view="mfd" />} flush><Mfd /></Panel>
      </div>
      <WindowLauncher />
      <StatusStrip />
    </div>
  );
}

function WindowLauncher() {
  const { eid } = useLive();
  return (
    <div className="row" style={{ gap: 4, flexWrap: "wrap", padding: "4px 8px", borderTop: "1px solid var(--border)" }} data-testid="window-launcher">
      <span className="small muted">PILOT WINDOWS (12)</span>
      {PILOT_WINDOWS.map((w) => <button key={w.view} className="btn sm" title={`Open ${w.label} in its own window`}
        onClick={() => window.open(`/window/${w.view}${eid ? `?exp=${eid}` : ""}`, `prism-${w.view}`, "width=1100,height=760")}>{w.label} ⧉</button>)}
    </div>
  );
}

function StatusStrip() {
  const { frame, state, eid, rateHz } = useLive();
  const expected = frame?.perf?.tick_hz ?? 10;
  const slow = frame?.state === "RUNNING" && rateHz != null && rateHz < 0.6 * expected;
  return (
    <div className="statusbar" style={{ height: 28, alignItems: "center" }}>
      <span>RUN <b className="mono">{eid ?? "—"}</b></span><span>LINK <Tag s={state} /></span>
      <span>SIM {frame ? `${fmt.simt(frame.sim_time_s)} / ${fmt.simt(frame.duration_s)}` : "—"}</span>
      <span>ADVISORIES {frame?.advisories.length ?? "—"}</span>
      <span>AVAILABILITY {frame ? `${frame.quality.availability_pct.toFixed(1)}%` : "—"}</span>
      <span title="Frames received per second by this display (MEASURED in the browser)">DISPLAY {rateHz != null ? `${rateHz.toFixed(1)} Hz` : "—"} {slow && <Tag s="caution" label="BELOW EXPECTED RATE" />}</span>
      <span className="grow" /><span>SYNTHETIC LABORATORY DATA · GRAM-1 FICTIONAL MODEL · NOT FOR OPERATIONAL USE</span>
    </div>
  );
}

export function Mfd() {
  const [tab, setTab] = useState("FLIGHT");
  const { frame, eid } = useLive();
  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      <div className="mfd-tabs" role="tablist">{TABS.map((t) => <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "active" : ""} onClick={() => setTab(t)}>{t}</button>)}</div>
      <div style={{ padding: 10, overflow: "auto", flex: 1 }}>{!eid ? <NoRun what="the MFD" /> : !frame ? <Empty>Waiting for the first frame…</Empty> : <MfdTab tab={tab} frame={frame} eid={eid} />}</div>
    </div>
  );
}

function MfdTab({ tab, frame, eid }: { tab: string; frame: any; eid: string }) {
  const { events } = useLive();
  const { can } = useAuth();
  const nav = useNavigate();
  const I = frame.instruments, F = frame.fuel;
  switch (tab) {
    case "FLIGHT": return <div className="col">
      <div className="grid g2">
        <KV rows={Object.keys(I).map((k) => [k, <Val m={I[k]} d={k === "MACH" ? 3 : k === "IAS" || k === "ALT" || k === "VS" ? 0 : 1} />])} />
        <KV rows={Object.keys(I).map((k) => [`${k} source`, <span className="small">{I[k].sources?.join(" + ") ?? I[k].source_id ?? "—"} · {I[k].data_type}{I[k].flags?.length ? ` · ${I[k].flags.join(", ")}` : ""}</span>])} />
      </div>
      {can("flight.command") && <><div className="hr" /><FlightCommand eid={eid} frame={frame} /></>}
    </div>;
    case "NAV": return <NavigationView frame={frame} />;
    case "TERRAIN": return <TerrainView frame={frame} />;
    case "TRAFFIC": return <TrafficView frame={frame} />;
    case "WEATHER": return <WeatherView frame={frame} />;
    case "LINK": return <LinkView frame={frame} />;
    case "NOTICES": return <NoticesView frame={frame} />;
    case "TIMING": return <TimingView frame={frame} eid={eid} />;
    case "ENVIRONMENT": return <div className="col">
      <KV rows={Object.entries(frame.environment.observed ?? {}).map(([k, v]: any) => [k, <Val m={v} />])} />
      {frame.environment.configured && <><div className="hr" /><h4>Configured (controller reference)</h4><KV rows={Object.entries(frame.environment.configured).map(([k, v]) => [k, String(v)])} /></>}
      <div className="hr" /><h4>Sensed traffic tracks (neutral, civil, synthetic)</h4>
      <KV rows={(frame.traffic ?? []).map((t: any) => [t.track_id, `${t.alt_m != null ? `${(t.alt_m * 3.281).toFixed(0)} ft` : "altitude unknown"} · trk ${t.track_deg}° · ${t.ground_speed_kt} kt · ${t.status} · ${t.classification}`])} />
    </div>;
    case "SENSE": return <SourcesTable frame={frame} max={9999} onPick={() => nav("/sense")} />;
    case "HEALTH": return <div className="grid g2">
      <div><h4>Engine 1</h4><SubsystemGrid frame={frame} keys={["ENG-1.N1", "ENG-1.EGT", "ENG-1.OILP", "ENG-1.OILT", "ENG-1.VIB"]} /></div>
      <div><h4>Engine 2</h4><SubsystemGrid frame={frame} keys={["ENG-2.N1", "ENG-2.EGT", "ENG-2.OILP", "ENG-2.OILT", "ENG-2.VIB"]} /></div>
      <div><h4>Hydraulic</h4><SubsystemGrid frame={frame} keys={["HYD-A.P1", "HYD-A.P2", "HYD-A.QTY", "HYD-B.P1", "HYD-B.P2", "HYD-B.QTY"]} /></div>
      <div><h4>Electrical / structural</h4><SubsystemGrid frame={frame} keys={["ELEC.DCV", "ELEC.ACV", "ELEC.GEN1A", "ELEC.GEN2A", "ELEC.BATT", "STRUCT.NZ", "STRUCT.STRAIN"]} /></div>
      <div className="spanall"><h4>Research health model</h4><KV rows={[["Status", <Tag s={frame.health_model.status} />], ["Detail", frame.health_model.reason ?? frame.health_model.model ?? "—"]]} /></div>
    </div>;
    case "FUEL": return <div className="grid g2">
      <KV rows={[["Left tank", <Val m={F.tanks.L} d={0} />], ["Centre tank", <Val m={F.tanks.C} d={0} />], ["Right tank", <Val m={F.tanks.R} d={0} />], ["Total", <Val m={F.total} d={0} />],
        ["Flow engine 1", <Val m={F.flow["1"]} d={0} />], ["Flow engine 2", <Val m={F.flow["2"]} d={0} />], ["Total flow", <Val m={F.total_flow} d={0} />]]} />
      <KV rows={[["Endurance", <Val m={F.endurance} d={0} />], ["Basis", <span className="small">{F.endurance?.basis ?? "—"}</span>], ["At scenario end", <Val m={F.at_scenario_end} d={0} />], ["Basis", <span className="small">{F.at_scenario_end?.basis ?? "—"}</span>],
        ["Balance check", F.balance_check ? <span className="small">drop {F.balance_check.qty_drop_kg} kg vs flow {F.balance_check.flow_used_kg} kg over {F.balance_check.window_s} s → discrepancy {F.balance_check.discrepancy_kg} kg (σ {F.balance_check.sigma_kg}) · ESTIMATED</span> : "insufficient history"]]} />
    </div>;
    case "E-COP": return <EcopPanel eid={eid} />;
    case "CONFIDENCE": return <div className="col">
      <div className="small muted">Confidence is expressed through evidence: independent-check outcome, validity states, sensor uncertainty (σ) and availability. PRISM-LAB does not display unsupported confidence percentages.</div>
      <AdvisoryList eid={eid} advisories={frame.advisories} onOpen={(rid) => nav(`/trust?rid=${rid}`)} />
      <KV rows={Object.keys(I).map((k) => [k, <span className="small"><Tag s={I[k].validity} /> {I[k].sigma != null ? `σ ${I[k].sigma}` : ""} {I[k].sources ? `${I[k].sources.length} source(s)` : ""}</span>])} />
    </div>;
    case "DATA": return <div className="grid g2"><QualitySummary q={frame.quality} />
      <KV rows={[["Recording", frame.recording.enabled ? <Tag s="critical" label="● RECORDING" /> : <Tag s="NOT_RUN" label="OFF" />], ["Frames", `${frame.recording.frames_written}/${frame.recording.frames_expected} (${frame.recording.frame_completeness_pct.toFixed(1)}%)`],
        ["Observations written", frame.recording.records_written.observations], ["Events written", frame.recording.records_written.events],
        ["Write failures", JSON.stringify(frame.recording.write_failures)], ["Blob bytes", Object.entries(frame.recording.blob_bytes).map(([k, v]: any) => `${k} ${fmt.bytes(v)}`).join(" · ")]]} /></div>;
    case "SECURITY": return <Security frame={frame} canCrypto={can("crypto.view")} />;
    case "SYSTEM": return <KV rows={[["Tick rate", `${frame.perf.tick_hz} Hz`], ["Tick mean / p95", `${frame.perf.tick_ms_mean.toFixed(2)} / ${frame.perf.tick_ms_p95.toFixed(2)} ms`], ["Jitter p95", `${frame.perf.jitter_ms_p95.toFixed(2)} ms`],
      ["Overruns", frame.perf.overruns], ["Subscribers", frame.perf.subscribers], ["Hub dropped frames", frame.perf.hub_dropped], ["Host CPU (MEASURED)", `${frame.perf.host_cpu_pct}%`], ["Process RSS (MEASURED)", `${frame.perf.process_rss_mb.toFixed(0)} MB`],
      ...Object.entries(frame.services).map(([k, v]) => [`Service ${k}`, <Tag s={String(v)} />] as [string, any]), ["Model", `${frame.model.id} ${frame.model.version}`]]} />;
    case "LOGS": return <EventLog events={events} max={9999} />;
  }
  return null;
}

function Security({ frame, canCrypto }: { frame: any; canCrypto: boolean }) {
  const info = useApi<any>(canCrypto ? "/api/crypto/info" : null);
  return <div className="col">
    <KV rows={[["Record authentication failures", frame.quality.auth_failures], ["Crypto service", <Tag s={frame.services.crypto} />], ["Signing", "Recording manifests and evidence packages are signed with the laboratory ML-DSA-65 key (FIPS 204)."]]} />
    {info.data && <KV rows={[["Implementation", info.data.implementation], ["Supported", info.data.algorithms.filter((a: any) => a.supported).map((a: any) => `${a.algorithm}-${a.parameter_set}`).join(", ")],
      ["Not supported", info.data.algorithms.filter((a: any) => !a.supported).map((a: any) => `${a.algorithm}-${a.parameter_set}`).join(", ") || "—"]]} />}
    <div className="small muted">Laboratory cryptographic tests demonstrate algorithm function only; they do not establish accreditation or certification.</div>
  </div>;
}

export function PfdWindow() { const { frame } = useLive(); return <Pfd frame={frame} />; }
export function EnvWindow() { const { frame, eid } = useLive(); return eid ? <Environment3D frame={frame} /> : <NoRun />; }
export function MfdWindow() { return <Mfd />; }
