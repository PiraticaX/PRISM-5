import { useEffect, useState, type ComponentType, type ReactNode } from "react";
import { api, ApiError, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { useLive } from "../hooks/LiveContext";
import { NoRun } from "./exp";
import { AdvisoryList, SubsystemGrid } from "./live";
import { Btn, Empty, ErrorBox, KV, Table, Tag, Val } from "./ui";

/** Release 1.1 pilot windows (TR-15). Every window shows observation-derived products only; the server strips
 *  reference truth before frames reach pilot and visitor roles (TR-16). Each window carries the common status bar. */

const FT = 0.3048;
const lab = (dt?: string) => <Tag s={dt ?? "UNAVAILABLE"} />;

export function WindowStatusBar({ name }: { name: string }) {
  const { frame, eid, state, lastAt, rateHz } = useLive();
  const [, tick] = useState(0);
  useEffect(() => { const iv = setInterval(() => tick((x) => x + 1), 1000); return () => clearInterval(iv); }, []);
  const age = lastAt ? (Date.now() - lastAt) / 1000 : null;
  return (
    <div className="statusbar" data-testid={`wsb-${name}`} style={{ minHeight: 26, alignItems: "center", flexWrap: "wrap" }}>
      <b className="din">{name.toUpperCase()}</b>
      <span>RUN <b className="mono">{eid ?? "—"}</b></span>
      <span>LINK <Tag s={age != null && age > 3 && state === "live" ? "STALE" : state} /></span>
      <span>SIM {frame ? fmt.simt(frame.sim_time_s) : "—"}</span>
      <span title="Age of the last frame received by this window">FRAME AGE {age != null ? `${age.toFixed(1)} s` : "—"}</span>
      <span>{frame?.state ? <Tag s={frame.state} /> : null}</span>
      <span title="Frames per second received by this window (measured in the browser)">{rateHz != null ? `${rateHz.toFixed(1)} Hz` : "—"}</span>
      <span title="Measured server processing p95 versus the 40 ms laboratory budget">BUDGET {frame?.timing ? <Tag s={frame.timing.verdict} /> : "—"}</span>
      <span className="grow" /><span className="small">FICTIONAL PROCEDURAL TERRAIN · SYNTHETIC DATA · NOT FOR OPERATIONAL USE</span>
    </div>
  );
}

function Win({ name, children }: { name: string; children: (frame: any, eid: string) => ReactNode }) {
  const { frame, eid } = useLive();
  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", minHeight: 0 }}>
      <WindowStatusBar name={name} />
      <div style={{ flex: 1, overflow: "auto", padding: 10 }}>
        {!eid ? <NoRun what={`the ${name} window`} /> : !frame ? <Empty>Waiting for the first frame…</Empty> : children(frame, eid)}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- navigation
export function NavigationView({ frame }: { frame: any }) {
  const n = frame.navigation ?? {};
  return <div className="col">
    <KV rows={[["Mode", <><Tag s={n.mode?.startsWith("GNSS+INS") ? "VALID" : n.mode === "UNAVAILABLE" ? "UNAVAILABLE" : "DEGRADED"} label={n.mode ?? "UNAVAILABLE"} /> {lab(n.data_type)}</>],
      ["Position (fictional frame)", n.x_m != null ? <span className="mono">x {n.x_m.toFixed(0)} m · y {n.y_m.toFixed(0)} m</span> : <Tag s="UNAVAILABLE" />],
      ["Position uncertainty (1σ per axis)", n.sigma_m != null ? `${n.sigma_m} m` : "—"],
      ["Ground speed / track", n.ground_speed_kt != null ? `${n.ground_speed_kt.toFixed(0)} kt · ${n.track_deg?.toFixed(0)}°` : "—"],
      ["GNSS innovation / gate", n.innovation_m != null ? `${n.innovation_m} m / ${n.gate_m} m` : "—"],
      ["GNSS status", <Tag s={n.gnss_status} />], ["INS status", <Tag s={n.ins_status} />],
      ["Time since GNSS fix", n.time_since_fix_s != null ? `${n.time_since_fix_s} s` : "—"],
      ["Reason", n.reason ?? "—"], ["Basis", <span className="small">{n.basis ?? "—"}</span>]]} />
    <div className="small muted">GNSS is withheld — never silently fused — when it disagrees with the inertial prediction beyond the gate. The estimate then coasts on INS with growing, declared uncertainty.</div>
  </div>;
}

// ---------------------------------------------------------------- terrain
function TerrainProfile({ ta }: { ta: any }) {
  const pts = ta.projection?.points ?? [];
  if (!pts.length) return <Empty>No projection: ground speed, track or vertical speed unavailable.</Empty>;
  const W = 600, H = 200, L = 56, B = 22, T = 10, R = 14;
  const all = pts.flatMap((p: any) => [p.altitude_m + p.band_m, p.altitude_m - p.band_m, p.terrain_m ?? p.altitude_m]).concat([ta.altitude_m, ta.terrain_conservative_m]);
  const lo = Math.min(...all) - 50, hi = Math.max(...all) + 50;
  const X = (t: number) => L + ((W - L - R) * t) / 60, Y = (v: number) => T + ((H - T - B) * (hi - v)) / (hi - lo);
  const line = (k: string, off = 0) => [[0, k === "terrain_m" ? ta.terrain_conservative_m : ta.altitude_m], ...pts.map((p: any) => [p.t_s, p[k] == null ? null : p[k] + off * p.band_m])]
    .filter((p) => p[1] != null).map((p, i) => `${i ? "L" : "M"}${X(p[0] as number)},${Y(p[1] as number)}`).join(" ");
  const band = `${line("altitude_m", 1)} ${[...pts].reverse().map((p: any) => `L${X(p.t_s)},${Y(p.altitude_m - p.band_m)}`).join(" ")} L${X(0)},${Y(ta.altitude_m)} Z`;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", maxWidth: 760 }} role="img" aria-label="Terrain clearance projection">
      {[lo, (lo + hi) / 2, hi].map((v) => <g key={v}><line x1={L} x2={W - R} y1={Y(v)} y2={Y(v)} stroke="var(--border)" /><text x={L - 8} y={Y(v) + 3} textAnchor="end" fontSize="10" fill="var(--muted)">{v.toFixed(0)}</text></g>)}
      {[0, 15, 30, 45, 60].map((t) => <text key={t} x={X(t)} y={H - 6} textAnchor="middle" fontSize="10" fill="var(--muted)">+{t}s</text>)}
      <path d={band} fill="var(--series-1)" opacity={0.15} />
      <path d={line("altitude_m")} stroke="var(--series-1)" strokeWidth={2} fill="none" />
      <path d={line("terrain_m")} stroke="var(--series-2)" strokeWidth={2} fill="none" strokeDasharray="6 3" />
      <line x1={L} x2={W - R} y1={Y(ta.safe_clearance_m)} y2={Y(ta.safe_clearance_m)} stroke="var(--caution)" strokeDasharray="2 3" />
      <text x={W - R} y={Y(ta.safe_clearance_m) - 3} textAnchor="end" fontSize="10" fill="var(--caution)">safe clearance {ta.safe_clearance_m.toFixed(0)} m</text>
    </svg>
  );
}

export function TerrainView({ frame }: { frame: any }) {
  const ta = frame.terrain_awareness ?? {};
  if (ta.status !== "AVAILABLE") return <div className="col"><Tag s="UNAVAILABLE" /> <div>{ta.reason ?? "Terrain awareness unavailable."}</div>
    <div className="small muted">The absence of a terrain caution does not indicate terrain clearance when terrain awareness is unavailable.</div></div>;
  const pr = ta.projection;
  return <div className="col">
    <div className="row"><Tag s={ta.assessment === "CLEAR" ? "VALID" : ta.assessment === "REVIEW" ? "caution" : "critical"} label={ta.assessment} />
      <span className="small muted grow">{ta.assessment_basis}</span><span className="tag neutral dashed">{ta.notice}</span></div>
    <KV rows={[["World / tile", `${ta.world_id} · ${ta.tile_id} · ${ta.terrain_class}`], ["Altitude", `${ta.altitude_m.toFixed(0)} m (${(ta.altitude_m / FT).toFixed(0)} ft) · ${ta.altitude_validity}`],
      ["Terrain at position / conservative", `${ta.terrain_elevation_m?.toFixed(0) ?? "—"} m / ${ta.terrain_conservative_m.toFixed(0)} m (max within ${ta.search_radius_m.toFixed(0)} m)`],
      ["Height above terrain", <b>{ta.height_above_terrain_m.toFixed(0)} m</b>], ["Published safe clearance", `${ta.safe_clearance_m.toFixed(0)} m (${(ta.safe_clearance_m / FT).toFixed(0)} ft)${ta.below_safe_clearance ? " · BELOW" : ""}`],
      ["Radio altimeter", ta.radio_altitude?.value != null ? <Val m={ta.radio_altitude} d={0} /> : <Tag s={ta.radio_altitude?.validity} label={`${ta.radio_altitude?.validity ?? "UNKNOWN"}${ta.radio_altitude?.reason ? ` — ${ta.radio_altitude.reason}` : ""}`} />],
      ["Cross-check", <><Tag s={ta.cross_check.status === "AGREE" ? "VALID" : ta.cross_check.status === "DISAGREE" ? "CONFLICTING" : "NOT_APPLICABLE"} label={ta.cross_check.status} /> <span className="small">{ta.cross_check.difference_m != null ? `Δ ${ta.cross_check.difference_m} m (tolerance ${ta.cross_check.tolerance_m} m)` : ta.cross_check.reason}</span></>]]} />
    <h4>60 s projection {lab(pr?.data_type)}</h4>
    <TerrainProfile ta={ta} />
    {pr && <div className="small"><div>Altitude (solid, with ±3σ band) and conservative terrain (dashed). Minimum projected clearance <b>{pr.min_clearance_m?.toFixed(0) ?? "—"} m</b> at +{pr.min_at_s ?? "—"} s.</div>
      <div className="muted">{pr.label}. Invalidation: {pr.invalidation_rule}. {pr.uncertainty}</div></div>}
  </div>;
}

// ---------------------------------------------------------------- traffic
export function TrafficView({ frame }: { frame: any }) {
  const tr: any[] = frame.traffic ?? [];
  const n = frame.navigation ?? {};
  const R = 30000, S = 260;
  return <div className="col">
    <div className="row" style={{ alignItems: "flex-start", gap: 16, flexWrap: "wrap" }}>
      <svg viewBox={`${-S} ${-S} ${2 * S} ${2 * S}`} style={{ width: 300, height: 300, background: "var(--bg)", border: "1px solid var(--border)" }} role="img" aria-label="Neutral traffic plan view, north up">
        {[10000, 20000, 30000].map((r) => <circle key={r} r={(r / R) * S * 0.95} fill="none" stroke="var(--border)" />)}
        <text x={0} y={-S + 14} textAnchor="middle" fontSize="11" fill="var(--muted)">N · 10/20/30 km</text>
        <path d="M0,-9 L6,7 L0,3 L-6,7 Z" fill="var(--accent)" transform={`rotate(${n.track_deg ?? 0})`} />
        {tr.filter((t) => t.range_m != null && t.range_m < R).map((t) => {
          const x = ((t.x_m - n.x_m) / R) * S * 0.95, y = -((t.y_m - n.y_m) / R) * S * 0.95;
          return <g key={t.track_id} opacity={t.status === "STALE" ? 0.4 : 1}>
            {t.cooperative ? <rect x={x - 5} y={y - 5} width={10} height={10} fill="none" stroke="var(--fg)" strokeWidth={1.5} /> : <path d={`M${x},${y - 6} L${x + 6},${y + 5} L${x - 6},${y + 5} Z`} fill="none" stroke="var(--fg)" strokeDasharray="2 2" />}
            <text x={x + 8} y={y + 4} fontSize="10" fill="var(--fg)">{t.track_id}{t.rel_alt_m != null ? ` ${t.rel_alt_m > 0 ? "+" : ""}${Math.round(t.rel_alt_m / 30.48)}` : " ?"}</text>
          </g>;
        })}
      </svg>
      <div className="small muted" style={{ maxWidth: 380 }}>Neutral, synthetic civil traffic only. Squares: cooperative reports; dashed triangles: range-bearing sensing only (no altitude). Labels show relative altitude in hundreds of feet. Closest-approach values are PREDICTIONS under a constant-velocity assumption. No identification, intent or classification beyond "neutral civil (synthetic)" is made.</div>
    </div>
    <Table rows={tr} keyf={(r) => r.track_id} max={360} empty="No traffic tracks."
      cols={[{ k: "track_id", h: "Track", r: (t) => <span className="mono">{t.track_id}</span> }, { k: "status", h: "Status", r: (t) => <Tag s={t.status} /> },
        { k: "range_m", h: "Range km", num: true, r: (t) => t.range_m != null ? (t.range_m / 1000).toFixed(1) : "—" }, { k: "bearing_deg", h: "Brg°", num: true },
        { k: "rel_alt_m", h: "Rel alt ft", num: true, r: (t) => t.rel_alt_m != null ? (t.rel_alt_m / FT).toFixed(0) : "UNKNOWN" },
        { k: "sigma_m", h: "σ m", num: true }, { k: "sources", h: "Sources", r: (t) => <span className="small">{t.sources.join(", ") || "—"}</span> },
        { k: "cpa", h: "CPA (PREDICTION)", r: (t) => t.cpa ? <span className="small">{(t.cpa.distance_m / 1000).toFixed(1)} km ±{(t.cpa.uncertainty_m / 1000).toFixed(1)} in {t.cpa.t_s} s</span> : "—" },
        { k: "visual_contact", h: "Visual", r: (t) => t.visual_contact ? "yes" : "no" }]} />
  </div>;
}

// ---------------------------------------------------------------- weather
export function WeatherView({ frame }: { frame: any }) {
  const w = frame.weather ?? {};
  const o = w.observed ?? {}, fc = w.forecast ?? {};
  return <div className="col">
    <KV rows={[["OAT", <Val m={o.OAT} />], ["Visibility", <Val m={o.VIS} />], ["Precipitation", <Val m={o.PRECIP} />], ["QNH (relay)", <Val m={o.QNH} />],
      ["Turbulence index", w.turbulence_index?.value != null ? <>{w.turbulence_index.value} g · {w.turbulence_index.class} {lab(w.turbulence_index.data_type)}</> : <Tag s="UNAVAILABLE" label={w.turbulence_index?.reason ?? "UNAVAILABLE"} />],
      ["Icing (proxy)", <><Tag s={w.icing_proxy?.status === "POSSIBLE" ? "caution" : w.icing_proxy?.status === "UNAVAILABLE" ? "UNAVAILABLE" : "NOMINAL"} label={w.icing_proxy?.status} /> {lab(w.icing_proxy?.data_type)} <span className="small muted">{w.icing_proxy?.limitation}</span></>],
      ["Dynamic weather", w.dynamic ? "yes (scenario weather field)" : "no (static configured weather)"]]} />
    <h4>Relay forecast {lab(fc.data_type)}</h4>
    {fc.status !== "AVAILABLE" ? <div><Tag s={fc.status} /> {fc.reason}</div> : <>
      <div className="small">Issued t={fc.issued_sim_s} s · age {fc.age_s} s · horizon {fc.horizon_s} s · {fc.source}</div>
      <Table rows={fc.cells} keyf={(c) => c.id} empty="No cells forecast." cols={[{ k: "id", h: "Cell" }, { k: "label", h: "Kind" }, { k: "intensity_class", h: "Intensity" },
        { k: "x_m", h: "x km", num: true, r: (c) => (c.x_m / 1000).toFixed(1) }, { k: "y_m", h: "y km", num: true, r: (c) => (c.y_m / 1000).toFixed(1) },
        { k: "radius_m", h: "Radius km", num: true, r: (c) => (c.radius_m / 1000).toFixed(1) }, { k: "position_uncertainty_m", h: "±km", num: true, r: (c) => (c.position_uncertainty_m / 1000).toFixed(1) }]} />
      <div className="small muted">{fc.label}. {fc.invalidation_rule}.</div></>}
  </div>;
}

// ---------------------------------------------------------------- systems / link / notices / timing
export function SystemsView({ frame }: { frame: any }) {
  return <div className="grid g2">
    <div><h4>Engines</h4><SubsystemGrid frame={frame} keys={["ENG-1.N1", "ENG-1.EGT", "ENG-1.OILP", "ENG-1.VIB", "ENG-2.N1", "ENG-2.EGT", "ENG-2.OILP", "ENG-2.VIB"]} /></div>
    <div><h4>Hydraulic</h4><SubsystemGrid frame={frame} keys={["HYD-A.P1", "HYD-A.P2", "HYD-A.QTY", "HYD-B.P1", "HYD-B.P2", "HYD-B.QTY"]} /></div>
    <div><h4>Electrical</h4><SubsystemGrid frame={frame} keys={["ELEC.DCV", "ELEC.ACV", "ELEC.GEN1A", "ELEC.GEN2A", "ELEC.BATT"]} /></div>
    <div><h4>Fuel</h4><KV rows={[["Left", <Val m={frame.fuel.tanks.L} d={0} />], ["Centre", <Val m={frame.fuel.tanks.C} d={0} />], ["Right", <Val m={frame.fuel.tanks.R} d={0} />],
      ["Total", <Val m={frame.fuel.total} d={0} />], ["Endurance", <Val m={frame.fuel.endurance} d={0} />]]} /></div>
    <div className="spanall"><h4>Trends (last 60 s) and projections</h4>
      <Table rows={frame.health_trends?.trends ?? []} keyf={(r) => r.source_id} empty="No trend data yet."
        cols={[{ k: "source_id", h: "Source", r: (r) => <span className="mono">{r.source_id}</span> }, { k: "n", h: "n", num: true },
          { k: "slope_per_min", h: "Slope /min", num: true, r: (r) => r.slope_per_min != null ? `${r.slope_per_min} ±${r.slope_se_per_min} ${r.unit}` : <Tag s="NOT_RUN" label={r.status} /> },
          { k: "significant", h: "Trend", r: (r) => r.significant == null ? "—" : r.significant ? "significant (>3 SE)" : "none detected" },
          { k: "projection", h: "Time to laboratory bound (PREDICTION)", r: (r) => r.projection ? <span className="small">{r.projection.bound} {r.unit} in ~{r.projection.time_to_bound_s} s{r.projection.interval_s ? ` [${r.projection.interval_s[0]}–${r.projection.interval_s[1]} s]` : ""}</span> : "—" }]} />
      <div className="small muted">{frame.health_trends?.limitations} Projections: linear extrapolation, void on a regime change.</div></div>
  </div>;
}

export function LinkView({ frame }: { frame: any }) {
  return <div className="col">
    <SubsystemGrid frame={frame} keys={["RF-1.SNR", "RF-1.LAT", "GND-WX.QNH"]} />
    <KV rows={[["Services", Object.entries(frame.services ?? {}).map(([k, v]) => `${k}: ${v}`).join(" · ")], ["Record authentication failures", frame.quality.auth_failures],
      ["Availability (accepted ÷ expected)", `${fmt.num(frame.quality.availability_pct, 2)} %`]]} />
    <div className="small muted">Abstract generic laboratory data link. SNR and latency are simulated observations; no real radio system is modelled.</div>
  </div>;
}

export function NoticesView({ frame }: { frame: any }) {
  const n = frame.notices ?? {};
  if (n.status !== "AVAILABLE") return <div><Tag s={n.status} /> {n.reason}</div>;
  return <div className="col">
    <div className="small">{n.source} · world {n.world_id} · <span className="tag neutral dashed">{n.notice}</span></div>
    <h4>Area notices</h4>
    <Table rows={n.areas} keyf={(a) => a.id} cols={[{ k: "id", h: "Area" }, { k: "label", h: "Description" }, { k: "active", h: "Active", r: (a) => <Tag s={a.active ? "active" : "idle"} label={a.active ? "ACTIVE" : "INACTIVE"} /> },
      { k: "ceiling_m", h: "Ceiling ft", num: true, r: (a) => (a.ceiling_m / FT).toFixed(0) }, { k: "radius_m", h: "Radius km", num: true, r: (a) => (a.radius_m / 1000).toFixed(1) },
      { k: "distance_m", h: "Distance km", num: true, r: (a) => a.distance_m != null ? (a.distance_m / 1000).toFixed(1) : "—" }]} />
    <h4>Obstacle notices within 25 km</h4>
    <Table rows={n.obstacles} keyf={(o) => o.id} max={260} empty="No obstacle notices nearby." cols={[{ k: "id", h: "Notice" }, { k: "text", h: "Text" },
      { k: "distance_m", h: "Distance km", num: true, r: (o) => o.distance_m != null ? (o.distance_m / 1000).toFixed(1) : "—" }]} />
  </div>;
}

export function TimingView({ frame, eid }: { frame: any; eid: string }) {
  const [lat, setLat] = useState<any>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  useEffect(() => {
    let stop = false;
    const go = () => api(`/api/experiments/${eid}/latency`).then((d) => { if (!stop) { setLat(d); setErr(null); } }).catch((e) => !stop && setErr(e));
    go(); const iv = setInterval(go, 2000); return () => { stop = true; clearInterval(iv); };
  }, [eid]);
  const st = lat?.stages ?? {};
  return <div className="col">
    <ErrorBox error={err} what="Latency" />
    <div className="row"><b>Laboratory budget 40 ms</b> <Tag s={lat?.verdict ?? frame.timing?.verdict} /> <span className="small muted">{lat?.budget_label} · basis: {lat?.verdict_basis ?? "—"}</span></div>
    <Table rows={Object.entries(st).map(([k, v]: any) => ({ stage: k, ...v }))} keyf={(r) => r.stage}
      cols={[{ k: "stage", h: "Stage" }, { k: "n", h: "n", num: true }, { k: "p50", h: "p50 ms", num: true, r: (r) => r.p50 ?? <Tag s="NOT_RUN" label="NOT MEASURED" /> },
        { k: "p95", h: "p95 ms", num: true, r: (r) => r.p95 ?? "—" }, { k: "p99", h: "p99 ms", num: true, r: (r) => r.p99 ?? "—" }, { k: "max", h: "max ms", num: true, r: (r) => r.max ?? "—" }]} />
    <KV rows={[["Dropped frames (hub)", lat?.dropped_frames ?? "—"], ["Out-of-order records", lat?.out_of_order ?? "—"], ["Clock", <span className="small">{lat?.clock}</span>],
      ...Object.values(lat?.clients ?? {}).map((c: any) => [`Client ${c.client_id.split(":").pop()}`, <span className="small">transport {c.transport_ms ?? "—"} ms · render {c.render_ms ?? "—"} ms · e2e {c.end_to_end_ms ?? "—"} ms · offset {c.clock_offset_ms ?? "—"} ms (rtt {c.rtt_ms ?? "—"}){c.warnings?.length ? ` · ⚠ ${c.warnings.join("; ")}` : ""}</span>])]} />
    <div className="small muted">All values are measured on this deployment (server: monotonic clock; browser: reported by each open window). Transport and end-to-end times depend on the browser's clock offset estimate.</div>
  </div>;
}

export function AdvisoriesView({ frame, eid }: { frame: any; eid: string }) {
  const { can } = useAuth();
  const [err, setErr] = useState<ApiError | null>(null);
  const adv: any[] = frame.advisories ?? [];
  const review = async (rid: string, oid: string, decision: string) => {
    try { await api(`/api/experiments/${eid}/advisories/${rid}/options/${oid}/review`, { method: "POST", body: { decision } }); setErr(null); } catch (e) { setErr(e as ApiError); }
  };
  return <div className="col">
    <AdvisoryList eid={eid} advisories={adv} />
    <ErrorBox error={err} what="Option review" />
    {adv.filter((a) => a.extensions).map((a) => (
      <div key={a.receipt_id} style={{ border: "1px solid var(--border)", padding: 8 }} data-testid="advisory-extensions">
        <div className="row"><b className="grow">{a.receipt_id} · {a.extensions.category_label}</b><span className="small">Evidence class <b>{a.extensions.evidence_class}</b></span></div>
        {a.extensions.assumptions?.length > 0 && <div className="small"><span className="muted">Assumptions:</span> {a.extensions.assumptions.join("; ")}</div>}
        {a.extensions.projection && <div className="small"><Tag s="PREDICTED" label="PREDICTION" /> {a.extensions.projection.label} {a.extensions.projection.invalidation_rule ? `· void if ${a.extensions.projection.invalidation_rule}` : ""}</div>}
        <div className="small" style={{ marginTop: 4 }}><b>Safety options</b> — <span className="muted">{a.extensions.options_note}</span></div>
        {a.extensions.safety_options.map((o: any) => {
          const r = a.option_reviews?.[o.id];
          const why = !can("advisory.acknowledge") ? "Requires advisory.acknowledge" : null;
          return <div key={o.id} className="row small" style={{ gap: 6, padding: "2px 0" }}>
            <span className="mono">{o.id}</span><span className="grow">{o.text}</span>
            {r ? <Tag s="VALID" label={`${r.decision} · ${r.by}`} /> : <>
              <Btn sm reason={why} onClick={() => review(a.receipt_id, o.id, "CONSIDERED")}>Considered</Btn>
              <Btn sm reason={why} onClick={() => review(a.receipt_id, o.id, "NOT_APPLICABLE")}>Not applicable</Btn>
              <Btn sm reason={why} onClick={() => review(a.receipt_id, o.id, "DEFERRED")}>Defer</Btn></>}
          </div>;
        })}
      </div>))}
  </div>;
}

const wrap = (name: string, C: ComponentType<{ frame: any; eid: string }>) => () => <Win name={name}>{(f, e) => <C frame={f} eid={e} />}</Win>;
export const NavigationWindow = wrap("navigation", NavigationView);
export const TerrainWindow = wrap("terrain", TerrainView);
export const TrafficWindow = wrap("traffic", TrafficView);
export const WeatherWindow = wrap("weather", WeatherView);
export const SystemsWindow = wrap("systems", SystemsView);
export const LinkWindow = wrap("link", LinkView);
export const NoticesWindow = wrap("notices", NoticesView);
export const TimingWindow = wrap("timing", TimingView);
export const AdvisoriesWindow = wrap("advisories", AdvisoriesView);

/** The twelve detachable pilot windows (TR-15). */
export const PILOT_WINDOWS: { view: string; label: string }[] = [
  { view: "pfd", label: "Primary flight display" }, { view: "environment", label: "3D environment" }, { view: "mfd", label: "Multi-function display" },
  { view: "navigation", label: "Navigation" }, { view: "terrain", label: "Terrain awareness" }, { view: "traffic", label: "Neutral traffic" },
  { view: "weather", label: "Weather" }, { view: "systems", label: "Aircraft systems" }, { view: "link", label: "Data link" },
  { view: "notices", label: "Notices" }, { view: "advisories", label: "Advisories & options" }, { view: "timing", label: "Timing & latency" },
];
