import { useEffect, useMemo, useState } from "react";
import { api, ApiError, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { NoRun } from "../components/exp";
import { Btn, Empty, ErrorBox, Field, KV, PageHead, Panel, Table, Tag } from "../components/ui";
import { useLive } from "../hooks/LiveContext";
import { useApi } from "../hooks/useApi";

/** Scenario Safety Controller (TR-17): bounded laboratory conditions with preview, audit, clear and post-condition checks.
 *  Controller-only: the pilot never sees which condition is active, only its observable effects. */
export function SafetyController() {
  const { eid, frame } = useLive();
  const { can } = useAuth();
  const cat = useApi<any>("/api/experiments/safety-controller/catalogue");
  const [kind, setKind] = useState("GNSS_DEGRADATION");
  const [vals, setVals] = useState<Record<string, any>>({});
  const [pv, setPv] = useState<any>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const entry = useMemo(() => cat.data?.conditions.find((c: any) => c.kind === kind), [cat.data, kind]);
  useEffect(() => { if (entry) setVals(Object.fromEntries(entry.params.map((p: any) => [p.name, p.default]))); setPv(null); }, [entry]);
  const sc = frame?.controller?.safety_conditions;
  const live = ["RUNNING", "PAUSED"].includes(frame?.state);
  const reason = !eid ? "No run attached" : !can("truth.view") ? "Controller role required" : !live ? "Run must be RUNNING or PAUSED" : null;
  const params = () => Object.fromEntries(Object.entries(vals).map(([k, v]) => {
    const p = entry?.params.find((x: any) => x.name === k);
    return [k, p && (p.type === "number" || p.type === "integer") ? Number(v) : v];
  }));
  const preview = async () => { try { setPv(await api(`/api/experiments/${eid}/safety-controller/preview`, { method: "POST", body: { kind, params: params() } })); setErr(null); } catch (e) { setErr(e as ApiError); } };
  const apply = async () => {
    try { await api(`/api/experiments/${eid}/safety-controller/apply`, { method: "POST", body: { kind, params: params() } }); setErr(null); setPv(null); } catch (e) { setErr(e as ApiError); }
  };
  const clear = async (id?: string) => { try { await api(`/api/experiments/${eid}/safety-controller/clear`, { method: "POST", body: { condition_id: id ?? null } }); } catch (e) { setErr(e as ApiError); } };
  return (
    <div className="col">
      <PageHead title="Scenario Safety Controller" sub="Bounded laboratory research conditions over fictional terrain: sensor degradation, data-feed outages, weather, neutral civil traffic density and synthetic subsystem conditions. Every action is previewed, audited and checked for an observable effect." />
      {!eid ? <NoRun what="the Scenario Safety Controller" /> : <>
        <div className="grid g2">
          <Panel title="Condition">
            {!cat.data ? <Empty>Loading catalogue…</Empty> : <div className="col">
              <Field label="Condition kind"><select aria-label="Condition kind" value={kind} onChange={(e) => setKind(e.target.value)}>
                {cat.data.conditions.map((c: any) => <option key={c.kind} value={c.kind}>{c.label} ({c.category})</option>)}</select></Field>
              <div className="small">{entry?.description}</div>
              <div className="grid g2">
                {entry?.params.map((p: any) => <Field key={p.name} label={`${p.name}${p.unit ? ` (${p.unit})` : ""}${p.min != null ? ` · ${p.min}–${p.max}` : ""}`} hint={p.help}>
                  {p.type === "choice" ? <select aria-label={p.name} value={vals[p.name] ?? ""} onChange={(e) => setVals({ ...vals, [p.name]: e.target.value })}>{p.choices.map((c: string) => <option key={c}>{c}</option>)}</select>
                    : <input aria-label={p.name} type={p.type === "text" ? "text" : "number"} min={p.min ?? undefined} max={p.max ?? undefined} step={p.step ?? undefined}
                      value={vals[p.name] ?? ""} onChange={(e) => setVals({ ...vals, [p.name]: e.target.value })} />}
                </Field>)}
              </div>
              <div className="row"><Btn reason={reason} onClick={preview} testid="sc-preview">Preview</Btn>
                <Btn variant="primary" reason={reason ?? (!pv ? "Preview first" : !pv.valid ? "Preview reported errors" : null)} onClick={apply} testid="sc-apply"
                  confirm={`Apply ${entry?.label}? It is recorded in the audit trail and the pilot will see only its effects.`}>Apply</Btn></div>
              <ErrorBox error={err} what="Safety controller" />
              {pv && <div style={{ border: "1px solid var(--border)", padding: 8 }} data-testid="sc-preview-result">
                <div className="row"><Tag s={pv.valid ? "VALID" : "INVALID"} label={pv.valid ? "WITHIN BOUNDS" : "REJECTED"} /><b className="grow">{pv.label}</b></div>
                {pv.errors.length > 0 && <ul className="small">{pv.errors.map((e: string) => <li key={e}>{e}</li>)}</ul>}
                <KV rows={[["Effect", pv.effect], ["Affected pilot windows", pv.affected_windows.join(", ")], ["Post-conditions checked", pv.post_conditions.join("; ")],
                  ["Automatic clear", pv.automatic_clear_s ? `${pv.automatic_clear_s} s` : "not automatic"], ["Reversible", pv.reversible ? "yes" : "no (set a new value instead)"], ["Notice", pv.notice]]} />
              </div>}
            </div>}
          </Panel>
          <Panel title="Active conditions" actions={<Btn sm reason={reason ?? (!sc?.active?.length ? "Nothing active" : null)} onClick={() => clear()} confirm="Clear all active safety-controller conditions?">Clear all</Btn>}>
            {!sc ? <Empty>Controller view of the run not available (truth.view required).</Empty> : !sc.active.length ? <Empty>No active conditions.</Empty> :
              sc.active.map((a: any) => <div key={a.id} style={{ borderBottom: "1px solid var(--border)", padding: "6px 0" }}>
                <div className="row"><b className="mono">{a.id}</b><span className="grow">{a.label}</span><span className="small">t {fmt.simt(a.start_s)}{a.end_s ? ` → ${fmt.simt(a.end_s)}` : ""}</span>
                  <Btn sm reason={reason} onClick={() => clear(a.id)}>Clear</Btn></div>
                <div className="small mono">{JSON.stringify(a.params)}{Object.keys(a.detail).length ? ` · ${JSON.stringify(a.detail)}` : ""}</div>
                {a.post_conditions.map((c: any) => <div key={c.expectation} className="small"><Tag s={c.status} /> {c.expectation}{c.latency_s != null ? ` (after ${c.latency_s} s)` : ""}{c.note ? ` — ${c.note}` : ""}</div>)}
              </div>)}
          </Panel>
        </div>
        <Panel title="History (this run)">
          <Table rows={sc?.history ?? []} keyf={(r) => r.id} empty="No conditions applied yet."
            cols={[{ k: "id", h: "ID" }, { k: "label", h: "Condition" }, { k: "by", h: "By" }, { k: "start_s", h: "Start s", num: true },
              { k: "cleared_s", h: "Cleared s", num: true, r: (r) => r.cleared_s ?? "active" }, { k: "clear_reason", h: "Reason" },
              { k: "post_conditions", h: "Post-conditions", r: (r) => <span className="chip-row">{r.post_conditions.map((c: any, i: number) => <Tag key={i} s={c.status} />)}</span> }]} />
        </Panel>
        <div className="small muted">{cat.data?.scope}</div>
      </>}
    </div>
  );
}
