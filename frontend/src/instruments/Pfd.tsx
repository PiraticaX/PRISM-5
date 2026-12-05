/** Primary Flight Display (SVG). Every instrument shows its validity: a source that is not VALID is flagged,
 *  and an absent value draws a red cross with UNAVAILABLE — never a zero or a frozen needle. */
type M = { value: number | null; validity?: string; data_type?: string; sources?: string[]; unit?: string } | undefined;
const ok = (m: M) => m && m.value != null && Number.isFinite(m.value);
const C = { w: "var(--instrument-white)", t: "var(--muted-titanium)", g: "var(--gunmetal)", a: "var(--caution-amber)", r: "var(--critical-red)", n: "var(--nominal-green)", bg: "var(--carbon-black)", s: "var(--armour-graphite)" };

function Flag({ x, y, w, h, label }: { x: number; y: number; w: number; h: number; label: string }) {
  return (
    <g aria-label={`${label} unavailable`}>
      <rect x={x} y={y} width={w} height={h} fill={C.bg} stroke={C.r} />
      <line x1={x} y1={y} x2={x + w} y2={y + h} stroke={C.r} strokeWidth={2} /><line x1={x + w} y1={y} x2={x} y2={y + h} stroke={C.r} strokeWidth={2} />
      <rect x={x + w / 2 - 50} y={y + h / 2 - 12} width={100} height={24} fill={C.bg} stroke={C.r} />
      <text x={x + w / 2} y={y + h / 2 + 4} textAnchor="middle" fill={C.r} fontFamily="var(--font-mono)" fontSize={11}>{label} UNAVAIL</text>
    </g>
  );
}
function Badge({ x, y, m, anchor = "start" }: { x: number; y: number; m: M; anchor?: "start" | "end" | "middle" }) {
  if (!m || m.validity === "VALID") return null;
  const col = m.validity === "MISSING" || m.validity === "INVALID" ? C.r : C.a;
  const g = { DEGRADED: "◐", STALE: "◷", CONFLICTING: "≠", MISSING: "∅", INVALID: "✕", UNCALIBRATED: "?" }[m.validity ?? ""] ?? "!";
  return <text x={x} y={y} textAnchor={anchor} fill={col} fontFamily="var(--font-mono)" fontSize={10}>{g} {m.validity}</text>;
}

function Attitude({ pitch, roll, x, y, w, h }: { pitch: M; roll: M; x: number; y: number; w: number; h: number }) {
  const cx = x + w / 2, cy = y + h / 2;
  if (!ok(pitch) || !ok(roll)) return <Flag x={x} y={y} w={w} h={h} label="ATT" />;
  const ppd = 5; // px per degree
  const p = pitch!.value!, r = roll!.value!;
  const ladder = [];
  for (let d = -30; d <= 30; d += 5) {
    if (d === 0) continue;
    const yy = cy + (p - d) * ppd; const len = d % 10 === 0 ? 60 : 30;
    ladder.push(<g key={d}><line x1={cx - len / 2} x2={cx + len / 2} y1={yy} y2={yy} stroke={C.w} strokeWidth={1.2} />
      {d % 10 === 0 && <><text x={cx - len / 2 - 6} y={yy + 4} textAnchor="end" fill={C.w} fontSize={10} fontFamily="var(--font-mono)">{Math.abs(d)}</text><text x={cx + len / 2 + 6} y={yy + 4} fill={C.w} fontSize={10} fontFamily="var(--font-mono)">{Math.abs(d)}</text></>}</g>);
  }
  return (
    <g>
      <clipPath id="attclip"><rect x={x} y={y} width={w} height={h} /></clipPath>
      <g clipPath="url(#attclip)">
        <g transform={`rotate(${-r} ${cx} ${cy})`}>
          <rect x={x - w} y={cy + p * ppd - 2 * h} width={3 * w} height={2 * h} fill="#2b3a44" />
          <rect x={x - w} y={cy + p * ppd} width={3 * w} height={2 * h} fill="#3a3326" />
          <line x1={x - w} x2={x + 2 * w} y1={cy + p * ppd} y2={cy + p * ppd} stroke={C.w} strokeWidth={1.5} />
          {ladder}
        </g>
        {/* roll scale */}
        {[-60, -45, -30, -20, -10, 0, 10, 20, 30, 45, 60].map((a) => {
          const rad = ((a - 90) * Math.PI) / 180, R1 = h / 2 - 8, R2 = R1 - (a % 30 === 0 ? 12 : 7);
          return <line key={a} x1={cx + R1 * Math.cos(rad)} y1={cy + R1 * Math.sin(rad)} x2={cx + R2 * Math.cos(rad)} y2={cy + R2 * Math.sin(rad)} stroke={C.w} strokeWidth={1.5} />;
        })}
        <g transform={`rotate(${-r} ${cx} ${cy})`}><path d={`M${cx},${y + 30} l-7,12 h14 z`} fill={C.w} /></g>
        {/* aircraft symbol (fixed) */}
        <path d={`M${cx - 90},${cy} h55 l10,10 M${cx + 90},${cy} h-55 l-10,10`} stroke={C.a} strokeWidth={4} fill="none" />
        <rect x={cx - 3} y={cy - 3} width={6} height={6} fill={C.a} />
      </g>
      <rect x={x} y={y} width={w} height={h} fill="none" stroke={C.g} />
      <Badge x={x + 6} y={y + h - 8} m={pitch!.validity !== "VALID" ? pitch : roll} />
    </g>
  );
}

function Tape({ m, x, y, w, h, step, label, side, decimals = 0 }: { m: M; x: number; y: number; w: number; h: number; step: number; label: string; side: "l" | "r"; decimals?: number }) {
  if (!ok(m)) return <Flag x={x} y={y} w={w} h={h} label={label} />;
  const v = m!.value!, cy = y + h / 2, pxPer = 4 / step * 10; // 40 px per `step*10`... keep spacing 40px per major
  const majors = [];
  const span = (h / 2 / 40) * step * 2;
  for (let t = Math.floor((v - span) / step) * step; t <= v + span; t += step) {
    const yy = cy - ((t - v) / step) * 40;
    if (yy < y || yy > y + h) continue;
    majors.push(<g key={t}><line x1={side === "l" ? x + w - 10 : x} x2={side === "l" ? x + w : x + 10} y1={yy} y2={yy} stroke={C.w} />
      <text x={side === "l" ? x + w - 14 : x + 14} y={yy + 4} textAnchor={side === "l" ? "end" : "start"} fill={C.t} fontSize={11} fontFamily="var(--font-mono)">{t.toFixed(0)}</text></g>);
  }
  void pxPer;
  const degraded = m!.validity !== "VALID";
  return (
    <g>
      <clipPath id={`clip${label}`}><rect x={x} y={y} width={w} height={h} /></clipPath>
      <rect x={x} y={y} width={w} height={h} fill={C.s} stroke={C.g} />
      <g clipPath={`url(#clip${label})`}>{majors}</g>
      <rect x={x - 2} y={cy - 15} width={w + 4} height={30} fill={C.bg} stroke={degraded ? C.a : C.w} strokeWidth={degraded ? 2 : 1} strokeDasharray={degraded ? "4 2" : undefined} />
      <text x={x + w / 2} y={cy + 6} textAnchor="middle" fill={C.w} fontSize={16} fontFamily="var(--font-mono)">{v.toFixed(decimals)}</text>
      <text x={x + w / 2} y={y - 6} textAnchor="middle" className="inst-label">{label} {m!.unit}</text>
      <Badge x={x + w / 2} y={y + h + 14} m={m} anchor="middle" />
    </g>
  );
}

function Heading({ m, x, y, w }: { m: M; x: number; y: number; w: number }) {
  if (!ok(m)) return <Flag x={x} y={y} w={w} h={34} label="HDG" />;
  const v = m!.value!, cx = x + w / 2, ppd = 4;
  const ticks = [];
  for (let d = Math.floor((v - 60) / 5) * 5; d <= v + 60; d += 5) {
    const xx = cx + (d - v) * ppd; if (xx < x || xx > x + w) continue;
    const dd = ((d % 360) + 360) % 360;
    ticks.push(<g key={d}><line x1={xx} x2={xx} y1={y} y2={y + (d % 10 === 0 ? 10 : 5)} stroke={C.w} />
      {d % 30 === 0 && <text x={xx} y={y + 24} textAnchor="middle" fill={C.t} fontSize={11} fontFamily="var(--font-mono)">{dd === 0 ? "N" : dd === 90 ? "E" : dd === 180 ? "S" : dd === 270 ? "W" : String(dd / 10).padStart(2, "0")}</text>}</g>);
  }
  return (
    <g>
      <clipPath id="hdgclip"><rect x={x} y={y} width={w} height={34} /></clipPath>
      <rect x={x} y={y} width={w} height={34} fill={C.s} stroke={C.g} />
      <g clipPath="url(#hdgclip)">{ticks}</g>
      <rect x={cx - 26} y={y - 22} width={52} height={20} fill={C.bg} stroke={C.w} />
      <text x={cx} y={y - 7} textAnchor="middle" fill={C.w} fontSize={14} fontFamily="var(--font-mono)">{(((v % 360) + 360) % 360).toFixed(0).padStart(3, "0")}°</text>
      <Badge x={x + w} y={y + 48} m={m} anchor="end" />
    </g>
  );
}

function VSI({ m, x, y, h }: { m: M; x: number; y: number; h: number }) {
  if (!ok(m)) return <Flag x={x} y={y} w={34} h={h} label="VS" />;
  const v = m!.value!, cy = y + h / 2, sc = (h / 2 - 10) / 2000;
  const yy = cy - Math.max(-2000, Math.min(2000, v)) * sc;
  return (
    <g>
      <rect x={x} y={y} width={34} height={h} fill={C.s} stroke={C.g} />
      {[-2000, -1000, 0, 1000, 2000].map((t) => <g key={t}><line x1={x} x2={x + 8} y1={cy - t * sc} y2={cy - t * sc} stroke={C.w} /><text x={x + 11} y={cy - t * sc + 4} fill={C.t} fontSize={9} fontFamily="var(--font-mono)">{Math.abs(t / 1000)}</text></g>)}
      <line x1={x} y1={cy} x2={x + 30} y2={yy} stroke={C.w} strokeWidth={2.5} />
      <text x={x + 17} y={y - 6} textAnchor="middle" className="inst-label">VS</text>
      <text x={x + 17} y={y + h + 14} textAnchor="middle" fill={C.w} fontSize={11} fontFamily="var(--font-mono)">{v.toFixed(0)}</text>
      <Badge x={x + 17} y={y + h + 28} m={m} anchor="middle" />
    </g>
  );
}

export function Pfd({ frame }: { frame: any }) {
  const I = frame?.instruments ?? {};
  const W = 640, H = 560;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMin meet" style={{ width: "100%", height: "100%", background: C.bg }} role="img"
      aria-label={`Primary flight display. IAS ${ok(I.IAS) ? I.IAS.value.toFixed(0) + " kt" : "unavailable"}, altitude ${ok(I.ALT) ? I.ALT.value.toFixed(0) + " ft" : "unavailable"}, heading ${ok(I.HDG) ? I.HDG.value.toFixed(0) : "unavailable"}`}>
      {!frame ? <text x={W / 2} y={H / 2} textAnchor="middle" fill={C.t} fontFamily="var(--font-mono)">NO DATA — no experiment attached</text> : <>
        <Attitude pitch={I.PITCH} roll={I.ROLL} x={130} y={60} w={340} h={340} />
        <Tape m={I.IAS} x={40} y={60} w={76} h={340} step={10} label="IAS" side="l" />
        <Tape m={I.ALT} x={484} y={60} w={86} h={340} step={100} label="ALT" side="r" />
        <VSI m={I.VS} x={584} y={90} h={280} />
        <Heading m={I.HDG} x={130} y={460} w={340} />
        <text x={40} y={440} className="inst-label">MACH</text>
        <text x={40} y={458} fill={C.w} fontSize={14} fontFamily="var(--font-mono)">{ok(I.MACH) ? I.MACH.value.toFixed(3) : "UNAVAIL"}</text>
        <text x={W - 10} y={20} textAnchor="end" fill={C.t} fontSize={10} fontFamily="var(--font-mono)">{frame.model.id} {frame.model.version} · FICTIONAL · SIMULATED OBSERVATIONS</text>
        <text x={10} y={20} fill={frame.state === "RUNNING" ? C.n : C.a} fontSize={11} fontFamily="var(--font-mono)">{frame.state === "RUNNING" ? "▶" : "❚❚"} {frame.state}</text>
        <text x={10} y={H - 10} fill={C.t} fontSize={10} fontFamily="var(--font-mono)">Sources: IAS {I.IAS?.sources?.join("+") || "—"} · ALT {I.ALT?.sources?.join("+") || "—"} · ATT {I.PITCH?.sources?.join("+") || "—"}</text>
      </>}
    </svg>
  );
}
