import { useEffect, useState, type ReactNode } from "react";
import type { ApiError } from "../api/client";

export function Panel({ title, actions, children, flush, className, style }: {
  title?: ReactNode; actions?: ReactNode; children?: ReactNode; flush?: boolean; className?: string; style?: React.CSSProperties }) {
  return (
    <section className={`panel ${className ?? ""}`} style={style}>
      {(title || actions) && <div className="ph"><h3>{title}</h3>{actions}</div>}
      <div className={`pb ${flush ? "flush" : ""}`}>{children}</div>
    </section>
  );
}

export function PageHead({ title, sub, children }: { title: string; sub?: ReactNode; children?: ReactNode }) {
  useEffect(() => { document.title = `${title} — PRISM-LAB`; }, [title]);
  return <div className="page-head"><div><h1>{title}</h1>{sub && <p>{sub}</p>}</div><div className="row">{children}</div></div>;
}

type BtnProps = { children: ReactNode; onClick?: () => void | Promise<unknown>; disabled?: boolean; reason?: string | null;
  variant?: "primary" | "danger"; sm?: boolean; on?: boolean; confirm?: string; title?: string; type?: "button" | "submit"; testid?: string };
/** Button: a disabled button always states why (title + aria-description). Destructive actions take `confirm`. */
export function Btn({ children, onClick, disabled, reason, variant, sm, on, confirm, title, type = "button", testid }: BtnProps) {
  const [ask, setAsk] = useState(false);
  const [busy, setBusy] = useState(false);
  const dis = disabled || !!reason || busy;
  const why = reason ?? (disabled ? "Not available in the current state." : undefined);
  const go = async () => {
    if (!onClick) return;
    setBusy(true);
    try { await onClick(); } finally { setBusy(false); }
  };
  return (
    <>
      <button type={type} className={`btn ${variant ?? ""} ${sm ? "sm" : ""} ${on ? "on" : ""}`} disabled={dis}
        title={dis ? why : title} aria-description={dis ? why : undefined} data-testid={testid}
        onClick={type === "submit" ? undefined : () => (confirm ? setAsk(true) : go())}>
        {children}
      </button>
      {ask && <Confirm text={confirm!} danger={variant === "danger"} onCancel={() => setAsk(false)} onOk={async () => { setAsk(false); await go(); }} />}
    </>
  );
}

export function Modal({ title, children, onClose, wide }: { title: string; children: ReactNode; onClose: () => void; wide?: boolean }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title} style={wide ? { minWidth: 720 } : undefined}>
        <div className="row" style={{ marginBottom: 10 }}><h2 className="grow">{title}</h2><Btn sm onClick={onClose}>Close</Btn></div>
        {children}
      </div>
    </div>
  );
}

export function Confirm({ text, onOk, onCancel, danger }: { text: string; onOk: () => void; onCancel: () => void; danger?: boolean }) {
  return (
    <Modal title="Confirm action" onClose={onCancel}>
      <p style={{ maxWidth: 520 }}>{text}</p>
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <Btn onClick={onCancel}>Cancel</Btn>
        <Btn variant={danger ? "danger" : "primary"} onClick={onOk} testid="confirm-ok">Confirm</Btn>
      </div>
    </Modal>
  );
}

/* Status vocabulary: each state has colour + glyph + text. */
const STATUS: Record<string, [string, string]> = {
  VALID: ["nominal", "✓"], PASS: ["nominal", "✓"], OK: ["nominal", "✓"], CONFIRMED: ["nominal", "✓"], MATCH: ["nominal", "✓"],
  NOMINAL: ["nominal", "✓"], AVAILABLE: ["nominal", "✓"], COMPLETED: ["nominal", "✓"], APPROVED: ["nominal", "✓"], ACTIVE: ["nominal", "✓"],
  RUNNING: ["accent", "▶"], live: ["nominal", "●"], INTACT: ["nominal", "✓"], accepted: ["nominal", "✓"], approved: ["nominal", "✓"],
  validated: ["accent", "✓"], active: ["accent", "●"], DETECTED: ["nominal", "✓"],
  DEGRADED: ["caution", "◐"], STALE: ["caution", "◷"], CONFLICTING: ["caution", "≠"], UNCALIBRATED: ["caution", "?"], WARN: ["caution", "!"],
  caution: ["caution", "!"], PAUSED: ["caution", "❚❚"], NOT_CONFIRMED: ["caution", "?"], DUPLICATE: ["caution", "⧉"], OUT_OF_ORDER: ["caution", "⇅"],
  disputed: ["caution", "!"], needs_investigation: ["caution", "?"], pending: ["caution", "…"], candidate: ["neutral", "○"],
  MISSING: ["critical", "∅"], INVALID: ["critical", "✕"], FAIL: ["critical", "✕"], FAILED: ["critical", "✕"], MODIFIED: ["critical", "✕"],
  REJECTED: ["critical", "✕"], critical: ["critical", "▲"], AUTH_FAILURE: ["critical", "✕"], UNAVAILABLE: ["critical", "∅"], BROKEN: ["critical", "✕"],
  rejected: ["critical", "✕"], closed: ["critical", "✕"], unauthorised: ["critical", "✕"],
  ESTIMATED: ["neutral dashed", "≈"], PREDICTED: ["neutral dashed", "→"], DERIVED: ["neutral", "ƒ"], SIMULATED_OBSERVATION: ["neutral", "S"],
  MEASURED: ["accent", "M"], THEORETICAL: ["neutral dashed", "T"], NOT_RUN: ["neutral dashed", "–"], NOT_APPLICABLE: ["neutral", "–"],
  advisory: ["neutral", "i"], info: ["neutral", "i"], CREATED: ["neutral", "○"], VALIDATED: ["neutral", "✓"], INITIALISED: ["neutral", "◇"],
  COMMAND: ["accent", "⌖"], FLIGHT_PLAN: ["neutral", "≡"], COMMANDED: ["accent", "⌖"],
  STOPPING: ["caution", "■"], ARCHIVED: ["neutral", "▣"], idle: ["neutral", "–"], connecting: ["caution", "…"], ended: ["neutral", "■"],
};
Object.assign(STATUS, {
  ESTIMATE: ["neutral dashed", "≈"], PREDICTION: ["neutral dashed", "→"], WITHHELD: ["caution", "⊘"], REFERENCE: ["neutral", "R"],
  REFERENCE_TRUTH: ["neutral dashed", "R"], OBSERVED: ["nominal", "✓"], NOT_OBSERVED: ["caution", "?"], PENDING: ["caution", "…"],
  TENTATIVE: ["caution", "?"], AGREE: ["nominal", "✓"], DISAGREE: ["caution", "≠"], WITHIN: ["nominal", "✓"], EXCEEDED: ["caution", "!"],
  NOT_MEASURED: ["neutral dashed", "–"], CLEAR: ["nominal", "✓"], REVIEW: ["caution", "!"], CAUTION: ["critical", "▲"],
  SIMULATED_REFERENCE: ["neutral dashed", "R"],
});
export function Tag({ s, label, title }: { s?: string | null; label?: ReactNode; title?: string }) {
  const key = s ?? "UNAVAILABLE";
  const base = key.split(":")[0].trim();
  const [cls, g] = STATUS[base] ?? STATUS[base.toUpperCase()] ?? ["neutral", "·"];
  return <span className={`tag ${cls}`} title={title}><span className="glyph" aria-hidden>{g}</span>{label ?? key}</span>;
}

export function ErrorBox({ error, what }: { error: ApiError | null | undefined; what?: string }) {
  if (!error) return null;
  return (
    <div className="err" role="alert">
      <b>✕ {error.code}</b> {what ? `${what}: ` : ""}{error.message}
      {error.details != null && <pre className="small muted" style={{ marginTop: 4 }}>{typeof error.details === "string" ? error.details : JSON.stringify(error.details, null, 1).slice(0, 1200)}</pre>}
      {error.correlationId && <div className="small muted">Correlation ID {error.correlationId}</div>}
    </div>
  );
}

export function Loading({ what = "data" }: { what?: string }) { return <div className="empty">Loading {what}…</div>; }
export function Empty({ children }: { children: ReactNode }) { return <div className="empty">{children}</div>; }

export function KV({ rows }: { rows: any[][] }) {
  return <dl className="kv">{rows.map(([k, v], i) => <div key={i} style={{ display: "contents" }}><dt>{k}</dt><dd>{v ?? "—"}</dd></div>)}</dl>;
}

export function Stat({ v, l, unit, tag }: { v: ReactNode; l: ReactNode; unit?: string; tag?: ReactNode }) {
  return <div className="stat"><span className="l">{l}</span><span className="v">{v}{unit && <span className="small muted"> {unit}</span>}</span>{tag}</div>;
}

export type Col<T> = { k: string; h: ReactNode; r?: (row: T) => ReactNode; num?: boolean; w?: number | string };
export function Table<T extends Record<string, any>>({ cols, rows, onRow, sel, keyf, max, empty }: {
  cols: Col<T>[]; rows: T[] | null | undefined; onRow?: (r: T) => void; sel?: string | null; keyf?: (r: T) => string; max?: number; empty?: string }) {
  if (!rows) return <Loading />;
  if (!rows.length) return <Empty>{empty ?? "No records."}</Empty>;
  const kf = keyf ?? ((r: T) => String(r.id ?? r.receipt_id ?? JSON.stringify(r).slice(0, 80)));
  return (
    <div style={{ maxHeight: max, overflow: "auto" }}>
      <table className="t">
        <thead><tr>{cols.map((c) => <th key={c.k} style={{ width: c.w, textAlign: c.num ? "right" : undefined }}>{c.h}</th>)}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={kf(r)} className={`${onRow ? "click" : ""} ${sel && sel === kf(r) ? "sel" : ""}`} onClick={onRow ? () => onRow(r) : undefined}
              tabIndex={onRow ? 0 : undefined} onKeyDown={onRow ? (e) => { if (e.key === "Enter") onRow(r); } : undefined}>
              {cols.map((c) => <td key={c.k} className={c.num ? "num right" : undefined}>{c.r ? c.r(r) : fmtCell(r[c.k])}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
function fmtCell(v: unknown): ReactNode {
  if (v == null) return <span className="muted">—</span>;
  if (typeof v === "number") return Number.isInteger(v) ? v : v.toFixed(3);
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "object") return <code className="small">{JSON.stringify(v).slice(0, 120)}</code>;
  return String(v);
}

export function Tabs({ tabs, value, onChange }: { tabs: (string | [string, string])[]; value: string; onChange: (v: string) => void }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((t) => {
        const [id, label] = Array.isArray(t) ? t : [t, t];
        return <button key={id} role="tab" aria-selected={value === id} className={value === id ? "active" : ""} onClick={() => onChange(id)}>{label}</button>;
      })}
    </div>
  );
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return <label className="field"><span>{label}</span>{children}{hint && <em className="small" style={{ fontStyle: "normal" }}>{hint}</em>}</label>;
}

export function Json({ v, max = 420 }: { v: unknown; max?: number }) {
  return <pre className="small" style={{ maxHeight: max, overflow: "auto", background: "var(--bg)", padding: 8, border: "1px solid var(--border)" }}>{JSON.stringify(v, null, 2)}</pre>;
}

/** A value with its validity: missing data reads UNAVAILABLE, never 0. */
export function Val({ m, d = 1, unit }: { m?: { value: number | null; unit?: string; validity?: string; data_type?: string } | null; d?: number; unit?: string }) {
  if (!m || m.value == null || !Number.isFinite(m.value)) return <Tag s={m?.validity === "MISSING" ? "MISSING" : "UNAVAILABLE"} />;
  const deg = m.validity && m.validity !== "VALID" && m.validity !== "ESTIMATED" && m.validity !== "PREDICTED";
  return (
    <span className="mono" title={`${m.validity ?? ""} · ${m.data_type ?? ""}`}>
      {m.value.toFixed(d)} <span className="muted small">{unit ?? m.unit}</span>
      {deg && <> <Tag s={m.validity!} /></>}
      {(m.data_type === "ESTIMATED" || m.data_type === "PREDICTED") && <> <Tag s={m.data_type} /></>}
    </span>
  );
}

export function Bar({ v, max, tone }: { v: number | null | undefined; max: number; tone?: string }) {
  const pct = v == null ? 0 : Math.max(0, Math.min(100, (100 * v) / max));
  return <div className="bar-h" role="meter" aria-valuenow={v ?? undefined} aria-valuemax={max}><i style={{ width: `${pct}%`, background: tone }} /></div>;
}
