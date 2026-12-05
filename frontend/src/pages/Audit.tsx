import { useState } from "react";
import { api, ApiError, download, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Btn, ErrorBox, Json, KV, Modal, PageHead, Panel, Table, Tabs, Tag } from "../components/ui";
import { useApi } from "../hooks/useApi";
import { VerifyPackage } from "./Reports";

export function Audit() {
  const { can } = useAuth();
  const [tab, setTab] = useState("trail");
  const [action, setAction] = useState(""); const [outcome, setOutcome] = useState(""); const [exp, setExp] = useState(""); const [actor, setActor] = useState("");
  const qs = new URLSearchParams({ limit: "500", ...(action && { action }), ...(outcome && { outcome }), ...(exp && { experiment_id: exp }), ...(actor && { actor_id: actor }) });
  const ev = useApi<any>(`/api/audit/events?${qs}`, 10000);
  const [ver, setVer] = useState<any>(null); const [err, setErr] = useState<ApiError | null>(null);
  const [sel, setSel] = useState<any>(null);
  const reps = useApi<any[]>(tab === "vault" && (can("report.view") || can("report.generate")) ? "/api/reports" : null);
  return (
    <div>
      <PageHead title="Audit & Evidence Vault" sub={<>Append-only audit trail: each event is SHA-384 hash-chained to its predecessor, and the database rejects UPDATE, DELETE and TRUNCATE on audit records. Scope: <b>{ev.data?.scope === "all" ? "all events" : "your own events"}</b>.</>}>
        <Btn reason={can("audit.view") ? null : "Requires audit.view"} onClick={async () => { setErr(null); try { setVer(await api("/api/audit/verify")); } catch (e) { setErr(e as ApiError); } }} testid="verify-chain">Verify hash chain</Btn>
        <Btn reason={can("audit.export") ? null : "Requires audit.export"} onClick={() => download(`/api/audit/export?fmt=json${exp ? `&experiment_id=${exp}` : ""}`, "audit.json")}>Export JSON</Btn>
        <Btn reason={can("audit.export") ? null : "Requires audit.export"} onClick={() => download(`/api/audit/export?fmt=csv${exp ? `&experiment_id=${exp}` : ""}`, "audit.csv")}>Export CSV</Btn>
      </PageHead>
      <ErrorBox error={err ?? ev.error} />
      {ver && <div className={`banner ${ver.intact ? "" : "critical"}`} style={{ marginBottom: 10 }} data-testid="chain-result">
        {ver.intact ? <Tag s="INTACT" label="CHAIN INTACT" /> : <Tag s="BROKEN" label="CHAIN BROKEN" />} {ver.checked} events checked{ver.broken_at ? ` · first break at ${ver.broken_at} (${ver.reason})` : ""}{ver.head_hash ? <> · head <code className="small">{String(ver.head_hash).slice(0, 32)}…</code></> : null}
      </div>}
      <Tabs tabs={[["trail", "Audit trail"], ["vault", "Evidence vault"]]} value={tab} onChange={setTab} />
      <div style={{ marginTop: 10 }}>
        {tab === "trail" && <Panel title={`Events (${ev.data?.events?.length ?? "…"})`} actions={<>
          <input placeholder="Action (e.g. fault.injected)" value={action} onChange={(e) => setAction(e.target.value)} aria-label="Action filter" />
          <input placeholder="Experiment ID" value={exp} onChange={(e) => setExp(e.target.value)} aria-label="Experiment filter" />
          <input placeholder="Actor ID" value={actor} onChange={(e) => setActor(e.target.value)} aria-label="Actor filter" />
          <select value={outcome} onChange={(e) => setOutcome(e.target.value)} aria-label="Outcome filter"><option value="">Any outcome</option>{["success", "failure", "denied"].map((o) => <option key={o}>{o}</option>)}</select></>} flush>
          <Table rows={ev.data?.events} onRow={setSel} keyf={(r) => String(r.seq)} max={640} cols={[{ k: "seq", h: "Seq", num: true }, { k: "event_time", h: "Time", r: (r) => fmt.time(r.event_time) }, { k: "actor_id", h: "Actor" }, { k: "actor_role", h: "Role" },
            { k: "action", h: "Action", r: (r) => <span className="mono small">{r.action}</span> }, { k: "resource_id", h: "Resource", r: (r) => <span className="small">{r.resource_type}:{r.resource_id ?? "—"}</span> },
            { k: "outcome", h: "Outcome", r: (r) => <Tag s={r.outcome === "success" ? "PASS" : r.outcome === "denied" ? "REJECTED" : "FAIL"} label={r.outcome} /> }, { k: "reason_code", h: "Reason" }]} />
        </Panel>}
        {tab === "vault" && <div className="grid g2">
          <Panel title="Evidence packages" flush><Table rows={reps.data} empty={can("report.view") || can("report.generate") ? "No packages yet." : "Requires report.view."} cols={[{ k: "id", h: "Package" }, { k: "experiment_id", h: "Experiment" }, { k: "sha384", h: "SHA-384", r: (r) => <code className="small">{r.sha384?.slice(0, 24)}…</code> },
            { k: "d", h: "", r: (r) => <Btn sm onClick={() => download(`/api/reports/${r.id}/download`, `${r.id}.zip`)}>Download</Btn> }]} /></Panel>
          <Panel title="Verify package integrity"><VerifyPackage /></Panel>
        </div>}
      </div>
      {sel && <Modal title={`Audit event ${sel.event_id ?? sel.seq}`} onClose={() => setSel(null)} wide>
        <KV rows={[["Sequence", sel.seq], ["Time", fmt.time(sel.event_time)], ["Actor", `${sel.actor_id} (${sel.actor_role}, ${sel.actor_kind})`], ["Workspace", sel.workspace_id], ["Action", sel.action], ["Resource", `${sel.resource_type}:${sel.resource_id ?? "—"}`],
          ["Outcome", sel.outcome], ["Reason code", sel.reason_code ?? "—"], ["Correlation ID", sel.correlation_id], ["Experiment", sel.experiment_id ?? "—"], ["Application version", sel.application_version],
          ["Previous hash", <code className="small">{sel.prev_hash}</code>], ["Record hash", <code className="small">{sel.record_hash}</code>]]} />
        <h4 style={{ marginTop: 8 }}>Detail</h4><Json v={sel.detail} max={260} />
      </Modal>}
    </div>
  );
}
