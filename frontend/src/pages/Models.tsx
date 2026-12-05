import { useState } from "react";
import { api, ApiError, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Btn, Empty, ErrorBox, Field, Json, KV, Modal, PageHead, Panel, Table, Tabs, Tag } from "../components/ui";
import { useApi } from "../hooks/useApi";

/** Governed model lifecycle: training dataset → review → candidate → evaluation gate → approval (not the creator) → audited activation.
 *  Models never update themselves online. */
export function Models() {
  const [tab, setTab] = useState("registry");
  const reg = useApi<any>("/api/models", 5000);
  return (
    <div>
      <PageHead title="AI/ML Registry" sub={reg.data?.policy ?? "Governed laboratory research models."} />
      <Tabs tabs={[["registry", "Models & versions"], ["datasets", "Training / evaluation datasets"]]} value={tab} onChange={setTab} />
      <div style={{ marginTop: 10 }}>{tab === "registry" ? <Registry reg={reg} /> : <TrainingSets />}</div>
    </div>
  );
}

function Registry({ reg }: { reg: any }) {
  const { can, user } = useAuth();
  const [vid, setVid] = useState<string | null>(null);
  const [cand, setCand] = useState(false);
  const v = useApi<any>(vid ? `/api/models/versions/${vid}` : null);
  const tds = useApi<any[]>("/api/models/training-datasets");
  const [err, setErr] = useState<ApiError | null>(null);
  const [evalDs, setEvalDs] = useState(""); const [findings, setFindings] = useState(""); const [reason, setReason] = useState("");
  const m = reg.data?.models?.[0];
  const x = v.data;
  const act = async (fn: () => Promise<any>) => { setErr(null); try { await fn(); await v.reload(); reg.reload(); } catch (e) { setErr(e as ApiError); } };
  const gate = reg.data?.evaluation_gate;
  return (
    <div className="grid" style={{ gridTemplateColumns: "minmax(0,1fr) minmax(0,1.3fr)" }}>
      <div className="col">
        {reg.data?.models?.map((mm: any) => (
          <Panel key={mm.id} title={<>{mm.name} {mm.active_version_id ? <Tag s="ACTIVE" label={`ACTIVE ${mm.active_version_id}`} /> : <Tag s="NOT_RUN" label="NO ACTIVE VERSION" />}</>}
            actions={<><Btn sm variant="primary" reason={can("model.train") ? null : "Requires model.train"} onClick={() => setCand(true)}>New candidate</Btn>
              <Btn sm variant="danger" reason={!can("model.activate") ? "Requires model.activate" : !mm.active_version_id ? "No active version" : null} confirm="Deactivate the active model? Health-model indications stop immediately." onClick={() => act(() => api("/api/models/deactivate", { method: "POST" }))}>Deactivate</Btn></>} flush>
            <div style={{ padding: 10 }}><KV rows={[["Purpose", mm.purpose], ["Intended use", mm.intended_use], ["Limitations", mm.limitations]]} /></div>
            <Table rows={mm.versions} onRow={(r) => setVid(r.id)} sel={vid} cols={[{ k: "id", h: "Version" }, { k: "architecture", h: "Architecture" }, { k: "status", h: "Status", r: (r) => <Tag s={r.status === "approved" ? "APPROVED" : r.status === "rejected" ? "REJECTED" : r.status === "archived" ? "ARCHIVED" : "candidate"} label={r.status} /> },
              { k: "is_active", h: "Active", r: (r) => r.is_active ? <Tag s="ACTIVE" /> : "—" }, { k: "created_at", h: "Created", r: (r) => fmt.time(r.created_at) }]} />
          </Panel>
        ))}
        {gate && <Panel title="Evaluation gate"><KV rows={[["Minimum recall", gate.min_recall], ["Maximum false-positive rate", gate.max_false_positive_rate], ["Maximum calibration error (ECE)", gate.max_calibration_error]]} /></Panel>}
      </div>
      <Panel title={vid ?? "Version"}>
        {!x ? <Empty>Select a model version.</Empty> : <div className="col">
          <KV rows={[["Status", <Tag s={x.status} />], ["Architecture", `${x.architecture} (${x.parameter_count} parameters)`], ["Training dataset", x.training_dataset_id ?? "—"], ["Evaluation dataset", x.evaluation_dataset_id ?? "—"],
            ["Artifact SHA-384", <code className="small">{x.artifact_sha384}</code>], ["Runtime", x.runtime_requirements], ["Created", `${fmt.time(x.created_at)} by ${x.created_by}`], ["Findings", x.findings ?? "—"]]} />
          <div className="row">
            <Field label="Evaluation dataset"><select value={evalDs} onChange={(e) => setEvalDs(e.target.value)}><option value="">Select…</option>{(tds.data ?? []).filter((t) => t.purpose === "evaluation").map((t) => <option key={t.id} value={t.id}>{t.id} · {t.review_status}</option>)}</select></Field>
            <Btn sm reason={!can("model.evaluate") ? "Requires model.evaluate" : !evalDs ? "Select an independent evaluation dataset" : !["candidate", "evaluated"].includes(x.status) ? `Not evaluable in status ${x.status}` : null} onClick={() => act(() => api(`/api/models/versions/${x.id}/evaluate`, { body: { evaluation_dataset_id: evalDs } }))}>Evaluate</Btn>
          </div>
          <div className="row">
            <input className="grow" placeholder="Findings for the reviewer" value={findings} onChange={(e) => setFindings(e.target.value)} maxLength={4000} aria-label="Findings" />
            <Btn sm reason={!can("model.evaluate") ? "Requires model.evaluate" : x.status !== "evaluated" ? "Must be evaluated with a passing gate first" : null} onClick={() => act(() => api(`/api/models/versions/${x.id}/request-approval`, { body: { findings } }))}>Request approval</Btn>
          </div>
          <div className="row">
            <input className="grow" placeholder="Decision reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} aria-label="Decision reason" />
            <Btn sm variant="primary" reason={!can("model.approve") ? "Requires model.approve (reviewer)" : x.status !== "approval_requested" ? "No approval request pending" : x.created_by === user?.id ? "Creators cannot approve their own model" : null} onClick={() => act(() => api(`/api/models/versions/${x.id}/decision`, { body: { decision: "approved", reason } }))}>Approve</Btn>
            <Btn sm variant="danger" reason={!can("model.approve") ? "Requires model.approve" : x.status !== "approval_requested" ? "No approval request pending" : null} confirm="Reject this model version?" onClick={() => act(() => api(`/api/models/versions/${x.id}/decision`, { body: { decision: "rejected", reason } }))}>Reject</Btn>
          </div>
          <div className="row">
            <Btn sm variant="primary" reason={!can("model.activate") ? "Requires model.activate" : x.status !== "approved" ? "Only approved versions can be activated" : x.is_active ? "Already active" : null} confirm="Activate this version? Its indications will appear as HEALTH_MODEL_INDICATION advisories in new frames." onClick={() => act(() => api(`/api/models/versions/${x.id}/activate`, { body: { rollback: false } }))}>Activate</Btn>
            <Btn sm reason={!can("model.activate") ? "Requires model.activate" : x.is_active ? "Deactivate before archiving" : x.status === "archived" ? "Already archived" : null} confirm="Archive this version?" onClick={() => act(() => api(`/api/models/versions/${x.id}/archive`, { method: "POST" }))}>Archive</Btn>
          </div>
          <ErrorBox error={err} />
          <h4>Evaluations</h4>
          <Table rows={x.evaluations} empty="Not evaluated." cols={[{ k: "id", h: "ID" }, { k: "passed_gate", h: "Gate", r: (r) => <Tag s={r.passed_gate ? "PASS" : "FAIL"} /> }, { k: "gate_detail", h: "Gate detail" },
            { k: "m", h: "Metrics", r: (r) => <span className="small mono">{Object.entries(r.metrics ?? {}).map(([k, v]: any) => `${k}=${v == null ? "undefined" : typeof v === "number" ? v.toFixed(3) : v}`).join("  ")}</span> }]} />
          {x.evaluations?.[0]?.confusion && <KV rows={[["Confusion (latest)", <code>{JSON.stringify(x.evaluations[0].confusion)}</code>], ["Undefined metrics", (x.evaluations[0].undefined_metrics ?? []).join(", ") || "none"]]} />}
          <h4>Approvals</h4><Table rows={x.approvals} empty="None." cols={[{ k: "decision", h: "Decision" }, { k: "actor_id", h: "By" }, { k: "reason", h: "Reason" }, { k: "created_at", h: "At", r: (r) => fmt.time(r.created_at) }]} />
          <h4>Deployment history</h4><Json v={x.deployment_history} max={160} />
          <h4>Training configuration</h4><Json v={x.training_config} max={160} />
        </div>}
      </Panel>
      {cand && <NewCandidate tds={tds.data ?? []} modelId={m?.id} onClose={() => setCand(false)} onDone={(r) => { setCand(false); setVid(r.id); reg.reload(); }} />}
    </div>
  );
}

function NewCandidate({ tds, onClose, onDone }: { tds: any[]; modelId?: string; onClose: () => void; onDone: (r: any) => void }) {
  const [arch, setArch] = useState("logistic-regression"); const [td, setTd] = useState(""); const [seed, setSeed] = useState(0);
  const [err, setErr] = useState<ApiError | null>(null);
  const ok = tds.filter((t) => t.purpose === "training" && t.review_status === "accepted");
  return <Modal title="New candidate model" onClose={onClose}><div className="col">
    <Field label="Architecture"><select value={arch} onChange={(e) => setArch(e.target.value)}><option>logistic-regression</option><option>gaussian-nb</option></select></Field>
    <Field label="Accepted training dataset" hint={ok.length ? undefined : "No accepted training dataset yet — build and review one first."}><select value={td} onChange={(e) => setTd(e.target.value)}><option value="">Select…</option>{ok.map((t) => <option key={t.id} value={t.id}>{t.id} · {t.record_count} records</option>)}</select></Field>
    <Field label="Seed"><input type="number" min={0} value={seed} onChange={(e) => setSeed(+e.target.value)} /></Field>
    <ErrorBox error={err} />
    <Btn variant="primary" reason={td ? null : "Select an accepted training dataset"} onClick={async () => { try { onDone(await api("/api/models/versions", { body: { architecture: arch, training_dataset_id: td, seed } })); } catch (e) { setErr(e as ApiError); } }}>Train candidate (offline, deterministic)</Btn>
  </div></Modal>;
}

function TrainingSets() {
  const { can } = useAuth();
  const list = useApi<any[]>("/api/models/training-datasets");
  const exps = useApi<any[]>("/api/experiments?status=COMPLETED&limit=100");
  const [src, setSrc] = useState("generator"); const [purpose, setPurpose] = useState("training"); const [seed, setSeed] = useState(1); const [eps, setEps] = useState(24); const [ids, setIds] = useState<string[]>([]);
  const [sel, setSel] = useState<any>(null); const [reason, setReason] = useState("");
  const [err, setErr] = useState<ApiError | null>(null); const [busy, setBusy] = useState(false);
  return (
    <div className="grid" style={{ gridTemplateColumns: "minmax(0,1.3fr) minmax(0,1fr)" }}>
      <Panel title="Datasets" flush><ErrorBox error={list.error} />
        <Table rows={list.data} onRow={setSel} sel={sel?.id} max={600} cols={[{ k: "id", h: "ID" }, { k: "purpose", h: "Purpose" }, { k: "source_description", h: "Source" }, { k: "record_count", h: "Records", num: true }, { k: "positive_count", h: "Positive", num: true },
          { k: "review_status", h: "Review", r: (r) => <Tag s={r.review_status === "accepted" ? "accepted" : r.review_status === "rejected" ? "rejected" : "pending"} label={r.review_status} /> }]} /></Panel>
      <div className="col">
        <Panel title="Build dataset">
          <div className="grid g2">
            <Field label="Source"><select value={src} onChange={(e) => setSrc(e.target.value)}><option value="generator">Seeded episode generator</option><option value="recordings">Completed experiment recordings</option></select></Field>
            <Field label="Purpose"><select value={purpose} onChange={(e) => setPurpose(e.target.value)}><option value="training">training</option><option value="evaluation">evaluation (independent)</option></select></Field>
            {src === "generator" ? <><Field label="Seed"><input type="number" min={0} value={seed} onChange={(e) => setSeed(+e.target.value)} /></Field><Field label="Episodes (4–200)"><input type="number" min={4} max={200} value={eps} onChange={(e) => setEps(+e.target.value)} /></Field></>
              : <Field label="Experiments"><select multiple value={ids} onChange={(e) => setIds([...e.target.selectedOptions].map((o) => o.value))} style={{ minHeight: 100 }}>{exps.data?.map((x) => <option key={x.id} value={x.id}>{x.id} {x.title}</option>)}</select></Field>}
          </div>
          <Btn variant="primary" reason={!can("model.train") ? "Requires model.train" : busy ? "Building…" : src === "recordings" && !ids.length ? "Select experiments" : null}
            onClick={async () => { setBusy(true); setErr(null); try { const r = await api("/api/models/training-datasets", { body: { source: src, purpose, seed, episodes: eps, experiment_ids: ids } }); setSel(r); list.reload(); } catch (e) { setErr(e as ApiError); } setBusy(false); }}>Build</Btn>
          <ErrorBox error={err} />
        </Panel>
        <Panel title={sel?.id ?? "Dataset"}>{sel ? <div className="col">
          <KV rows={[["Purpose", sel.purpose], ["Source", sel.source_description], ["Records / positives", `${sel.record_count} / ${sel.positive_count}`], ["Features", sel.feature_names?.join(", ")], ["SHA-384", <code className="small">{sel.sha384}</code>], ["Review", <Tag s={sel.review_status} />]]} />
          <h4>Quality report</h4><Json v={sel.quality_report} max={200} />
          <input placeholder="Review reason" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Review reason" />
          <div className="row">
            <Btn sm variant="primary" reason={!(can("model.approve") || can("model.evaluate")) ? "Requires model.approve or model.evaluate" : sel.review_status !== "pending" ? "Already reviewed" : null} onClick={async () => { try { setSel(await api(`/api/models/training-datasets/${sel.id}/review`, { body: { decision: "accepted", reason } })); list.reload(); } catch (e) { setErr(e as ApiError); } }}>Accept</Btn>
            <Btn sm variant="danger" reason={!(can("model.approve") || can("model.evaluate")) ? "Requires model.approve or model.evaluate" : sel.review_status !== "pending" ? "Already reviewed" : null} onClick={async () => { try { setSel(await api(`/api/models/training-datasets/${sel.id}/review`, { body: { decision: "rejected", reason } })); list.reload(); } catch (e) { setErr(e as ApiError); } }}>Reject</Btn>
          </div></div> : <Empty>Select a dataset.</Empty>}</Panel>
      </div>
    </div>
  );
}
