import { useState } from "react";
import { api, ApiError, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { useApi } from "../hooks/useApi";
import { Btn, Empty, ErrorBox, KV, Table, Tag, Val } from "./ui";

export function SourcesTable({ frame, filter, onPick, max = 520 }: { frame: any; filter?: string; onPick?: (s: any) => void; max?: number }) {
  const rows = (frame?.sources ?? []).filter((s: any) => !filter || `${s.id} ${s.family} ${s.status} ${s.node}`.toLowerCase().includes(filter.toLowerCase()));
  return <Table rows={frame ? rows : null} onRow={onPick} max={max} keyf={(r) => r.id}
    cols={[{ k: "id", h: "Source", r: (s) => <span className="mono">{s.id}</span> }, { k: "family", h: "Family" }, { k: "node", h: "Node" },
      { k: "status", h: "Status", r: (s) => <Tag s={s.status} /> }, { k: "value", h: "Last valid value", num: true, r: (s) => s.value == null ? <span className="muted">UNAVAILABLE</span> : `${typeof s.value === "number" ? s.value.toFixed(2) : s.value} ${s.unit ?? ""}` },
      { k: "age_s", h: "Age s", num: true, r: (s) => s.age_s == null ? "—" : Math.max(0, s.age_s).toFixed(1) }, { k: "rate_hz", h: "Hz", num: true }, { k: "since_s", h: "Since t", num: true, r: (s) => s.since_s?.toFixed(1) }]} />;
}

export function AdvisoryList({ eid, advisories, onOpen }: { eid: string | null; advisories: any[]; onOpen?: (rid: string) => void }) {
  const { can } = useAuth();
  const [err, setErr] = useState<ApiError | null>(null);
  const [acked, setAcked] = useState<Record<string, boolean>>({});
  if (!advisories?.length) return <Empty>No active advisories. Absence of advisories does not certify the absence of a condition; see data quality.</Empty>;
  return (
    <div className="col">
      <ErrorBox error={err} />
      {advisories.map((a) => (
        <div key={a.receipt_id} style={{ border: "1px solid var(--border)", borderLeft: `3px solid var(--${a.severity === "critical" ? "critical" : a.severity === "caution" ? "caution" : "accent"})`, padding: 8 }}>
          <div className="row"><Tag s={a.severity} label={a.severity.toUpperCase()} /><b className="grow">{a.title}</b><span className="mono small">{a.receipt_id} · t={a.sim_time_s?.toFixed(1)} s</span></div>
          <div className="small" style={{ margin: "4px 0" }}>{a.explanation}</div>
          <div className="row small">
            <span className="muted">Independent check:</span> <Tag s={a.independent_validation?.result} />
            <span className="muted">{a.independent_validation?.detail}</span>
          </div>
          {a.missing_information?.length > 0 && <div className="small"><span className="muted">Missing information:</span> {a.missing_information.join("; ")}</div>}
          {a.data_quality_limitations?.length > 0 && <div className="small"><span className="muted">Data-quality limitations:</span> {a.data_quality_limitations.join("; ")}</div>}
          <div className="row" style={{ marginTop: 4 }}>
            <span className="small muted grow">Advisory only · {a.model_id} {a.model_version} · type {a.advisory_type}</span>
            {onOpen && <Btn sm onClick={() => onOpen(a.receipt_id)}>Decision receipt</Btn>}
            {eid && <Btn sm reason={!can("advisory.acknowledge") ? "Requires advisory.acknowledge" : acked[a.receipt_id] ? "Acknowledged" : null}
              onClick={async () => { try { await api(`/api/experiments/${eid}/advisories/${a.receipt_id}/acknowledge`, { method: "POST" }); setAcked({ ...acked, [a.receipt_id]: true }); } catch (e) { setErr(e as ApiError); } }}>
              {acked[a.receipt_id] ? "Acknowledged ✓" : "Acknowledge"}</Btn>}
          </div>
        </div>
      ))}
      <div className="small muted">Acknowledging records that you have seen an advisory; it does not resolve or clear the underlying condition.</div>
    </div>
  );
}

export function EcopPanel({ eid }: { eid: string | null }) {
  const qs = useApi<any>("/api/ecop/questions");
  const [q, setQ] = useState("");
  const [ans, setAns] = useState<any>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const ask = async (text: string) => {
    setBusy(true); setErr(null);
    try { setAns(await api("/api/ecop/ask", { body: { question: text, experiment_id: eid } })); } catch (e) { setErr(e as ApiError); setAns(null); }
    setBusy(false);
  };
  return (
    <div className="col">
      <div className="small muted">E-COP is a deterministic, local, rule-based explainer ({qs.data ? `${qs.data.model.id} ${qs.data.model.version}` : "…"}). It answers approved question intents from validated data only, never from reference truth, and labels every statement as FACT, ESTIMATE, PREDICTION, UNCERTAINTY or UNAVAILABLE. It gives no commands.</div>
      <div className="chip-row">{qs.data?.approved_questions.map((x: any) => <Btn key={x.intent} sm onClick={() => { setQ(x.text); ask(x.text); }}>{x.text}</Btn>)}</div>
      <form className="row" onSubmit={(e) => { e.preventDefault(); if (q.trim().length >= 2) ask(q); }}>
        <input className="grow" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about the current run…" maxLength={500} aria-label="E-COP question" />
        <button className="btn primary" type="submit" disabled={busy || q.trim().length < 2} title={q.trim().length < 2 ? "Type a question" : undefined}>Ask</button>
      </form>
      <ErrorBox error={err} what="E-COP" />
      {ans && <div style={{ border: "1px solid var(--border)", padding: 8 }} data-testid="ecop-answer">
        <div className="row small muted"><span className="grow">Intent <b>{ans.intent}</b> · {ans.model.type} · t={ans.sim_time_s ?? "—"}</span><span className="mono">{ans.interaction_id}</span></div>
        {ans.statements.map((s: any, i: number) => (
          <div key={i} className="row" style={{ alignItems: "flex-start", padding: "3px 0" }}>
            <Tag s={s.kind === "FACT" ? "VALID" : s.kind === "UNAVAILABLE" ? "UNAVAILABLE" : s.kind === "UNCERTAINTY" ? "caution" : s.kind === "PREDICTION" ? "PREDICTED" : "ESTIMATED"} label={s.kind} />
            <span className="grow">{s.text}{s.evidence_ids?.length ? <span className="muted small"> [{s.evidence_ids.slice(0, 4).join(", ")}{s.evidence_ids.length > 4 ? "…" : ""}]</span> : null}</span>
          </div>
        ))}
      </div>}
    </div>
  );
}

export function EventLog({ events, max = 360 }: { events: any[]; max?: number }) {
  const rows = [...(events ?? [])].reverse().slice(0, 300);
  if (!rows.length) return <Empty>No events received yet in this session.</Empty>;
  return <Table rows={rows} max={max} keyf={(r) => `${r.seq ?? ""}-${r.sim_time_s}-${r.kind}-${r.message}`}
    cols={[{ k: "sim_time_s", h: "t (s)", num: true, r: (r) => r.sim_time_s?.toFixed(1) }, { k: "layer", h: "Layer" }, { k: "kind", h: "Kind" },
      { k: "severity", h: "Sev", r: (r) => <Tag s={r.severity} /> }, { k: "message", h: "Message" }]} />;
}

export function SubsystemGrid({ frame, keys }: { frame: any; keys: string[] }) {
  const S = frame?.subsystems ?? {};
  return <KV rows={keys.map((k) => [k, <Val m={S[k]} d={1} />])} />;
}

export function QualitySummary({ q }: { q: any }) {
  if (!q) return <Empty>No quality data.</Empty>;
  return <KV rows={[["Received", q.received], ["Accepted", q.accepted], ["Rejected (quarantined)", q.rejected], ["Duplicate", q.duplicate], ["Out of order", q.out_of_order],
    ["Stale", q.stale], ["Authentication failures", q.auth_failures], ["Missing transitions", q.missing_transitions], ["Expected records", q.expected_records],
    ["Availability", `${fmt.num(q.availability_pct, 2)} % (accepted ÷ expected)`], ["Sources by status", <span className="chip-row">{Object.entries(q.sources_by_status ?? {}).map(([k, v]) => <Tag key={k} s={k} label={`${k} ${v}`} />)}</span>],
    ["Conflicting groups", q.conflicts?.length ? q.conflicts.join(", ") : "none"]]} />;
}
