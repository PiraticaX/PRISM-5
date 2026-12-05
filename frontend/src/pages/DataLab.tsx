import { useState } from "react";
import { api, ApiError, download, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { BarList, LineChart } from "../components/charts";
import { Btn, Empty, ErrorBox, Field, Json, KV, Modal, PageHead, Panel, Table, Tabs, Tag } from "../components/ui";
import { useApi } from "../hooks/useApi";

export function DataLab() {
  const [tab, setTab] = useState("datasets");
  return (
    <div>
      <PageHead title="Synthetic Data Lab" sub="Deterministic, seeded generators for generic laboratory fixtures (not aircraft recordings). Every dataset carries a manifest, SHA-384 integrity hash, expected-vs-actual size and a reproducibility check. Datasets are labelled SYNTHETIC everywhere." />
      <Tabs tabs={[["datasets", "Datasets"], ["calculator", "Storage calculator"]]} value={tab} onChange={setTab} />
      <div style={{ marginTop: 10 }}>{tab === "datasets" ? <Datasets /> : <Calculator />}</div>
    </div>
  );
}

function Datasets() {
  const { can } = useAuth();
  const list = useApi<any[]>("/api/data/datasets", 8000);
  const [sel, setSel] = useState<string | null>(null);
  const [gen, setGen] = useState(false);
  return (
    <div className="grid" style={{ gridTemplateColumns: "minmax(0,1fr) minmax(0,1.3fr)" }}>
      <Panel title={`Datasets (${list.data?.length ?? "…"})`} actions={<Btn sm variant="primary" reason={can("dataset.register") ? null : "Requires dataset.register"} onClick={() => setGen(true)} testid="gen-dataset">Generate dataset</Btn>} flush>
        <ErrorBox error={list.error} />
        <Table rows={list.data} onRow={(r) => setSel(r.id)} sel={sel} max={640} empty="No datasets yet."
          cols={[{ k: "id", h: "ID", r: (r) => <span className="mono">{r.id}</span> }, { k: "fixture_family", h: "Family" }, { k: "record_count", h: "Records", num: true }, { k: "actual_file_bytes", h: "Size", num: true, r: (r) => fmt.bytes(r.actual_file_bytes) },
            { k: "status", h: "Status", r: (r) => <Tag s={r.status === "approved" ? "APPROVED" : r.status === "rejected" ? "REJECTED" : r.status === "validated" ? "validated" : "candidate"} label={r.status} /> }, { k: "data_label", h: "Label", r: (r) => <Tag s="ESTIMATED" label={r.data_label} /> }]} />
      </Panel>
      {sel ? <DatasetDetail id={sel} onChange={list.reload} /> : <Panel title="Dataset"><Empty>Select a dataset.</Empty></Panel>}
      {gen && <Generate onClose={() => setGen(false)} onDone={(d) => { setGen(false); setSel(d.id); list.reload(); }} />}
    </div>
  );
}

function Generate({ onClose, onDone }: { onClose: () => void; onDone: (d: any) => void }) {
  const fam = useApi<any[]>("/api/data/fixture-families");
  const [f, setF] = useState("LAB-TEMP"); const [seed, setSeed] = useState(20261204); const [dur, setDur] = useState(300);
  const [mr, setMr] = useState(0.02); const [ir, setIr] = useState(0.01); const [name, setName] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  const spec = fam.data?.find((x) => x.family === f);
  return (
    <Modal title="Generate synthetic dataset" onClose={onClose}>
      <div className="col">
        <Field label="Fixture family"><select value={f} onChange={(e) => setF(e.target.value)}>{fam.data?.map((x) => <option key={x.family} value={x.family}>{x.family} · {x.name}</option>)}</select></Field>
        {spec && <KV rows={[["Format", spec.format], ["Record size", `${spec.record_bytes} B`], ["Rate", `${spec.rate_hz} Hz`], ["Unit", spec.unit], ["Domain", spec.value_domain], ["Noise model", spec.noise]]} />}
        <div className="grid g2">
          <Field label="Seed (0 – 2³¹−1)"><input type="number" min={0} value={seed} onChange={(e) => setSeed(+e.target.value)} /></Field>
          <Field label="Duration s (1–3600)"><input type="number" min={1} max={3600} value={dur} onChange={(e) => setDur(+e.target.value)} /></Field>
          <Field label="Missing-record rate (0–0.5)"><input type="number" step={0.01} min={0} max={0.5} value={mr} onChange={(e) => setMr(+e.target.value)} /></Field>
          <Field label="Invalid-record rate (0–0.5)"><input type="number" step={0.01} min={0} max={0.5} value={ir} onChange={(e) => setIr(+e.target.value)} /></Field>
        </div>
        <Field label="Name (optional)"><input value={name} onChange={(e) => setName(e.target.value)} maxLength={160} /></Field>
        {spec && <div className="small muted">Expected payload ≈ {fmt.bytes(spec.record_bytes * spec.rate_hz * dur * (1 - mr))} (THEORETICAL; actual size is measured after generation).</div>}
        <ErrorBox error={err} />
        <Btn variant="primary" onClick={async () => { setErr(null); try { onDone(await api("/api/data/datasets", { body: { family: f, seed, duration_s: dur, missing_rate: mr, invalid_rate: ir, name: name || null } })); } catch (e) { setErr(e as ApiError); } }}>Generate</Btn>
      </div>
    </Modal>
  );
}

function DatasetDetail({ id, onChange }: { id: string; onChange: () => void }) {
  const { can, user } = useAuth();
  const d = useApi<any>(`/api/data/datasets/${id}`);
  const st = useApi<any>(`/api/data/datasets/${id}/statistics`);
  const [tab, setTab] = useState("summary");
  const [err, setErr] = useState<ApiError | null>(null);
  const [vr, setVr] = useState<any>(null);
  const [reason, setReason] = useState("");
  const x = d.data;
  if (!x) return <Panel title={id}>{d.error ? <ErrorBox error={d.error} /> : <Empty>Loading…</Empty>}</Panel>;
  const act = async (fn: () => Promise<any>) => { setErr(null); try { await fn(); d.reload(); onChange(); } catch (e) { setErr(e as ApiError); } };
  const report = vr ?? x.validation_report;
  return (
    <Panel title={<>{x.id} <Tag s="ESTIMATED" label="SYNTHETIC" /></>} actions={<>
      <Btn sm reason={can("validation.run") || can("dataset.register") ? null : "Requires validation.run or dataset.register"} onClick={() => act(async () => setVr(await api(`/api/data/datasets/${id}/validate`, { method: "POST" })))}>Validate</Btn>
      <Btn sm reason={!can("dataset.export") ? "Requires dataset.export" : x.status !== "approved" ? "Only approved datasets can be exported" : null} onClick={() => act(() => download(`/api/data/datasets/${id}/export`, `${id}.zip`))}>Export ZIP</Btn>
    </>}>
      <Tabs tabs={["summary", "validation", "statistics", "manifest", "review"]} value={tab} onChange={setTab} />
      <div style={{ marginTop: 8 }}>
        {tab === "summary" && <KV rows={[["Name", x.name], ["Family / category", `${x.fixture_family} / ${x.category}`], ["Status", <Tag s={x.status === "approved" ? "APPROVED" : x.status} label={x.status} />], ["Seed", x.seed], ["Duration", `${x.duration_s} s`],
          ["Format", x.format], ["Records", x.record_count], ["Expected payload", fmt.bytes(x.expected_payload_bytes)], ["Actual file size", `${fmt.bytes(x.actual_file_bytes)} (MEASURED)`],
          ["SHA-384", <code className="small">{x.integrity_sha384}</code>], ["Generator", `v${x.generator_version} · schema ${x.schema_version}`], ["Created", `${fmt.time(x.created_at)} by ${x.created_by}`], ["Approved by", x.approved_by ?? "—"], ["Artifact", x.artifact_id]]} />}
        {tab === "validation" && (report ? <><div className="row" style={{ marginBottom: 6 }}>Overall {report.passed ? <Tag s="PASS" /> : <Tag s="FAIL" />}</div>
          <Table rows={report.checks} keyf={(r) => r.check_id} cols={[{ k: "check_id", h: "Check" }, { k: "outcome", h: "Outcome", r: (r) => <Tag s={r.outcome} /> }, { k: "detail", h: "Detail" }, { k: "evidence", h: "Evidence", r: (r) => <code className="small">{JSON.stringify(r.evidence).slice(0, 160)}</code> }]} />
          <h4 style={{ marginTop: 8 }}>Validation history</h4><Table rows={x.validation_history} keyf={(r) => String(r.id)} empty="—" cols={[{ k: "check_id", h: "Check" }, { k: "outcome", h: "Outcome", r: (r) => <Tag s={r.outcome} /> }, { k: "executed_at", h: "At", r: (r) => fmt.time(r.executed_at) }]} /></> : <Empty>Not validated yet. Run Validate.</Empty>)}
        {tab === "statistics" && (st.data ? <div className="col">
          <KV rows={[["Records expected / decoded / rejected", `${st.data.records_expected} / ${st.data.records_decoded} / ${st.data.records_rejected}`], ["Missing samples", st.data.missing_samples],
            ["Min / mean / max", `${fmt.num(st.data.min, 3)} / ${fmt.num(st.data.mean, 3)} / ${fmt.num(st.data.max, 3)}`], ["Std / p05 / p95", `${fmt.num(st.data.std, 3)} / ${fmt.num(st.data.p05, 3)} / ${fmt.num(st.data.p95, 3)}`],
            ["Reference files", st.data.reference_files ? st.data.reference_files.join(", ") : <Tag s="NOT_APPLICABLE" label="RESTRICTED (truth.view)" />]]} />
          {st.data.series?.t?.length > 1 && <LineChart height={170} xLabel="s" series={[{ name: "decoded value", points: st.data.series.t.map((t: number, i: number) => [t, st.data.series.value[i]]) }]} />}
          {st.data.histogram && <><h4>Histogram (decoded values)</h4><BarList rows={st.data.histogram.map((c: number, i: number) => ({ label: `${st.data.bin_edges[i].toFixed(3)} – ${st.data.bin_edges[i + 1].toFixed(3)}`, v: c }))} /></>}
        </div> : st.error ? <ErrorBox error={st.error} /> : <Empty>Loading…</Empty>)}
        {tab === "manifest" && <Json v={x.manifest} max={560} />}
        {tab === "review" && <div className="col">
          <div className="small muted">Separation of duties: the creator of a dataset cannot approve it, and a dataset must pass validation first. Approved datasets are immutable.</div>
          <Field label="Reason"><input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} /></Field>
          <div className="row">
            <Btn variant="primary" reason={!can("dataset.approve") ? "Requires dataset.approve (reviewer)" : x.created_by === user?.id ? "Creators cannot approve their own dataset" : x.status !== "validated" ? `Dataset must be validated first (status ${x.status})` : null}
              onClick={() => act(() => api(`/api/data/datasets/${id}/decision`, { body: { decision: "approved", reason } }))}>Approve</Btn>
            <Btn variant="danger" reason={!can("dataset.approve") ? "Requires dataset.approve" : ["approved", "rejected"].includes(x.status) ? "Decision already recorded" : null}
              confirm="Reject this dataset?" onClick={() => act(() => api(`/api/data/datasets/${id}/decision`, { body: { decision: "rejected", reason } }))}>Reject</Btn>
          </div>
        </div>}
      </div>
      <ErrorBox error={err} />
    </Panel>
  );
}

type Src = { name: string; rate_hz: number; payload_bytes: number; channels: number; count: number };
function Calculator() {
  const ref = useApi<any>("/api/system/storage-calculator/reference");
  const [src, setSrc] = useState<Src[]>([]);
  const [dur, setDur] = useState(3600); const [meta, setMeta] = useState(10); const [comp, setComp] = useState(1); const [ret, setRet] = useState(30); const [epd, setEpd] = useState(1);
  const [res, setRes] = useState<any>(null); const [err, setErr] = useState<ApiError | null>(null);
  const sources = src.length ? src : (ref.data?.fixtures ?? []).map((f: any) => ({ name: f.name, rate_hz: f.rate_hz, payload_bytes: f.payload_bytes, channels: 1, count: 1 }));
  const upd = (i: number, k: keyof Src, v: any) => { const n = sources.map((s: Src) => ({ ...s })); (n[i] as any)[k] = k === "name" ? v : +v; setSrc(n); };
  return (
    <div className="grid g2">
      <Panel title="Sources" actions={<><Btn sm onClick={() => setSrc([...sources, { name: `SRC-${sources.length + 1}`, rate_hz: 1, payload_bytes: 32, channels: 1, count: 1 }])}>Add source</Btn><Btn sm onClick={() => setSrc([])}>Reset to fixtures</Btn></>}>
        <table className="t"><thead><tr><th>Name</th><th>Rate Hz</th><th>Payload B</th><th>Channels</th><th>Count</th><th /></tr></thead><tbody>
          {sources.map((s: Src, i: number) => <tr key={i}>{(["name", "rate_hz", "payload_bytes", "channels", "count"] as (keyof Src)[]).map((k) => <td key={k}><input aria-label={`${k} ${i}`} style={{ width: k === "name" ? 120 : 80, minHeight: 28 }} type={k === "name" ? "text" : "number"} value={s[k]} onChange={(e) => upd(i, k, e.target.value)} /></td>)}
            <td><Btn sm onClick={() => setSrc(sources.filter((_: any, j: number) => j !== i))} reason={sources.length > 1 ? null : "At least one source is required"}>✕</Btn></td></tr>)}
        </tbody></table>
        <div className="grid g3" style={{ marginTop: 8 }}>
          <Field label="Experiment duration s"><input type="number" value={dur} onChange={(e) => setDur(+e.target.value)} /></Field>
          <Field label="Metadata overhead %"><input type="number" value={meta} onChange={(e) => setMeta(+e.target.value)} /></Field>
          <Field label="Compression ratio (assumed)"><input type="number" step={0.1} value={comp} onChange={(e) => setComp(+e.target.value)} /></Field>
          <Field label="Retention days"><input type="number" value={ret} onChange={(e) => setRet(+e.target.value)} /></Field>
          <Field label="Experiments per day"><input type="number" value={epd} onChange={(e) => setEpd(+e.target.value)} /></Field>
        </div>
        <Btn variant="primary" onClick={async () => { setErr(null); try { setRes(await api("/api/system/storage-calculator", { body: { sources, duration_s: dur, metadata_overhead_pct: meta, compression_ratio: comp, retention_days: ret, experiments_per_day: epd } })); } catch (e) { setErr(e as ApiError); } }}>Calculate</Btn>
        <ErrorBox error={err} />
      </Panel>
      <Panel title={<>Result <Tag s="THEORETICAL" /></>}>
        {res ? <div className="col">
          <KV rows={[["Raw rate", `${fmt.bytes(res.raw_bytes_per_s)}/s`], ["With metadata", `${fmt.bytes(res.with_metadata_bytes_per_s)}/s`], ["Stored rate", `${fmt.bytes(res.stored_bytes_per_s)}/s`], ["Per experiment", fmt.bytes(res.bytes_per_experiment)],
            ["Per day", fmt.bytes(res.daily_bytes)], ["Retained archive", fmt.bytes(res.archive_bytes)], ["Units", res.units]]} />
          <BarList unit="B/s" rows={res.per_source.map((p: any) => ({ label: p.name, v: p.raw_bytes_per_s, note: p.formula }))} />
          <Table rows={res.per_source} keyf={(r) => r.name} cols={[{ k: "name", h: "Source" }, { k: "formula", h: "Formula" }, { k: "raw_bytes_per_s", h: "B/s", num: true }]} />
          <div className="small muted">{res.note}</div>
        </div> : <Empty>Enter sources and calculate.</Empty>}
        {ref.data && <><div className="hr" /><h4>Handbook reference (fixtures)</h4>
          <KV rows={[["Combined fixture rate", `${ref.data.combined_bytes_per_s} B/s`], ...Object.entries(ref.data.windows).map(([w, b]: any) => [`${w} s window`, fmt.bytes(b)]),
            ["MSDF example", `${ref.data.msdf_example.stream_MB_per_s} MB/s → ${ref.data.msdf_example.TB_per_day} TB/day (${ref.data.msdf_example.note})`]]} /></>}
      </Panel>
    </div>
  );
}
