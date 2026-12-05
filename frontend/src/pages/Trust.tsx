import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, ApiError, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { AdvisoryList, EcopPanel } from "../components/live";
import { DetachBtn } from "../components/Shell";
import { Btn, Empty, ErrorBox, Field, Json, KV, Modal, PageHead, Panel, Table, Tabs, Tag } from "../components/ui";
import { useLive } from "../hooks/LiveContext";
import { useApi } from "../hooks/useApi";

export function Trust() {
  const { eid, frame } = useLive();
  const [sp, setSp] = useSearchParams();
  const rid = sp.get("rid");
  const [tab, setTab] = useState("advisories");
  const [scope, setScope] = useState<"run" | "all">("run");
  const [rs, setRs] = useState("");
  const list = useApi<any[]>(`/api/receipts?limit=300${scope === "run" && eid ? `&experiment_id=${eid}` : ""}${rs ? `&review_status=${rs}` : ""}`, 5000);
  const hist = useApi<any[]>(tab === "ecop-history" ? `/api/ecop/history${eid ? `?experiment_id=${eid}` : ""}` : null);
  return (
    <div>
      <PageHead title="PRISM-TRUST" sub="Advisories, decision receipts and the E-COP explainer. Every advisory has a hash-sealed decision receipt recording its evidence, missing information, data-quality limitations, model version and independent-check result."><DetachBtn view="trust" /></PageHead>
      <Tabs tabs={[["advisories", "Active advisories"], ["receipts", "Decision receipts"], ["ecop", "E-COP"], ["ecop-history", "E-COP history"]]} value={tab} onChange={setTab} />
      <div style={{ marginTop: 10 }}>
        {tab === "advisories" && <Panel title={`Active advisories ${eid ? `· ${eid}` : ""}`}>{eid ? <AdvisoryList eid={eid} advisories={frame?.advisories ?? []} onOpen={(r) => setSp({ rid: r })} /> : <Empty>No run attached.</Empty>}</Panel>}
        {tab === "receipts" && <Panel title="Decision receipts" actions={<>
          <select value={scope} onChange={(e) => setScope(e.target.value as any)} aria-label="Scope"><option value="run">Attached run</option><option value="all">All runs</option></select>
          <select value={rs} onChange={(e) => setRs(e.target.value)} aria-label="Review status"><option value="">Any review status</option>{["unreviewed", "accepted", "disputed", "needs_investigation"].map((x) => <option key={x}>{x}</option>)}</select></>} flush>
          <ErrorBox error={list.error} />
          <Table rows={list.data} onRow={(r) => setSp({ rid: r.receipt_id })} max={620} empty="No receipts."
            cols={[{ k: "receipt_id", h: "Receipt", r: (r) => <span className="mono">{r.receipt_id}</span> }, { k: "experiment_id", h: "Experiment" }, { k: "sim_time_s", h: "t s", num: true, r: (r) => r.sim_time_s.toFixed(1) },
              { k: "severity", h: "Severity", r: (r) => <Tag s={r.severity} /> }, { k: "advisory_type", h: "Type" }, { k: "title", h: "Title" },
              { k: "iv", h: "Independent check", r: (r) => <Tag s={r.independent_validation?.result} /> }, { k: "review_status", h: "Review", r: (r) => <Tag s={r.review_status === "unreviewed" ? "pending" : r.review_status} label={r.review_status} /> }]} />
        </Panel>}
        {tab === "ecop" && <Panel title={`E-COP ${eid ? `· ${eid}` : "(no run attached — answers will state that data is unavailable)"}`}><EcopPanel eid={eid} /></Panel>}
        {tab === "ecop-history" && <Panel title="E-COP interactions" flush><Table rows={hist.data} max={600} cols={[{ k: "created_at", h: "At", r: (r) => fmt.time(r.created_at) }, { k: "experiment_id", h: "Run" }, { k: "question", h: "Question" }, { k: "intent", h: "Intent" }, { k: "model_version", h: "Model" }]} /></Panel>}
      </div>
      {rid && <ReceiptModal rid={rid} onClose={() => { sp.delete("rid"); setSp(sp); list.reload(); }} />}
    </div>
  );
}

function ReceiptModal({ rid, onClose }: { rid: string; onClose: () => void }) {
  const { can } = useAuth();
  const r = useApi<any>(`/api/receipts/${rid}`);
  const [dec, setDec] = useState("accepted"); const [c, setC] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  const x = r.data;
  return (
    <Modal title={`Decision receipt ${rid}`} onClose={onClose} wide>
      <ErrorBox error={r.error} />
      {x && <div className="col">
        <div className="row"><Tag s={x.severity} /><b className="grow">{x.title}</b>{x.integrity.match ? <Tag s="MATCH" label="INTEGRITY VERIFIED" /> : <Tag s="MODIFIED" label="INTEGRITY MISMATCH" />}</div>
        <KV rows={[["Experiment", x.experiment_id], ["Sim time", `${x.sim_time_s.toFixed(1)} s`], ["Issued", fmt.time(x.created_at)], ["Category / type", `${x.advisory_category} / ${x.advisory_type}`], ["Subsystem", x.subsystem],
          ["Explanation", x.explanation], ["Uncertainty", x.uncertainty ? <Json v={x.uncertainty} max={100} /> : "—"], ["Model", `${x.model_id} ${x.model_version}`],
          ["Independent check", <><Tag s={x.independent_validation?.result} /> {x.independent_validation?.checker} {x.independent_validation?.checker_version} — {x.independent_validation?.detail}</>],
          ["Missing information", x.missing_information?.length ? x.missing_information.join("; ") : "none"], ["Data-quality limitations", x.data_quality_limitations?.length ? x.data_quality_limitations.join("; ") : "none"],
          ["Evidence IDs", <code className="small">{x.evidence_ids?.join(", ") || "—"}</code>], ["Acknowledged", x.acknowledged_by ? `${x.acknowledged_by} at ${fmt.time(x.acknowledged_at)}` : "no"],
          ["Review", `${x.review_status}${x.reviewer_id ? ` by ${x.reviewer_id}` : ""}${x.review_comment ? ` — ${x.review_comment}` : ""}`],
          ["Stored SHA-384", <code className="small">{x.integrity.stored_hash}</code>], ["Recomputed", <code className="small">{x.integrity.recomputed_hash}</code>]]} />
        <h4>Observations at issue time</h4><Json v={x.observations} max={180} />
        {can("receipt.review") && <div className="row">
          <Field label="Review decision"><select value={dec} onChange={(e) => setDec(e.target.value)}><option value="accepted">accepted</option><option value="disputed">disputed</option><option value="needs_investigation">needs investigation</option></select></Field>
          <Field label="Comment"><input value={c} onChange={(e) => setC(e.target.value)} maxLength={4000} style={{ minWidth: 300 }} /></Field>
          <Btn variant="primary" onClick={async () => { setErr(null); try { await api(`/api/receipts/${rid}/review`, { body: { decision: dec, comment: c } }); r.reload(); } catch (e) { setErr(e as ApiError); } }}>Record review</Btn>
        </div>}
        <ErrorBox error={err} />
      </div>}
    </Modal>
  );
}
