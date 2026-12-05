import { useMemo, useRef, useState } from "react";

export type Series = { name: string; points: [number, number | null][]; color?: string; dash?: string };
const SERIES = ["var(--series-1)", "var(--series-2)", "var(--series-3)", "var(--series-4)"];
const DASH = [undefined, "6 3", "2 3", "8 3 2 3"];

function ticks(lo: number, hi: number, n = 4) {
  if (!(hi > lo)) return [lo];
  const step0 = (hi - lo) / n, mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0) ?? step0;
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toPrecision(10));
  return out;
}
const f = (v: number) => (Math.abs(v) >= 1000 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(2));

/** Line chart: one y-scale, recessive grid, crosshair tooltip, legend for ≥2 series (identity also by dash pattern).
 *  Gaps (null) break the line — missing data is never drawn as zero. */
export function LineChart({ series, height = 180, xLabel, yLabel, band, markers }: {
  series: Series[]; height?: number; xLabel?: string; yLabel?: string; band?: [number, number]; markers?: { x: number; label: string }[] }) {
  const ref = useRef<HTMLDivElement>(null);
  const [hx, setHx] = useState<number | null>(null);
  const W = 600, H = height, L = 46, R = 10, T = 8, B = 22;
  const { xs, ys } = useMemo(() => {
    const xv: number[] = [], yv: number[] = [];
    series.forEach((s) => s.points.forEach(([x, y]) => { xv.push(x); if (y != null && Number.isFinite(y)) yv.push(y); }));
    if (band) yv.push(...band);
    return { xs: [Math.min(...xv), Math.max(...xv)], ys: [Math.min(...yv), Math.max(...yv)] };
  }, [series, band]);
  if (!series.some((s) => s.points.some((p) => p[1] != null))) return <div className="empty">No valid samples to plot.</div>;
  let [y0, y1] = ys; if (y0 === y1) { y0 -= 1; y1 += 1; } const pad = (y1 - y0) * 0.08; y0 -= pad; y1 += pad;
  const [x0, x1] = xs[0] === xs[1] ? [xs[0] - 1, xs[1] + 1] : xs;
  const sx = (x: number) => L + ((x - x0) / (x1 - x0)) * (W - L - R);
  const sy = (y: number) => T + (1 - (y - y0) / (y1 - y0)) * (H - T - B);
  const path = (pts: [number, number | null][]) => {
    let d = "", pen = false;
    for (const [x, y] of pts) {
      if (y == null || !Number.isFinite(y)) { pen = false; continue; }
      d += `${pen ? "L" : "M"}${sx(x).toFixed(1)},${sy(y).toFixed(1)}`; pen = true;
    }
    return d;
  };
  const single = series.length === 1;
  const color = (s: Series, i: number) => s.color ?? (single ? "var(--series-single)" : SERIES[i % 4]);
  const nearest = (s: Series, x: number) => s.points.reduce((b, p) => (Math.abs(p[0] - x) < Math.abs(b[0] - x) ? p : b), s.points[0]);
  const onMove = (e: React.MouseEvent) => {
    const r = ref.current!.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    if (px < L || px > W - R) { setHx(null); return; }
    setHx(x0 + ((px - L) / (W - L - R)) * (x1 - x0));
  };
  return (
    <div className="chart" ref={ref}>
      {!single && <div className="legend">{series.map((s, i) => <span key={s.name}><svg width="16" height="6" style={{ marginRight: 5 }}><line x1="0" y1="3" x2="16" y2="3" stroke={color(s, i)} strokeWidth="2" strokeDasharray={s.dash ?? DASH[i % 4]} /></svg>{s.name}</span>)}</div>}
      <svg viewBox={`0 0 ${W} ${H}`} onMouseMove={onMove} onMouseLeave={() => setHx(null)} role="img" aria-label={`${yLabel ?? "value"} over ${xLabel ?? "x"}: ${series.map((s) => s.name).join(", ")}`}>
        {band && <rect x={L} width={W - L - R} y={sy(band[1])} height={Math.max(0, sy(band[0]) - sy(band[1]))} fill="var(--gunmetal)" opacity={0.35} />}
        {ticks(y0, y1).map((t) => <g key={t}><line className="grid-line" x1={L} x2={W - R} y1={sy(t)} y2={sy(t)} /><text className="axis-text" x={L - 4} y={sy(t) + 3} textAnchor="end">{f(t)}</text></g>)}
        {ticks(x0, x1, 5).map((t) => <text key={t} className="axis-text" x={sx(t)} y={H - 6} textAnchor="middle">{f(t)}</text>)}
        {markers?.map((m, i) => <g key={i}><line x1={sx(m.x)} x2={sx(m.x)} y1={T} y2={H - B} stroke="var(--muted-titanium)" strokeDasharray="2 3" /><text className="axis-text" x={sx(m.x) + 3} y={T + 9}>{m.label}</text></g>)}
        {series.map((s, i) => <path key={s.name} d={path(s.points)} fill="none" stroke={color(s, i)} strokeWidth={2} strokeDasharray={s.dash ?? (single ? undefined : DASH[i % 4])} strokeLinejoin="round" />)}
        {hx != null && <line x1={sx(hx)} x2={sx(hx)} y1={T} y2={H - B} stroke="var(--muted-titanium)" />}
        {hx != null && series.map((s, i) => { const p = nearest(s, hx); return p && p[1] != null ? <circle key={s.name} cx={sx(p[0])} cy={sy(p[1])} r={4} fill={color(s, i)} stroke="var(--armour-graphite)" strokeWidth={2} /> : null; })}
        {xLabel && <text className="axis-text" x={W - R} y={H - 6} textAnchor="end" opacity={0}>{xLabel}</text>}
      </svg>
      {hx != null && (
        <div className="tip" style={{ left: `${Math.min(70, ((sx(hx) / W) * 100))}%`, top: 18 }}>
          <div className="muted">{xLabel ?? "x"} {f(nearest(series[0], hx)[0])}</div>
          {series.map((s) => { const p = nearest(s, hx); return <div key={s.name}>{s.name}: {p[1] == null ? "UNAVAILABLE" : f(p[1])}{yLabel ? ` ${yLabel}` : ""}</div>; })}
        </div>
      )}
    </div>
  );
}

/** Horizontal bar list: magnitude comparison with values as text (single hue). */
export function BarList({ rows, unit, max }: { rows: { label: string; v: number | null; note?: string }[]; unit?: string; max?: number }) {
  const m = max ?? Math.max(1, ...rows.map((r) => r.v ?? 0));
  return (
    <div className="col" style={{ gap: 4 }}>
      {rows.map((r) => (
        <div key={r.label} title={r.note} style={{ display: "grid", gridTemplateColumns: "160px 1fr 110px", gap: 8, alignItems: "center", fontSize: 11.5 }}>
          <span className="muted" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{r.label}</span>
          <div style={{ height: 10, position: "relative" }}>
            {r.v != null && <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: `${Math.max(0.5, (100 * r.v) / m)}%`, background: "var(--series-1)", borderRadius: "0 4px 4px 0" }} />}
          </div>
          <span className="mono right">{r.v == null ? "UNAVAILABLE" : `${f(r.v)}${unit ? " " + unit : ""}`}</span>
        </div>
      ))}
    </div>
  );
}
