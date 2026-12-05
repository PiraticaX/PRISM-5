import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { LineChart } from "../components/charts";
import { SensorDataPanel } from "../components/sensordata";
import { useAuth } from "../auth/AuthContext";
import { Empty, ErrorBox, Json, KV, PageHead, Panel, Table, Tabs, Tag } from "../components/ui";
import { useLive } from "../hooks/LiveContext";
import { useApi } from "../hooks/useApi";

const TABS = ["Summary", "Payload", "Metadata", "Timing", "Validation", "Processing", "Calibration", "Lineage", "Source history", "Advisories", "Raw"];

/** Data Inspector: per-observation forensic view. Non-valid records require data.view.invalid (enforced by the server). */
export function Inspector() {
  const { eid: attached, frame } = useLive();
  const { can } = useAuth();
  const [sp] = useSearchParams();
  const exps = useApi<any[]>("/api/experiments?limit=100");
  const [eid, setEid] = useState<string>(sp.get("exp") ?? attached ?? "");
  const [source, setSource] = useState(sp.get("source") ?? "");
  const [validity, setValidity] = useState("");
  const vs = useApi<string[]>("/api/data/validity-states");
  const list = useApi<any[]>(eid ? `/api/experiments/${eid}/observations?limit=500${source ? `&source_id=${source}` : ""}${validity ? `&validity=${validity}` : ""}` : null);
  const [oid, setOid] = useState<string | null>(null);
  const [tab, setTab] = useState("Summary");
  useEffect(() => { if (!eid && attached) setEid(attached); }, [attached, eid]);
  const latest = eid === attached ? (frame?.sources ?? []).filter((s: any) => s.observation_id && (!source || s.id === source)).map((s: any) => ({ observation_id: s.observation_id, source_id: s.id, validity: s.status, measurement_time: s.since_s, latest: true })) : [];
  const rows = [...(list.data ?? []), ...(validity && validity !== "VALID" ? [] : latest)];
  return (
    <div>
      <PageHead title="Data Inspector" sub="Inspect individual synthetic observations: payload, metadata, timing, validation outcome, processing history, calibration, lineage and related advisories. Retained records are quarantined non-valid records plus the live ring of latest records." />
      <div className="row" style={{ marginBottom: 10 }}>
        <select value={eid} onChange={(e) => { setEid(e.target.value); setOid(null); }} aria-label="Experiment"><option value="">Select experiment…</option>{exps.data?.map((x) => <option key={x.id} value={x.id}>{x.id} · {x.status} · {x.title ?? ""}</option>)}</select>
        <input placeholder="Source ID (optional)" value={source} onChange={(e) => setSource(e.target.value)} aria-label="Source filter" />
        <div className="chip-row" role="group" aria-label="Validity filter">
          <button className={`btn sm ${validity === "" ? "on" : ""}`} onClick={() => setValidity("")}>All</button>
          {vs.data?.map((v) => <button key={v} className={`btn sm ${validity === v ? "on" : ""}`} onClick={() => setValidity(v)} disabled={v !== "VALID" && v !== "DEGRADED" && !can("data.view.invalid")} title={v !== "VALID" && v !== "DEGRADED" && !can("data.view.invalid") ? "Requires data.view.invalid" : undefined}><Tag s={v} /></button>)}
        </div>
      </div>
      {!eid ? <Empty>Select an experiment.</Empty> : <div className="grid" style={{ gridTemplateColumns: "minmax(0,1fr) minmax(0,1.5fr)" }}>
        <Panel title={`Observations (${rows.length})`} flush>
          <ErrorBox error={list.error} />
          <Table rows={list.data ? rows : null} onRow={(r) => setOid(r.observation_id)} sel={oid} keyf={(r) => r.observation_id + (r.latest ? "L" : "")} max={640} empty={validity ? `No retained ${validity} records for this filter. States like ESTIMATED/PREDICTED apply to derived values, not raw observations.` : "No retained records."}
            cols={[{ k: "observation_id", h: "Observation", r: (r) => <span className="mono small">{r.observation_id}</span> }, { k: "source_id", h: "Source" }, { k: "validity", h: "Validity", r: (r) => <Tag s={r.validity} /> },
              { k: "measurement_time", h: "t s", num: true, r: (r) => r.measurement_time?.toFixed?.(1) }, { k: "retained_reason", h: "Kept as", r: (r) => r.latest ? "latest" : r.retained_reason }]} />
        </Panel>
        <Panel title={oid ?? "Observation"}>{oid ? <><Tabs tabs={TABS} value={tab} onChange={setTab} /><div style={{ marginTop: 8 }}><Obs eid={eid} oid={oid} tab={tab} /></div></> : <Empty>Select an observation.</Empty>}</Panel>
      </div>}
      {eid && <div style={{ marginTop: 12 }}><SensorDataPanel eid={eid} /></div>}
    </div>
  );
}

function Obs({ eid, oid, tab }: { eid: string; oid: string; tab: string }) {
  const o = useApi<any>(`/api/experiments/${eid}/observations/${oid}`);
  const x = o.data;
  const hist = useApi<any>(tab === "Source history" && x ? `/api/experiments/${eid}/sources/${x.source_id}/history` : null);
  const rec = useApi<any[]>(tab === "Advisories" ? `/api/experiments/${eid}/receipts` : null);
  if (o.error) return <ErrorBox error={o.error} />;
  if (!x) return <Empty>Loading…</Empty>;
  switch (tab) {
    case "Summary": return <KV rows={[["Source", x.source_id], ["Validity", <Tag s={x.validity} />], ["Accepted", x.accepted ? "yes" : "no (quarantined)"], ["Value", x.payload?.value == null ? <Tag s="UNAVAILABLE" /> : `${x.payload.value} ${x.unit}`], ["Data type", "SIMULATED_OBSERVATION (synthetic)"], ["Rejection reasons", x.rejection_reasons?.join(", ") || "none"], ["Quality flags", x.quality_flags?.join(", ") || "none"]]} />;
    case "Payload": return <><Json v={x.payload} /><div className="small muted">Payload reference: {x.payload_reference ?? "inline"}</div></>;
    case "Metadata": return <KV rows={[["Observation ID", x.observation_id], ["Experiment", x.experiment_id], ["Schema version", x.schema_version], ["Source type", x.source_type], ["Unit", x.unit], ["Coordinate frame", x.coordinate_frame ?? "—"]]} />;
    case "Timing": return <KV rows={[["Sequence number", x.sequence_number], ["Measurement time (sim s)", x.measurement_time], ["Received at (sim s)", x.received_at], ["Transit delay", x.received_at != null && x.measurement_time != null ? `${(x.received_at - x.measurement_time).toFixed(2)} s` : "—"], ["Stored", x.created_at ?? "ring buffer (not persisted)"]]} />;
    case "Validation": return <KV rows={[["Outcome", <Tag s={x.validity} />], ["Accepted", String(x.accepted)], ["Rejection reasons", x.rejection_reasons?.length ? x.rejection_reasons.join(", ") : "none"], ["Quality flags", x.quality_flags?.length ? x.quality_flags.join(", ") : "none"]]} />;
    case "Processing": return <Table rows={x.processing_history.map((p: any, i: number) => ({ id: String(i), ...p }))} cols={[{ k: "step", h: "Step" }, { k: "result", h: "Result", r: (r) => r.result ? <Tag s={r.result === "pass" ? "PASS" : r.result === "fail" ? "FAIL" : r.result} label={r.result} /> : "—" }, { k: "by", h: "By" }, { k: "method", h: "Method" }, { k: "at", h: "At (sim s)" }]} />;
    case "Calibration": return <KV rows={[["Calibration reference", x.calibration_reference ?? <Tag s="UNCALIBRATED" label="NONE" />], ["Uncertainty reference", x.uncertainty_reference ?? x.uncertainty?.reference ?? "—"]]} />;
    case "Lineage": return <KV rows={[["Generated by", "GRAM-1 fictional model → synthetic source model"], ["Source", x.source_id], ["Ingest", "prism-ingest-validator 1.0.0"], ["Experiment", x.experiment_id], ["Retention", x.retained_reason === "quarantine" ? "Quarantined metadata in PostgreSQL" : "Live ring buffer; full record in the experiment recording"]]} />;
    case "Source history": return hist.error ? <ErrorBox error={hist.error} /> : hist.data ? <LineChart height={200} xLabel="sim s" yLabel={x.unit} series={[{ name: x.source_id, points: hist.data.points.map((p: any[]) => [p[0], p[2] === "VALID" || p[2] === "DEGRADED" ? p[1] : null]) }]} /> : <Empty>Loading (live runtime required)…</Empty>;
    case "Advisories": { const rel = (rec.data ?? []).filter((r) => JSON.stringify(r.evidence_ids ?? []).includes(x.observation_id) || r.title.includes(x.source_id) || JSON.stringify(r.missing_information ?? []).includes(x.source_id));
      return <Table rows={rec.data ? rel : null} keyf={(r) => r.receipt_id} empty="No advisories reference this observation or source." cols={[{ k: "receipt_id", h: "Receipt" }, { k: "severity", h: "Sev", r: (r) => <Tag s={r.severity} /> }, { k: "title", h: "Title" }]} />; }
    case "Raw": return <Json v={x} max={560} />;
  }
  return null;
}
