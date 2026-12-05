import { useEffect, useMemo, useState } from "react";
import { api, ApiError, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { BarList, LineChart } from "../components/charts";
import { Btn, Empty, ErrorBox, Field, KV, PageHead, Panel, Table, Tabs, Tag } from "../components/ui";
import { useApi } from "../hooks/useApi";

const STATEMENT = "Quantum-inspired methods run on classical CPU. No quantum hardware is used and no quantum advantage is claimed.";

/** Poll a research run until it leaves queued/running. */
function useRun(id: string | null) {
  const r = useApi<any>(id ? `/api/research/runs/${id}` : null);
  useEffect(() => {
    if (!r.data || !["queued", "running"].includes(r.data.status)) return;
    const t = setTimeout(r.reload, 700); return () => clearTimeout(t);
  }, [r.data, r.reload]);
  return r;
}

/* ===================================================================== FUSION */
export function Fusion() {
  const { can } = useAuth();
  const ds = useApi<any[]>("/api/data/datasets");
  const meth = useApi<any>("/api/research/methods");
  const tb = useApi<any>("/api/research/fusion/textbook-check");
  const list = useApi<any[]>("/api/research/fusion/evaluations");
  const pairs = (ds.data ?? []).filter((d) => d.fixture_family === "LAB-TEMP-PAIR");
  const [did, setDid] = useState(""); const [ms, setMs] = useState<string[]>(["sensor-a-only", "sensor-b-only", "arithmetic-mean", "inverse-variance", "kalman-random-walk"]); const [q, setQ] = useState(1e-4); const [skew, setSkew] = useState(0);
  const [sel, setSel] = useState<string | null>(null); const [err, setErr] = useState<ApiError | null>(null);
  const ev = useApi<any>(sel ? `/api/research/fusion/evaluations/${sel}` : null);
  const R = ev.data?.results;
  return (
    <div>
      <PageHead title="Fusion Workbench" sub="Two-sensor fusion of a static laboratory object (LAB-TEMP-PAIR fixtures). Methods are compared against restricted synthetic reference values with explicit assumption checks; a fused estimate is never presented as more certain than its assumptions allow." />
      <div className="grid g3" style={{ marginBottom: 10 }}>
        <Panel title="Textbook check (inverse variance)">{tb.data ? <KV rows={[["Inputs", `a=${tb.data.inputs.a}, b=${tb.data.inputs.b}, va=${tb.data.inputs.va}, vb=${tb.data.inputs.vb} ${tb.data.inputs.unit}`], ["Expected", `${tb.data.expected.estimate} (var ${tb.data.expected.variance})`], ["Implementation", `${tb.data.implementation.estimate} (var ${tb.data.implementation.variance})`], ["Independent calc", `${tb.data.independent_calculation.estimate} (var ${tb.data.independent_calculation.variance})`], ["Result", <Tag s={tb.data.pass ? "PASS" : "FAIL"} />]]} /> : <Empty>…</Empty>}</Panel>
        <Panel title="New evaluation" className="span2">
          <div className="grid g2">
            <Field label="Dataset (LAB-TEMP-PAIR)" hint={pairs.length ? undefined : "Generate a LAB-TEMP-PAIR dataset in the Synthetic Data Lab first."}><select value={did} onChange={(e) => setDid(e.target.value)}><option value="">Select…</option>{pairs.map((d) => <option key={d.id} value={d.id}>{d.id} · seed {d.seed} · {d.status}</option>)}</select></Field>
            <Field label="Kalman process noise q"><input type="number" step="any" min={1e-9} max={10} value={q} onChange={(e) => setQ(+e.target.value)} /></Field>
            <Field label="Clock skew of reading B (samples, −50…50)" hint="Laboratory stimulus: tests the time-alignment check and the conservative fallback."><input aria-label="Clock skew samples" type="number" min={-50} max={50} step={1} value={skew} onChange={(e) => setSkew(Math.round(+e.target.value))} /></Field>
          </div>
          <div className="chip-row" style={{ margin: "8px 0" }}>{Object.entries(meth.data?.fusion ?? {}).map(([m, d]: any) => <label key={m} className="row small" title={d.description}><input type="checkbox" checked={ms.includes(m)} onChange={(e) => setMs(e.target.checked ? [...ms, m] : ms.filter((x) => x !== m))} />{m}</label>)}</div>
          <Btn variant="primary" reason={!can("research.run") ? "Requires research.run" : !did ? "Select a dataset" : !ms.length ? "Select at least one method" : null}
            onClick={async () => { setErr(null); try { const r = await api("/api/research/fusion/evaluations", { body: { dataset_id: did, methods: ms, q, clock_skew_samples: skew } }); setSel(r.id); list.reload(); } catch (e) { setErr(e as ApiError); } }}>Run evaluation</Btn>
          <ErrorBox error={err} />
        </Panel>
      </div>
      <div className="grid" style={{ gridTemplateColumns: "minmax(0,0.8fr) minmax(0,2fr)" }}>
        <Panel title="Evaluations" flush><Table rows={list.data} onRow={(r) => setSel(r.id)} sel={sel} max={600} cols={[{ k: "id", h: "ID" }, { k: "dataset_id", h: "Dataset" }, { k: "created_at", h: "At", r: (r) => fmt.time(r.created_at) }]} /></Panel>
        <Panel title={sel ?? "Result"}>
          {!R ? <Empty>Select or run an evaluation.</Empty> : <div className="col">
            {ev.data.note && <div className="banner">{ev.data.note}</div>}
            <h4>Assumption checks</h4>
            <Table rows={R.assumption_checks} cols={[{ k: "id", h: "Check" }, { k: "description", h: "Assumption" }, { k: "result", h: "Result", r: (r) => <Tag s={r.result} /> }, { k: "detail", h: "Detail" }]} />
            <h4>Method comparison (vs restricted reference)</h4>
            <Table rows={Object.entries(R.methods).map(([m, v]: any) => ({ id: m, m, ...v }))} cols={[{ k: "m", h: "Method" }, { k: "status", h: "Status", r: (r) => <Tag s={r.status} /> }, { k: "rmse", h: "RMSE", num: true }, { k: "mae", h: "MAE", num: true }, { k: "bias", h: "Bias", num: true }, { k: "max_abs_error", h: "Max |e|", num: true },
              { k: "mean_reported_sigma", h: "Mean σ reported", num: true }, { k: "coverage_95", h: "95% coverage", num: true, r: (r) => r.coverage_95 == null ? "n/a (no uncertainty model)" : `${(r.coverage_95 * 100).toFixed(1)}%` }, { k: "estimates_missing", h: "Missing", num: true }]} />
            <BarList unit="°C" rows={Object.entries(R.methods).map(([m, v]: any) => ({ label: `${m} RMSE`, v: v.rmse }))} />
            <LineChart height={190} xLabel="sample" yLabel="°C" series={Object.entries(R.methods).filter(([m]) => ["sensor-a-only", "inverse-variance", "kalman-random-walk"].includes(m)).slice(0, 3).map(([m, v]: any) => ({ name: m, points: v.series.index.map((i: number, k: number) => [i, v.series.estimate[k]]) }))} />
            <div className="small muted">Coverage = fraction of reference values inside the reported 95% interval (ideal ≈ 0.95). Values are synthetic laboratory data.</div>
          </div>}
        </Panel>
      </div>
    </div>
  );
}

/* ===================================================================== QIO */
export function QIO() {
  const { can } = useAuth();
  const meth = useApi<any>("/api/research/methods");
  const bms = useApi<any[]>("/api/research/benchmarks?domain=qio");
  const runs = useApi<any[]>("/api/research/runs?domain=qio", 4000);
  const [pc, setPc] = useState("maxcut"); const [size, setSize] = useState(16); const [seed, setSeed] = useState(1);
  const [bid, setBid] = useState(""); const [ms, setMs] = useState<string[]>(["greedy-1flip", "simulated-annealing", "tabu-search", "sqa-pimc", "simulated-bifurcation"]);
  const [reps, setReps] = useState(5); const [lim, setLim] = useState(1.0);
  const [sel, setSel] = useState<string | null>(null); const [err, setErr] = useState<ApiError | null>(null);
  const run = useRun(sel);
  const S = run.data?.summary;
  return (
    <div>
      <PageHead title="QIO Benchmarking" sub={<>Quantum-inspired optimisation versus classical baselines on generated QUBO instances, with repeated seeded runs, wall/CPU time, memory and gap to a reference (proven optimum by exhaustive search for n ≤ 20, otherwise best known). {STATEMENT}</>} />
      <div className="grid g2" style={{ marginBottom: 10 }}>
        <Panel title="1 · Benchmark instance">
          <div className="grid g3">
            <Field label="Problem class"><select value={pc} onChange={(e) => setPc(e.target.value)}>{meth.data?.qio_problem_classes.map((c: string) => <option key={c}>{c}</option>)}</select></Field>
            <Field label="Size n (4–200)"><input type="number" min={4} max={200} value={size} onChange={(e) => setSize(+e.target.value)} /></Field>
            <Field label="Seed"><input type="number" min={0} value={seed} onChange={(e) => setSeed(+e.target.value)} /></Field>
          </div>
          <Btn reason={can("research.run") ? null : "Requires research.run"} onClick={async () => { setErr(null); try { const b = await api("/api/research/benchmarks", { body: { problem_class: pc, size, seed } }); setBid(b.id); bms.reload(); } catch (e) { setErr(e as ApiError); } }}>Create instance</Btn>
          <div className="hr" />
          <Field label="Instance"><select value={bid} onChange={(e) => setBid(e.target.value)}><option value="">Select…</option>{bms.data?.map((b) => <option key={b.id} value={b.id}>{b.id} · {b.name} · ref {b.reference_solution?.kind ?? "none"}</option>)}</select></Field>
        </Panel>
        <Panel title="2 · Methods and run">
          <Table rows={Object.entries(meth.data?.qio ?? {}).map(([m, d]: any) => ({ id: m, m, ...d }))} cols={[{ k: "sel", h: "", r: (r) => <input type="checkbox" aria-label={r.m} checked={ms.includes(r.m)} onChange={(e) => setMs(e.target.checked ? [...ms, r.m] : ms.filter((x) => x !== r.m))} /> },
            { k: "m", h: "Method" }, { k: "family", h: "Family", r: (r) => <Tag s={r.family === "quantum-inspired" ? "accent" : "neutral"} label={r.family} /> }, { k: "description", h: "Description", r: (r) => <span className="small">{r.description}</span> }]} />
          <div className="grid g2" style={{ marginTop: 6 }}>
            <Field label="Repetitions (1–50)"><input type="number" min={1} max={50} value={reps} onChange={(e) => setReps(+e.target.value)} /></Field>
            <Field label="Runtime limit per run s"><input type="number" step={0.1} min={0.05} max={60} value={lim} onChange={(e) => setLim(+e.target.value)} /></Field>
          </div>
          <Btn variant="primary" reason={!can("research.run") ? "Requires research.run" : !bid ? "Select an instance" : !ms.length ? "Select methods" : null}
            onClick={async () => { setErr(null); try { const r = await api("/api/research/qio/runs", { body: { benchmark_id: bid, methods: ms, repetitions: reps, runtime_limit_s: lim } }); setSel(r.id); runs.reload(); } catch (e) { setErr(e as ApiError); } }}>Submit run</Btn>
          <ErrorBox error={err} />
        </Panel>
      </div>
      <div className="grid" style={{ gridTemplateColumns: "minmax(0,0.8fr) minmax(0,2fr)" }}>
        <Panel title="Runs" flush><Table rows={runs.data} onRow={(r) => setSel(r.id)} sel={sel} max={620} cols={[{ k: "id", h: "Run" }, { k: "benchmark_id", h: "Instance" }, { k: "status", h: "Status", r: (r) => <Tag s={r.status === "completed" ? "COMPLETED" : r.status === "failed" ? "FAILED" : "pending"} label={r.status} /> }]} /></Panel>
        <Panel title={sel ?? "Run result"}>
          {!run.data ? <Empty>Select or submit a run.</Empty> : run.data.status !== "completed" ? <div className="col"><Tag s={run.data.status === "failed" ? "FAILED" : "pending"} label={run.data.status.toUpperCase()} />{run.data.error && <div className="err">{run.data.error}</div>}</div> : <div className="col">
            <KV rows={[["Reference", `${S.reference} (${S.reference_kind})`], ["Environment", `${run.data.environment.platform} · ${run.data.environment.cpu_count} CPU · ${run.data.environment.accelerator}`], ["Statement", STATEMENT]]} />
            <Table rows={Object.entries(S.per_method).map(([m, v]: any) => ({ id: m, m, ...v }))} cols={[{ k: "m", h: "Method" }, { k: "family", h: "Family" }, { k: "objective_best", h: "Best obj.", num: true }, { k: "objective_mean", h: "Mean obj.", num: true },
              { k: "objective_std", h: "Std", num: true }, { k: "gap_mean", h: "Mean gap", num: true, r: (r) => r.gap_mean == null ? "—" : `${(100 * r.gap_mean).toFixed(2)}%` }, { k: "reference_hit_rate", h: "Hit rate", num: true, r: (r) => r.reference_hit_rate == null ? "—" : `${(100 * r.reference_hit_rate).toFixed(0)}%` },
              { k: "feasibility_rate", h: "Feasible", num: true, r: (r) => `${(100 * r.feasibility_rate).toFixed(0)}%` }, { k: "wall_ms_median", h: "Wall ms (median)", num: true }, { k: "cpu_ms_mean", h: "CPU ms", num: true }, { k: "peak_memory_kb_max", h: "Peak KB", num: true }]} />
            <h4>Median wall time (MEASURED on this host)</h4>
            <BarList unit="ms" rows={Object.entries(S.per_method).map(([m, v]: any) => ({ label: m, v: v.wall_ms_median }))} />
            {S.ranking && <div className="small muted">Ranking (by mean objective, then time): {Array.isArray(S.ranking) ? S.ranking.join(" > ") : JSON.stringify(S.ranking)}</div>}
            <details><summary className="small">Per-repetition metrics ({run.data.metrics.length})</summary>
              <Table rows={run.data.metrics} keyf={(r) => String(r.id)} max={300} cols={[{ k: "method", h: "Method" }, { k: "repetition", h: "#", num: true }, { k: "seed", h: "Seed", num: true }, { k: "objective", h: "Objective", num: true }, { k: "feasible", h: "Feasible" }, { k: "wall_time_ms", h: "Wall ms", num: true }, { k: "iterations", h: "Iter", num: true }, { k: "gap_to_reference", h: "Gap", num: true }]} /></details>
          </div>}
        </Panel>
      </div>
    </div>
  );
}

/* ===================================================================== NAVIGATION */
export function Navigation() {
  const { can } = useAuth();
  const graphs = useApi<any[]>("/api/research/navigation/graphs");
  const runs = useApi<any[]>("/api/research/runs?domain=navigation", 4000);
  const [gid, setGid] = useState(""); const [rows, setRows] = useState(5); const [cols, setCols] = useState(5); const [seed, setSeed] = useState(1);
  const g = useApi<any>(gid ? `/api/research/navigation/graphs/${gid}` : null);
  const [o, setO] = useState<string | null>(null); const [d, setD] = useState<string | null>(null);
  const [edge, setEdge] = useState<any>(null); const [ms, setMs] = useState(["dijkstra", "astar", "bellman-ford", "qubo-sa", "qubo-sqa"]);
  const [sel, setSel] = useState<string | null>(null); const [err, setErr] = useState<ApiError | null>(null);
  const run = useRun(sel);
  const [show, setShow] = useState("dijkstra");
  return (
    <div>
      <PageHead title="Civilian Navigation" sub={<>Route optimisation on fictional town road graphs (civilian, non-operational). Classical shortest-path algorithms are compared with a QUBO edge-selection formulation; QUBO solutions are checked for feasibility and reported as infeasible when the decoded edges are not a connected path. {STATEMENT}</>} />
      <RouteSafety />
      <div className="grid" style={{ gridTemplateColumns: "minmax(0,1.6fr) minmax(0,1fr)" }}>
        <Panel title={g.data ? `${g.data.name} · rev ${g.data.revision} · ${g.data.graph.nodes.length} nodes / ${g.data.graph.edges.length} roads` : "Road graph"} actions={<select value={gid} onChange={(e) => { setGid(e.target.value); setO(null); setD(null); setEdge(null); }} aria-label="Graph"><option value="">Select graph…</option>{graphs.data?.map((x) => <option key={x.id} value={x.id}>{x.id} · {x.name} r{x.revision}</option>)}</select>}>
          {g.data ? <GraphSvg g={g.data.graph} o={o} d={d} edge={edge?.id} path={run.data?.paths?.[show] ?? null}
            onNode={(id) => { if (!o || (o && d)) { setO(id); setD(null); } else if (id !== o) setD(id); }} onEdge={(e) => setEdge({ ...e })} /> : <Empty>Create or select a graph.</Empty>}
          <div className="small muted">Click a node to set the origin, then another for the destination. Click a road to edit closures or congestion/weather multipliers (edits create a new immutable revision).</div>
        </Panel>
        <div className="col">
          <Panel title="Graph">
            <div className="grid g3"><Field label="Rows"><input type="number" min={2} max={20} value={rows} onChange={(e) => setRows(+e.target.value)} /></Field><Field label="Cols"><input type="number" min={2} max={20} value={cols} onChange={(e) => setCols(+e.target.value)} /></Field><Field label="Seed"><input type="number" min={0} value={seed} onChange={(e) => setSeed(+e.target.value)} /></Field></div>
            <Btn reason={can("research.run") ? null : "Requires research.run"} onClick={async () => { setErr(null); try { const r = await api("/api/research/navigation/graphs", { body: { rows, cols, seed } }); await graphs.reload(); setGid(r.id); } catch (e) { setErr(e as ApiError); } }}>Generate fictional town</Btn>
          </Panel>
          {edge && <Panel title={`Road ${edge.id}`}>
            <KV rows={[["Length", `${edge.length_m} m`], ["Speed limit", `${edge.speed_kmh} km/h`]]} />
            <label className="row"><input type="checkbox" checked={!!edge.closed} onChange={(e) => setEdge({ ...edge, closed: e.target.checked })} /> Closed</label>
            <div className="grid g2"><Field label="Congestion ×(1–10)"><input type="number" min={1} max={10} step={0.5} value={edge.congestion ?? 1} onChange={(e) => setEdge({ ...edge, congestion: +e.target.value })} /></Field>
              <Field label="Weather ×(1–10)"><input type="number" min={1} max={10} step={0.5} value={edge.weather ?? 1} onChange={(e) => setEdge({ ...edge, weather: +e.target.value })} /></Field></div>
            <Btn reason={can("navigation.edit") ? null : "Requires navigation.edit"} onClick={async () => { setErr(null); try { const r = await api(`/api/research/navigation/graphs/${gid}/revisions`, { body: { edits: [{ edge_id: edge.id, closed: !!edge.closed, congestion: edge.congestion ?? 1, weather: edge.weather ?? 1 }] } }); await graphs.reload(); setGid(r.id); setEdge(null); } catch (e) { setErr(e as ApiError); } }}>Save as new revision</Btn>
          </Panel>}
          <Panel title="Route run">
            <KV rows={[["Origin", o ?? "—"], ["Destination", d ?? "—"]]} />
            <div className="chip-row" style={{ margin: "6px 0" }}>{["dijkstra", "astar", "bellman-ford", "qubo-sa", "qubo-sqa"].map((m) => <label key={m} className="row small"><input type="checkbox" checked={ms.includes(m)} onChange={(e) => setMs(e.target.checked ? [...ms, m] : ms.filter((x) => x !== m))} />{m}</label>)}</div>
            <Btn variant="primary" reason={!can("research.run") ? "Requires research.run" : !o || !d ? "Select origin and destination on the map" : null}
              onClick={async () => { setErr(null); try { const r = await api("/api/research/navigation/runs", { body: { graph_id: gid, origin: o, destination: d, methods: ms } }); setSel(r.id); setShow(ms[0]); runs.reload(); } catch (e) { setErr(e as ApiError); } }}>Compute routes</Btn>
            <ErrorBox error={err} />
          </Panel>
        </div>
      </div>
      <div className="grid" style={{ gridTemplateColumns: "minmax(0,0.8fr) minmax(0,2fr)", marginTop: 10 }}>
        <Panel title="Runs" flush><Table rows={runs.data} onRow={(r) => { setSel(r.id); if (r.parameters?.graph_id) { setGid(r.parameters.graph_id); setO(r.parameters.origin); setD(r.parameters.destination); } }} sel={sel} max={360} cols={[{ k: "id", h: "Run" }, { k: "status", h: "Status", r: (r) => <Tag s={r.status === "completed" ? "COMPLETED" : r.status === "failed" ? "FAILED" : "pending"} label={r.status} /> }, { k: "created_at", h: "At", r: (r) => fmt.time(r.created_at) }]} /></Panel>
        <Panel title={sel ?? "Route comparison"} actions={run.data?.paths && <select value={show} onChange={(e) => setShow(e.target.value)} aria-label="Path shown on map">{Object.keys(run.data.paths).map((m) => <option key={m}>{m}</option>)}</select>}>
          {!run.data ? <Empty>Run a route comparison.</Empty> : run.data.status !== "completed" ? <Tag s={run.data.status === "failed" ? "FAILED" : "pending"} label={run.data.status} /> :
            <Table rows={run.data.metrics} keyf={(r) => String(r.id)} cols={[{ k: "method", h: "Method" }, { k: "feasible", h: "Feasible", r: (r) => <Tag s={r.feasible ? "VALID" : "INVALID"} label={r.feasible ? "FEASIBLE" : "INFEASIBLE"} /> },
              { k: "objective", h: "Travel time s", num: true, r: (r) => r.objective == null ? "—" : r.objective.toFixed(1) }, { k: "gap_to_reference", h: "Gap", num: true, r: (r) => r.gap_to_reference == null ? "—" : `${(100 * r.gap_to_reference).toFixed(2)}%` },
              { k: "wall_time_ms", h: "Wall ms", num: true }, { k: "iterations", h: "Iterations", num: true }, { k: "extra", h: "Notes", r: (r) => <span className="small">{r.extra?.explanation ?? r.extra?.reason ?? (r.extra?.variables ? `${r.extra.variables} QUBO variables` : "")}</span> }]} />}
          {run.data?.summary?.note && <div className="small muted">{run.data.summary.note}</div>}
        </Panel>
      </div>
    </div>
  );
}

function GraphSvg({ g, o, d, edge, path, onNode, onEdge }: { g: any; o: string | null; d: string | null; edge?: string; path: string[] | null; onNode: (id: string) => void; onEdge: (e: any) => void }) {
  const { xs, ys } = useMemo(() => ({ xs: g.nodes.map((n: any) => n.x), ys: g.nodes.map((n: any) => n.y) }), [g]);
  const x0 = Math.min(...xs) - 200, x1 = Math.max(...xs) + 200, y0 = Math.min(...ys) - 200, y1 = Math.max(...ys) + 200;
  const pos = Object.fromEntries(g.nodes.map((n: any) => [n.id, n]));
  const onPath = new Set<string>();
  if (path) for (let i = 0; i < path.length - 1; i++) { onPath.add(`${path[i]}|${path[i + 1]}`); onPath.add(`${path[i + 1]}|${path[i]}`); }
  return (
    <svg viewBox={`${x0} ${-y1} ${x1 - x0} ${y1 - y0}`} style={{ width: "100%", maxHeight: 560, background: "var(--carbon-black)" }} role="img" aria-label="Fictional road graph">
      {g.edges.map((e: any) => {
        const a = pos[e.a], b = pos[e.b]; const hot = onPath.has(`${e.a}|${e.b}`); const mult = (e.congestion ?? 1) * (e.weather ?? 1);
        return <g key={e.id} onClick={() => onEdge(e)} style={{ cursor: "pointer" }}>
          <line x1={a.x} y1={-a.y} x2={b.x} y2={-b.y} stroke="transparent" strokeWidth={60} />
          <line x1={a.x} y1={-a.y} x2={b.x} y2={-b.y} stroke={e.closed ? "var(--critical-red)" : hot ? "var(--series-1)" : mult > 1 ? "var(--caution-amber)" : "var(--muted-titanium)"} strokeWidth={hot ? 34 : edge === e.id ? 26 : 12} strokeDasharray={e.closed ? "40 30" : undefined} />
        </g>;
      })}
      {g.nodes.map((n: any) => <g key={n.id} onClick={() => onNode(n.id)} style={{ cursor: "pointer" }}>
        <circle cx={n.x} cy={-n.y} r={n.id === o || n.id === d ? 70 : 40} fill={n.id === o ? "var(--nominal-green)" : n.id === d ? "var(--instrument-white)" : "var(--gunmetal)"} stroke="var(--armour-graphite)" strokeWidth={14} />
        {(n.id === o || n.id === d) && <text x={n.x} y={-n.y - 95} textAnchor="middle" fill="var(--instrument-white)" fontSize={110} fontFamily="var(--font-mono)">{n.id === o ? "A" : "B"} {n.id}</text>}
      </g>)}
    </svg>
  );
}


/** TR-20: route-safety research check over fictional procedural terrain (terrain clearance and fictional area notices only). */
function RouteSafety() {
  const worlds = useApi<any>("/api/terrain/worlds");
  const [wid, setWid] = useState("FT-HIGHLANDS-02");
  const [wps, setWps] = useState("-20000,-12000; 0,0; 15000,10000");
  const [alt, setAlt] = useState(3500); const [sig, setSig] = useState(50);
  const [res, setRes] = useState<any>(null); const [err, setErr] = useState<ApiError | null>(null);
  const list: any[] = Array.isArray(worlds.data) ? worlds.data : worlds.data?.worlds ?? [];
  const parse = () => wps.split(";").map((p) => p.trim()).filter(Boolean).map((p) => { const [x, y] = p.split(",").map(Number); return { x_m: x, y_m: y }; });
  return (
    <Panel title="Route safety over fictional terrain" style={{ marginBottom: 10 }}>
      <div className="grid g4">
        <Field label="Fictional world"><select aria-label="Fictional world" value={wid} onChange={(e) => setWid(e.target.value)}>{list.map((w) => <option key={`${w.world_id}-${w.revision}`} value={w.world_id}>{w.world_id} r{w.revision}</option>)}</select></Field>
        <Field label="Waypoints x,y (m); separated by ;"><input aria-label="Waypoints" value={wps} onChange={(e) => setWps(e.target.value)} /></Field>
        <Field label="Altitude (m)"><input aria-label="Route altitude" type="number" min={100} max={12000} value={alt} onChange={(e) => setAlt(+e.target.value)} /></Field>
        <Field label="Position σ (m)"><input aria-label="Position sigma" type="number" min={1} max={1000} value={sig} onChange={(e) => setSig(+e.target.value)} /></Field>
      </div>
      <Btn variant="primary" testid="route-safety-run" onClick={async () => { setErr(null); try { setRes(await api(`/api/terrain/worlds/${wid}/route-safety`, { body: { waypoints: parse(), altitude_m: alt, position_sigma_m: sig } })); } catch (e) { setErr(e as ApiError); } }}>Check route</Btn>
      <ErrorBox error={err} what="Route safety" />
      {res && <div className="col" style={{ marginTop: 8 }} data-testid="route-safety-result">
        <div className="row"><b>Overall</b> <Tag s={res.overall === "CLEAR" ? "VALID" : res.overall === "REVIEW" ? "caution" : "critical"} label={res.overall} /> <span className="small muted">{res.basis}</span> <span className="tag neutral dashed">{res.notice}</span></div>
        <Table rows={res.legs} keyf={(l) => String(l.leg)} cols={[{ k: "leg", h: "Leg", num: true }, { k: "length_m", h: "Length km", num: true, r: (l) => (l.length_m / 1000).toFixed(1) },
          { k: "lowest_clearance_m", h: "Lowest clearance m", num: true }, { k: "max_published_safe_clearance_m", h: "Safe clearance m", num: true },
          { k: "restricted_areas_crossed", h: "Fictional areas", r: (l) => l.restricted_areas_crossed.join(", ") || "—" }, { k: "high_terrain_zones_crossed", h: "High-terrain zones", r: (l) => l.high_terrain_zones_crossed.length },
          { k: "assessment", h: "Assessment", r: (l) => <Tag s={l.assessment} /> }]} />
        <div className="small muted">Limitations: {res.limitations.join("; ")}.</div>
      </div>}
    </Panel>
  );
}
