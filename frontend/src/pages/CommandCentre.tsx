import { useNavigate } from "react-router-dom";
import { fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { LineChart } from "../components/charts";
import { ExpState, Lifecycle, NewExperiment } from "../components/exp";
import { Btn, ErrorBox, KV, PageHead, Panel, Stat, Table, Tag } from "../components/ui";
import { useLive } from "../hooks/LiveContext";
import { useApi } from "../hooks/useApi";

export function CommandCentre() {
  const { user, can } = useAuth();
  const { eid, setEid, frame } = useLive();
  const nav = useNavigate();
  const st = useApi<any>("/api/system/status", 5000);
  const hist = useApi<any[]>("/api/system/health-history?limit=240", 30000);
  const exps = useApi<any[]>("/api/experiments?limit=30", 4000);
  const usage = useApi<any>("/api/system/storage-usage", 60000);
  const s = st.data;
  const active = (exps.data ?? []).filter((e) => ["RUNNING", "PAUSED", "INITIALISED", "STOPPING"].includes(e.status));
  const cur = (exps.data ?? []).find((e) => e.id === eid);
  return (
    <div>
      <PageHead title="Engineering Command Centre" sub={<>Workspace <b>{user?.session.workspace_id}</b> · {user?.role_display}. Live laboratory status, runs and services. All values are from the running backend; host metrics are MEASURED on this machine.</>}>
        <NewExperiment onCreated={(e) => { setEid(e.id); exps.reload(); }} />
      </PageHead>
      <ErrorBox error={st.error} what="System status" />
      <div className="grid g6" style={{ marginBottom: 10 }}>
        <Panel><Stat l="Preflight" v={<Tag s={s?.preflight.status ?? "…"} />} /></Panel>
        <Panel><Stat l="Active runs" v={s ? s.runtimes.length : "—"} /></Panel>
        <Panel><Stat l="API p95" v={fmt.num(s?.api.p95, 1)} unit="ms" /></Panel>
        <Panel><Stat l="DB latency" v={fmt.num(s?.database.latency_ms, 2)} unit="ms" /></Panel>
        <Panel><Stat l="Host CPU" v={fmt.num(s?.host.cpu_percent, 1)} unit="%" tag={<span className="small muted">MEASURED</span>} /></Panel>
        <Panel><Stat l="GPU" v={s?.host.gpu?.status === "UNAVAILABLE" ? <span title={s.host.gpu.reason}><Tag s="NOT_APPLICABLE" label="NOT DETECTED" /></span> : s?.host.gpu?.name ?? "—"} /></Panel>
      </div>
      <div className="grid g2">
        <Panel title="Attached run" actions={eid && <><Btn sm onClick={() => nav("/cockpit")}>Cockpit</Btn><Btn sm onClick={() => nav("/control")}>Control</Btn><Btn sm onClick={() => setEid(null)}>Detach</Btn></>}>
          {!eid ? <div className="muted">No run attached. Select one below or create a new experiment.</div> : (
            <div className="col">
              <KV rows={[["Experiment", <b>{eid}</b>], ["Title", cur?.title], ["State", <ExpState s={frame?.state ?? cur?.status} />], ["Scenario", cur?.scenario_version_id],
                ["Sim time", frame ? `${fmt.simt(frame.sim_time_s)} / ${fmt.simt(frame.duration_s)}` : "—"], ["Model", frame ? `${frame.model.id} ${frame.model.version} (fictional)` : "—"],
                ["Quality", frame ? `${frame.quality.accepted}/${frame.quality.received} accepted · availability ${frame.quality.availability_pct.toFixed(1)}%` : "—"],
                ["Advisories", frame ? frame.advisories.length : "—"], ["Tick p95", frame ? `${frame.perf.tick_ms_p95.toFixed(2)} ms @ ${frame.perf.tick_hz} Hz · overruns ${frame.perf.overruns}` : "—"]]} />
              {cur && can("experiment.control") && <Lifecycle exp={{ id: cur.id, status: frame?.state ?? cur.status }} onChange={exps.reload} />}
            </div>
          )}
        </Panel>
        <Panel title="Services">
          {s && <KV rows={Object.entries(s.services).map(([k, v]): any[] => [k, String(v)]).concat(
            frame ? Object.entries(frame.services).map(([k, v]) => [`run: ${k}`, <Tag s={String(v)} />]) : [])} />}
          <div className="hr" />
          <div className="small muted">External AI services are not used. E-COP is a deterministic local rule engine.</div>
        </Panel>
        <Panel title={`Recent experiments (${exps.data?.length ?? "…"})`} className="span2" flush>
          <Table rows={exps.data} max={320} sel={eid}
            cols={[{ k: "id", h: "ID", r: (e) => <span className="mono">{e.id}</span> }, { k: "title", h: "Title" }, { k: "workspace_id", h: "Workspace" },
              { k: "scenario_version_id", h: "Scenario" }, { k: "status", h: "State", r: (e) => <ExpState s={e.status} /> },
              { k: "sim_time_s", h: "Sim time", num: true, r: (e) => fmt.simt(e.sim_time_s) }, { k: "created_at", h: "Created", r: (e) => fmt.time(e.created_at) },
              { k: "a", h: "", r: (e) => <Btn sm on={e.id === eid} onClick={() => setEid(e.id)}>{e.id === eid ? "Attached" : "Attach"}</Btn> }]} />
          {active.length > 0 && <div className="statusbar">Active runtimes: {active.map((a) => a.id).join(", ")}</div>}
        </Panel>
        <Panel title="Host resource history (MEASURED)">
          {hist.data && hist.data.length > 1 ? <LineChart height={160} xLabel="min ago" yLabel="%" series={[
            { name: "CPU %", points: hist.data.map((h, i) => [i - hist.data!.length + 1, h.cpu_percent]) },
            { name: "Memory %", points: hist.data.map((h, i) => [i - hist.data!.length + 1, h.memory_percent]) }]} /> : <div className="empty">Health sampler collects a record every 15 s; history appears after two samples.</div>}
          <div className="small muted">x-axis: sample index (15 s interval), latest at 0.</div>
        </Panel>
        <Panel title="Storage (MEASURED)">
          {usage.data && <KV rows={Object.entries(usage.data).map(([k, v]: any) => [k, fmt.bytes(v.bytes)])} />}
          {s && <><div className="hr" /><KV rows={[["Disk free", fmt.bytes(s.host.disk_free_mb * 1e6)], ["Disk total", fmt.bytes(s.host.disk_total_mb * 1e6)], ["Process RSS", `${s.host.process_rss_mb.toFixed(0)} MB`], ["Platform", s.host.platform], ["Build", `${s.versions.version} · ${s.versions.build_id}`], ["Profile", s.versions.profile]]} /></>}
        </Panel>
      </div>
    </div>
  );
}
