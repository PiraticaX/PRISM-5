import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { ExpState, Lifecycle, NewExperiment } from "../components/exp";
import { Btn, Empty, ErrorBox, Field, Json, KV, Modal, PageHead, Panel, Table, Tabs, Tag } from "../components/ui";
import { useLive } from "../hooks/LiveContext";
import { useApi } from "../hooks/useApi";

export function Experiments() {
  const [tab, setTab] = useState("runs");
  return (
    <div>
      <PageHead title="Experiment Registry" sub="Every run is reproducible from its scenario revision, configuration hash, seed and model versions. Scenario revisions are immutable once approved." />
      <Tabs tabs={[["runs", "Experiments"], ["compare", "Compare runs"], ["scenarios", "Scenarios"]]} value={tab} onChange={setTab} />
      <div style={{ marginTop: 10 }}>{tab === "runs" ? <Runs /> : tab === "compare" ? <Compare /> : <Scenarios />}</div>
    </div>
  );
}

function Runs() {
  const { setEid, eid } = useLive();
  const [status, setStatus] = useState(""); const [ws, setWs] = useState(""); const [q, setQ] = useState("");
  const list = useApi<any[]>(`/api/experiments?limit=300${status ? `&status=${status}` : ""}${ws ? `&workspace_id=${ws}` : ""}`, 5000);
  const [sel, setSel] = useState<string | null>(eid);
  const rows = (list.data ?? []).filter((e) => !q || `${e.id} ${e.title} ${e.scenario_version_id}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="grid" style={{ gridTemplateColumns: "minmax(0,1.1fr) minmax(0,1fr)" }}>
      <Panel title={`Runs (${rows.length})`} actions={<NewExperiment onCreated={(e) => { setSel(e.id); setEid(e.id); list.reload(); }} />} flush>
        <div className="row" style={{ padding: 8 }}>
          <input placeholder="Search ID / title / scenario" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search" />
          <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="State filter"><option value="">All states</option>
            {["CREATED", "VALIDATED", "INITIALISED", "RUNNING", "PAUSED", "STOPPING", "COMPLETED", "FAILED", "ARCHIVED"].map((s) => <option key={s}>{s}</option>)}</select>
          <select value={ws} onChange={(e) => setWs(e.target.value)} aria-label="Workspace filter"><option value="">All workspaces</option>{["WS-DEMO", "WS-TEST", "WS-RESEARCH"].map((s) => <option key={s}>{s}</option>)}</select>
        </div>
        <ErrorBox error={list.error} />
        <Table rows={list.data ? rows : null} sel={sel} onRow={(e) => setSel(e.id)} max={640}
          cols={[{ k: "id", h: "ID", r: (e) => <span className="mono">{e.id}</span> }, { k: "title", h: "Title" }, { k: "workspace_id", h: "WS" },
            { k: "status", h: "State", r: (e) => <ExpState s={e.status} /> }, { k: "review_status", h: "Review" }, { k: "created_at", h: "Created", r: (e) => fmt.time(e.created_at) }]} />
      </Panel>
      {sel ? <Detail eid={sel} onChange={list.reload} /> : <Panel title="Detail"><Empty>Select an experiment.</Empty></Panel>}
    </div>
  );
}

function Detail({ eid, onChange }: { eid: string; onChange: () => void }) {
  const { can } = useAuth();
  const live = useLive();
  const nav = useNavigate();
  const e = useApi<any>(`/api/experiments/${eid}`, 3000);
  const [tab, setTab] = useState("summary");
  const ev = useApi<any[]>(tab === "events" ? `/api/experiments/${eid}/events?limit=500` : null);
  const bm = useApi<any[]>(tab === "bookmarks" ? `/api/experiments/${eid}/bookmarks` : null);
  const fr = useApi<any[]>(tab === "faults" && can("truth.view") ? `/api/experiments/${eid}/fault-results` : null);
  const [gen, setGen] = useState<any>(null); const [gerr, setGerr] = useState<ApiError | null>(null);
  const x = e.data;
  if (e.error) return <Panel title={eid}><ErrorBox error={e.error} /></Panel>;
  if (!x) return <Panel title={eid}><Empty>Loading…</Empty></Panel>;
  const done = ["COMPLETED", "FAILED", "ARCHIVED"].includes(x.status);
  return (
    <Panel title={<>{x.id} <ExpState s={x.status} /></>} actions={<>
      <Btn sm on={live.eid === x.id} onClick={() => live.setEid(x.id)}>{live.eid === x.id ? "Attached" : "Attach"}</Btn>
      <Btn sm onClick={() => { live.setEid(x.id); nav("/replay"); }} reason={x.recording_enabled ? null : "Recording was disabled for this run"}>Replay</Btn>
    </>}>
      <Lifecycle exp={x} onChange={() => { e.reload(); onChange(); }} />
      <div className="hr" />
      <Tabs tabs={["summary", "results", "configuration", "events", "bookmarks", "faults", "evidence"]} value={tab} onChange={setTab} />
      <div style={{ marginTop: 8 }}>
        {tab === "summary" && <KV rows={[["Title", x.title], ["Workspace", x.workspace_id], ["Scenario revision", x.scenario_version_id], ["Owner", x.owner_id],
          ["Created", fmt.time(x.created_at)], ["Started", fmt.time(x.started_at)], ["Ended", fmt.time(x.ended_at)], ["Sim time", `${fmt.simt(x.sim_time_s)} / ${fmt.simt(x.duration_s)}`],
          ["Seed", x.seed], ["Config SHA-384", <code className="small">{x.config_hash}</code>], ["Application", `${x.application_version} · ${x.build_id}`],
          ["Model versions", <Json v={x.model_versions} max={140} />], ["Recording", x.recording_enabled ? "enabled" : "disabled"], ["Runtime", x.runtime_attached ? x.runtime_state : "not attached"],
          ["Parent run", x.parent_experiment_id], ["Failure reason", x.failure_reason ? <Tag s="FAILED" label={x.failure_reason} /> : "—"], ["Review", x.review_status],
          ["Limitations", <ul style={{ margin: 0, paddingLeft: 16 }}>{x.limitations.map((l: string) => <li key={l}>{l}</li>)}</ul>]]} />}
        {tab === "results" && (Object.keys(x.results ?? {}).length ? <Json v={x.results} max={520} /> : <Empty>Results are written when the run completes.</Empty>)}
        {tab === "configuration" && <Json v={x.config} max={520} />}
        {tab === "events" && <Table rows={ev.data} max={480} keyf={(r) => String(r.id)} cols={[{ k: "sim_time_s", h: "t (s)", num: true, r: (r) => r.sim_time_s?.toFixed(1) }, { k: "layer", h: "Layer" }, { k: "kind", h: "Kind" }, { k: "severity", h: "Sev", r: (r) => <Tag s={r.severity} /> }, { k: "message", h: "Message" }]} />}
        {tab === "bookmarks" && <Table rows={bm.data} keyf={(r) => String(r.id)} empty="No bookmarks." cols={[{ k: "sim_time_s", h: "t (s)", num: true }, { k: "label", h: "Label" }, { k: "created_by", h: "By" }, { k: "created_at", h: "At", r: (r) => fmt.time(r.created_at) }]} />}
        {tab === "faults" && (!can("truth.view") ? <Empty>Fault-test labels are controller truth and are not visible to your role.</Empty> :
          <Table rows={fr.data} empty="No laboratory fault tests in this run." cols={[{ k: "test_case_id", h: "Case" }, { k: "target", h: "Target" }, { k: "intensity_pct", h: "%", num: true }, { k: "status", h: "Status" }, { k: "affected_records", h: "Affected", num: true }, { k: "detected_records", h: "Detected", num: true }, { k: "detection", h: "Detection" }]} />)}
        {tab === "evidence" && <div className="col">
          <div className="small muted">An evidence package contains the configuration, results, receipts, events, audit extract, recording manifest, limitations and a SHA-384 manifest signed with the laboratory ML-DSA-65 key (public key only included).</div>
          <Btn variant="primary" reason={!can("report.generate") ? "Requires permission report.generate" : !done ? `Only completed, failed or archived runs can be packaged (state ${x.status}).` : null}
            onClick={async () => { setGerr(null); try { setGen(await api("/api/reports/evidence-packages", { body: { experiment_id: x.id } })); } catch (er) { setGerr(er as ApiError); } }}>Generate evidence package</Btn>
          <ErrorBox error={gerr} />
          {gen && <div className="banner">Package {gen.id} created ({fmt.bytes(gen.size_bytes)}). <a href="/reports">Open Reports</a></div>}
        </div>}
      </div>
    </Panel>
  );
}

function Scenarios() {
  const { can, user } = useAuth();
  const list = useApi<any[]>("/api/scenarios");
  const [sel, setSel] = useState<any>(null);
  const [create, setCreate] = useState(false);
  return (
    <div className="grid" style={{ gridTemplateColumns: "minmax(0,1fr) minmax(0,1.2fr)" }}>
      <Panel title="Scenarios" actions={<Btn sm variant="primary" reason={can("scenario.edit") ? null : "Requires permission scenario.edit"} onClick={() => setCreate(true)}>New scenario</Btn>} flush>
        <ErrorBox error={list.error} />
        <Table rows={list.data} onRow={setSel} sel={sel?.id} cols={[{ k: "id", h: "ID" }, { k: "name", h: "Name" }, { k: "workspace_id", h: "WS" },
          { k: "v", h: "Revisions", r: (s) => <div className="chip-row">{s.versions.map((v: any) => <Tag key={v.id} s={v.status} label={`R${v.revision} ${v.status}`} />)}</div> }]} />
      </Panel>
      {sel ? <ScenarioDetail s={sel} onChange={async () => { await list.reload(); }} /> : <Panel title="Scenario"><Empty>Select a scenario.</Empty></Panel>}
      {create && <CreateScenario ws={user?.workspaces ?? []} base={list.data ?? []} onClose={() => setCreate(false)} onDone={() => { setCreate(false); list.reload(); }} />}
    </div>
  );
}

function CreateScenario({ ws, base, onClose, onDone }: { ws: string[]; base: any[]; onClose: () => void; onDone: () => void }) {
  const [name, setName] = useState(""); const [desc, setDesc] = useState(""); const [w, setW] = useState(ws.includes("WS-TEST") ? "WS-TEST" : ws[0]); const [b, setB] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  return (
    <Modal title="New scenario" onClose={onClose}>
      <div className="col">
        <Field label="Name"><input value={name} onChange={(e) => setName(e.target.value)} minLength={3} maxLength={128} /></Field>
        <Field label="Description"><input value={desc} onChange={(e) => setDesc(e.target.value)} maxLength={2000} /></Field>
        <Field label="Workspace"><select value={w} onChange={(e) => setW(e.target.value)}>{ws.map((x) => <option key={x}>{x}</option>)}</select></Field>
        <Field label="Start from" hint="Copy of an existing revision, or the laboratory default configuration."><select value={b} onChange={(e) => setB(e.target.value)}><option value="">Default configuration</option>
          {base.flatMap((s) => s.versions.map((v: any) => <option key={v.id} value={v.id}>{v.id} ({v.status})</option>))}</select></Field>
        <ErrorBox error={err} />
        <Btn variant="primary" reason={name.length >= 3 ? null : "Name needs at least 3 characters"} onClick={async () => {
          try { await api("/api/scenarios", { body: { name, description: desc, workspace_id: w, base_version_id: b || null } }); onDone(); } catch (e) { setErr(e as ApiError); }
        }}>Create draft</Btn>
      </div>
    </Modal>
  );
}

function ScenarioDetail({ s, onChange }: { s: any; onChange: () => void }) {
  const { can, user } = useAuth();
  const [vid, setVid] = useState(s.versions[s.versions.length - 1]?.id);
  const v = useApi<any>(vid ? `/api/scenario-versions/${vid}` : null);
  const [edit, setEdit] = useState<string | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const act = async (fn: () => Promise<any>) => { setErr(null); try { await fn(); await v.reload(); onChange(); } catch (e) { setErr(e as ApiError); } };
  const x = v.data;
  return (
    <Panel title={`${s.name}`} actions={<select value={vid} onChange={(e) => setVid(e.target.value)} aria-label="Revision">{s.versions.map((r: any) => <option key={r.id} value={r.id}>{r.id} · {r.status}</option>)}</select>}>
      {x && <div className="col">
        <KV rows={[["Status", <Tag s={x.status} />], ["Config SHA-384", <code className="small">{x.config_hash}</code>], ["Author", x.author_id], ["Approved by", x.approved_by ?? "—"],
          ["Validation", x.validation_report?.valid ? <Tag s="PASS" /> : <Tag s="FAIL" label={`${x.validation_report?.errors?.length ?? "?"} errors`} />]]} />
        {x.validation_report?.errors?.length > 0 && <div className="err"><b>Validation errors</b><ul>{x.validation_report.errors.map((e: string) => <li key={e}>{e}</li>)}</ul></div>}
        {x.validation_report?.warnings?.length > 0 && <div className="banner caution"><ul style={{ margin: 0 }}>{x.validation_report.warnings.map((e: string) => <li key={e}>{e}</li>)}</ul></div>}
        <div className="row">
          <Btn sm reason={!can("scenario.edit") ? "Requires scenario.edit" : x.status !== "draft" ? "Only drafts are validated" : null} onClick={() => act(() => api(`/api/scenario-versions/${x.id}/validate`, { method: "POST" }))}>Validate</Btn>
          <Btn sm reason={!can("scenario.approve") ? "Requires scenario.approve (reviewer)" : x.status !== "validated" ? "Only validated revisions can be approved" : x.author_id === user?.id ? "Separation of duties: authors cannot approve their own revision" : null}
            confirm="Approve this revision? Approved revisions are immutable." onClick={() => act(() => api(`/api/scenario-versions/${x.id}/approve`, { body: { reason: "Approved in Experiment Registry" } }))}>Approve</Btn>
          <Btn sm reason={!can("scenario.edit") ? "Requires scenario.edit" : typeof x.config.planned_faults === "string" ? "Configuration contains restricted sections" : null} onClick={() => setEdit(JSON.stringify(x.config, null, 2))}>New revision from this…</Btn>
        </div>
        <ErrorBox error={err} />
        <Json v={x.config} max={420} />
      </div>}
      {edit != null && <Modal title={`New revision of ${s.id}`} onClose={() => setEdit(null)} wide>
        <div className="col">
          <div className="small muted">Edit the configuration JSON. It is stored exactly as entered and validated; invalid configurations are reported, never silently repaired.</div>
          <textarea value={edit} onChange={(e) => setEdit(e.target.value)} style={{ minHeight: 420 }} aria-label="Scenario configuration JSON" />
          <ErrorBox error={err} />
          <Btn variant="primary" onClick={() => act(async () => {
            let cfg; try { cfg = JSON.parse(edit); } catch (e: any) { throw new ApiError(0, "JSON_PARSE", e.message); }
            const r = await api(`/api/scenarios/${s.id}/versions`, { body: { config: cfg, parent_version_id: x.id } }); setVid(r.id); setEdit(null);
          })}>Save draft revision</Btn>
        </div>
      </Modal>}
    </Panel>
  );
}

/** Side-by-side comparison of two runs: reproducibility identity, quality, performance and outcomes. */
function Compare() {
  const list = useApi<any[]>("/api/experiments?limit=300");
  const [a, setA] = useState(""); const [b, setB] = useState("");
  const A = useApi<any>(a ? `/api/experiments/${a}` : null); const B = useApi<any>(b ? `/api/experiments/${b}` : null);
  const ra = useApi<any[]>(a ? `/api/experiments/${a}/receipts` : null); const rb = useApi<any[]>(b ? `/api/experiments/${b}/receipts` : null);
  const pick = (v: string, set: (x: string) => void, label: string) => <Field label={label}><select value={v} onChange={(e) => set(e.target.value)}><option value="">Select…</option>{list.data?.map((x) => <option key={x.id} value={x.id}>{x.id} · {x.status} · {x.title ?? ""}</option>)}</select></Field>;
  const g = (x: any, path: string) => path.split(".").reduce((o, k) => (o == null ? undefined : o[k]), x);
  const rows: [string, string, (v: any) => string][] = [
    ["Scenario revision", "scenario_version_id", String], ["Config SHA-384", "config_hash", (v) => (v ? `${String(v).slice(0, 24)}…` : "—")], ["Seed", "seed", String], ["Application", "application_version", String], ["Build", "build_id", String],
    ["Simulation model", "model_versions.simulation", String], ["Advisory rules", "model_versions.advisory_rules", String], ["Health model", "model_versions.health_model", String], ["State", "status", String],
    ["Sim time s", "results.sim_time_s", (v) => (v == null ? "—" : Number(v).toFixed(1))], ["Records received", "results.quality.received", String], ["Accepted", "results.quality.accepted", String], ["Rejected", "results.quality.rejected", String],
    ["Availability %", "results.quality.availability_pct", (v) => (v == null ? "—" : Number(v).toFixed(2))], ["Tick p95 ms", "results.perf.tick_ms_p95", (v) => (v == null ? "—" : Number(v).toFixed(2))], ["Overruns", "results.perf.overruns", String],
    ["Frames recorded", "results.recording.frames_written", String], ["Frame completeness %", "results.recording.frame_completeness_pct", (v) => (v == null ? "—" : Number(v).toFixed(1))], ["Receipts issued", "results.receipts_issued", String]];
  const fmtv = (f: (v: any) => string, v: any) => (v === undefined || v === null ? "—" : f(v));
  return (
    <div className="col">
      <div className="grid g2">{pick(a, setA, "Run A")}{pick(b, setB, "Run B")}</div>
      {A.data && B.data ? <Panel title="Comparison" flush>
        <Table rows={rows.map(([l, p, f]) => { const va = g(A.data, p), vb = g(B.data, p); return { id: l, l, va: fmtv(f, va), vb: fmtv(f, vb), same: JSON.stringify(va) === JSON.stringify(vb) }; }).concat([{ id: "rc", l: "Receipt types", va: [...new Set((ra.data ?? []).map((r) => r.advisory_type))].join(", ") || "—", vb: [...new Set((rb.data ?? []).map((r) => r.advisory_type))].join(", ") || "—", same: false }])}
          cols={[{ k: "l", h: "Property" }, { k: "va", h: a }, { k: "vb", h: b }, { k: "same", h: "", r: (r) => r.id === "rc" ? "" : r.same ? <Tag s="MATCH" label="SAME" /> : <Tag s="DEGRADED" label="DIFFERS" /> }]} />
        <div className="small muted" style={{ padding: 8 }}>Runs with the same scenario revision, configuration hash, seed and model versions are expected to reproduce the same simulated observations; host-dependent timing (tick latency) is MEASURED and varies.</div>
      </Panel> : <Empty>Select two experiments.</Empty>}
    </div>
  );
}
