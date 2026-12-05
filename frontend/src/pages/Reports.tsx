import { useState } from "react";
import { api, ApiError, download, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Btn, Empty, ErrorBox, Field, KV, PageHead, Panel, Table, Tag } from "../components/ui";
import { useApi } from "../hooks/useApi";

export function VerifyPackage() {
  const [file, setFile] = useState<File | null>(null);
  const [res, setRes] = useState<any>(null); const [err, setErr] = useState<ApiError | null>(null);
  return (
    <div className="col">
      <div className="small muted">Upload an evidence package ZIP. Every file is re-hashed (SHA-384) against MANIFEST.json and the manifest signature is verified with the laboratory ML-DSA public key. Any modified, missing or unlisted file makes the package INVALID.</div>
      <div className="row"><input type="file" accept=".zip,application/zip" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setRes(null); }} aria-label="Evidence package file" />
        <Btn variant="primary" reason={file ? null : "Choose a package file"} onClick={async () => { setErr(null); const fd = new FormData(); fd.append("file", file!); try { setRes(await api("/api/reports/verify", { form: fd })); } catch (e) { setErr(e as ApiError); } }} testid="verify-package">Verify</Btn></div>
      <ErrorBox error={err} />
      {res && <div className="col" data-testid="verify-result">
        <div className="row"><Tag s={res.outcome === "VALID" ? "VALID" : res.outcome === "INVALID" ? "INVALID" : "REJECTED"} label={`PACKAGE ${res.outcome}`} />{res.reason && <span>{res.reason}</span>}{res.experiment_id && <span className="mono">{res.experiment_id}</span>}</div>
        {res.signature && <KV rows={[["Signature", <Tag s={res.signature.outcome} />], ["Detail", res.signature.reason ?? res.signature.detail ?? "—"], ["Files intact", String(res.files_ok)]]} />}
        <Table rows={res.checks} keyf={(r) => r.file} max={320} cols={[{ k: "file", h: "File" }, { k: "result", h: "Result", r: (r) => <Tag s={r.result === "MATCH" ? "MATCH" : r.result === "UNLISTED" ? "WARN" : "MODIFIED"} label={r.result} /> }]} />
        <div className="small muted">{res.note}</div>
      </div>}
    </div>
  );
}

export function Reports() {
  const { can } = useAuth();
  const list = useApi<any[]>("/api/reports", 10000);
  const exps = useApi<any[]>("/api/experiments?limit=200");
  const [eid, setEid] = useState(""); const [err, setErr] = useState<ApiError | null>(null);
  const [sel, setSel] = useState<any>(null);
  const done = (exps.data ?? []).filter((e) => ["COMPLETED", "FAILED", "ARCHIVED"].includes(e.status));
  return (
    <div>
      <PageHead title="Reports" sub="Evidence packages bundle a run's configuration, results, decision receipts, fault-test outcomes, events, audit extract, approvals, model versions, recording manifest, limitations and an HTML report, sealed by a signed SHA-384 manifest. Reports state limitations explicitly and make no certification claims." />
      <div className="grid g2">
        <Panel title="Generate evidence package">
          <div className="row">
            <Field label="Completed / failed / archived experiment"><select value={eid} onChange={(e) => setEid(e.target.value)}><option value="">Select…</option>{done.map((e) => <option key={e.id} value={e.id}>{e.id} · {e.status} · {e.title ?? ""}</option>)}</select></Field>
            <Btn variant="primary" reason={!can("report.generate") ? "Requires report.generate" : !eid ? "Select an experiment" : null} onClick={async () => { setErr(null); try { const r = await api("/api/reports/evidence-packages", { body: { experiment_id: eid } }); setSel(r); list.reload(); } catch (e) { setErr(e as ApiError); } }}>Generate</Btn>
          </div>
          <ErrorBox error={err} />
        </Panel>
        <Panel title="Verify a package"><VerifyPackage /></Panel>
        <Panel title={`Reports (${list.data?.length ?? "…"})`} flush>
          <ErrorBox error={list.error} />
          <Table rows={list.data} onRow={setSel} sel={sel?.id} max={520} cols={[{ k: "id", h: "Report" }, { k: "kind", h: "Kind" }, { k: "experiment_id", h: "Experiment" }, { k: "size_bytes", h: "Size", num: true, r: (r) => fmt.bytes(r.size_bytes) }, { k: "created_at", h: "Created", r: (r) => fmt.time(r.created_at) }]} />
        </Panel>
        <Panel title={sel?.title ?? "Report"} actions={sel && <Btn sm variant="primary" onClick={() => download(`/api/reports/${sel.id}/download`, `${sel.id}.zip`)}>Download ZIP</Btn>}>
          {sel ? <KV rows={[["ID", sel.id], ["Kind", sel.kind], ["Experiment", sel.experiment_id], ["Classification", sel.classification], ["Created", `${fmt.time(sel.created_at)} by ${sel.created_by}`], ["Package SHA-384", <code className="small">{sel.sha384}</code>],
            ["Signature record", sel.signature_id], ["Contents", <ul style={{ margin: 0, paddingLeft: 16 }}>{(sel.contents ?? []).map((c: string) => <li key={c}><code className="small">{c}</code></li>)}</ul>]]} /> : <Empty>Select a report.</Empty>}
        </Panel>
      </div>
    </div>
  );
}
