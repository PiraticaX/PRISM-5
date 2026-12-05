import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Logo } from "../components/Logo";
import { Btn, ErrorBox, Field, Tag } from "../components/ui";

/** Startup: shows the backend's real preflight checks (PF-01..PF-11). Proceeds only when none FAIL. */
export function Startup({ onDone }: { onDone: () => void }) {
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [ver, setVer] = useState<any>(null);
  useEffect(() => {
    let stop = false;
    const poll = async () => {
      try {
        const [r, v] = await Promise.all([api("/api/system/startup"), api("/api/system/version")]);
        if (stop) return;
        setRes(r); setVer(v); setErr(null);
        if (r.status === "NOT_RUN" || r.status === "RUNNING" || !r.checks?.length) setTimeout(poll, 800);
      } catch (e) { if (!stop) { setErr(e as ApiError); setTimeout(poll, 2000); } }
    };
    poll(); return () => { stop = true; };
  }, []);
  const ready = res && res.checks?.length && res.status !== "FAIL" && res.status !== "NOT_RUN" && res.status !== "RUNNING";
  return (
    <div className="startup">
      <div className="box" data-testid="startup">
        <div className="row" style={{ padding: 16, borderBottom: "1px solid var(--border)" }}>
          <Logo size={56} />
          <div className="grow"><h1>PRISM-LAB</h1><div className="muted">Electronic Co-Pilot | Simulation, Engineering &amp; Assurance Platform</div></div>
          <div className="right small muted">{ver ? <>v{ver.version} · {ver.build_id}<br />{ver.environment} · profile {ver.profile}<br />{ver.classification}</> : "—"}</div>
        </div>
        <div style={{ padding: "8px 14px" }} className="row"><h3 className="grow">System preflight</h3>{res && <Tag s={res.status} label={`OVERALL ${res.status}`} />}</div>
        <ErrorBox error={err} what="Backend unreachable — retrying" />
        {res?.checks?.map((c: any) => (
          <div className="check-row" key={c.id}><span className="mono">{c.id}</span><Tag s={c.status} /><span><b>{c.name}</b> <span className="muted">— {c.detail}</span></span><span className="mono small right">{c.duration_ms?.toFixed?.(1) ?? "—"} ms</span></div>
        ))}
        {!res && !err && <div className="empty">Running checks…</div>}
        <div className="row" style={{ padding: 14 }}>
          <span className="small muted grow">{res?.status === "FAIL" ? "A blocking check failed. Resolve it and restart the backend; the platform will not open on a failed preflight."
            : "WARN checks do not block operation but are recorded. All data in this laboratory is synthetic and non-operational."}</span>
          <Btn variant="primary" onClick={onDone} reason={ready ? null : res?.status === "FAIL" ? "Preflight failed" : "Checks still running"} testid="startup-continue">Continue to sign-in</Btn>
        </div>
      </div>
    </div>
  );
}

export function Login() {
  const { login, reason } = useAuth();
  const [u, setU] = useState(""); const [p, setP] = useState("");
  const [err, setErr] = useState<ApiError | null>(null); const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<"login" | "request" | "redeem">("login");
  const [msg, setMsg] = useState<string | null>(null);
  const [code, setCode] = useState(""); const [np, setNp] = useState("");
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null); setMsg(null);
    try {
      if (mode === "login") await login(u, p);
      else if (mode === "request") { const r = await api("/api/auth/reset/request", { body: { username: u } }); setMsg(r.message); }
      else { await api("/api/auth/reset/redeem", { body: { username: u, code, new_password: np } }); setMsg("Password reset. Sign in with the new password."); setMode("login"); }
    } catch (x) { setErr(x as ApiError); }
    setBusy(false); setP(""); setNp("");
  };
  return (
    <div className="startup">
      <form className="box" style={{ width: 420 }} onSubmit={submit} data-testid="login">
        <div style={{ padding: 18, borderBottom: "1px solid var(--border)", background: "#000", display: "flex", justifyContent: "center" }}><Logo variant="full" size={64} /></div>
        <div className="col" style={{ padding: 16 }}>
          <div><h2>PRISM-LAB</h2><div className="small muted">Electronic Co-Pilot | Simulation, Engineering &amp; Assurance Platform</div></div>
          {reason && <div className="banner caution">{reason}</div>}
          <Field label="Username"><input name="username" autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} required maxLength={64} autoFocus /></Field>
          {mode === "login" && <Field label="Password"><input name="password" type="password" autoComplete="current-password" value={p} onChange={(e) => setP(e.target.value)} required /></Field>}
          {mode === "redeem" && <>
            <Field label="One-time reset code (from an administrator)"><input value={code} onChange={(e) => setCode(e.target.value)} required autoComplete="one-time-code" /></Field>
            <Field label="New password" hint="≥ 12 characters, with at least three of: lower case, upper case, digit, symbol."><input type="password" autoComplete="new-password" value={np} onChange={(e) => setNp(e.target.value)} required /></Field>
          </>}
          <ErrorBox error={err} />
          {msg && <div className="banner">{msg}</div>}
          <button className="btn primary" type="submit" disabled={busy}>{mode === "login" ? "Sign in" : mode === "request" ? "Request reset" : "Reset password"}</button>
          <div className="row small">
            {mode !== "login" && <a href="#" onClick={(e) => { e.preventDefault(); setMode("login"); }}>Back to sign-in</a>}
            {mode !== "request" && <a href="#" onClick={(e) => { e.preventDefault(); setMode("request"); }}>Forgot password</a>}
            {mode !== "redeem" && <a href="#" onClick={(e) => { e.preventDefault(); setMode("redeem"); }}>I have a reset code</a>}
          </div>
          <div className="small muted">Laboratory system. Sign-in attempts are audited. Accounts are provisioned by an administrator; no shared default passwords exist.</div>
        </div>
      </form>
    </div>
  );
}

export function ChangePassword({ forced, onDone }: { forced?: boolean; onDone?: () => void }) {
  const { refresh, logout } = useAuth();
  const [cur, setCur] = useState(""); const [np, setNp] = useState(""); const [np2, setNp2] = useState("");
  const [err, setErr] = useState<ApiError | null>(null); const [ok, setOk] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null);
    if (np !== np2) { setErr(new ApiError(0, "MISMATCH", "New passwords do not match.")); return; }
    try { await api("/api/auth/change-password", { body: { current_password: cur, new_password: np } }); setOk(true); await refresh(); onDone?.(); }
    catch (x) { setErr(x as ApiError); }
    setCur(""); setNp(""); setNp2("");
  };
  const form = (
    <form className="col" onSubmit={submit} style={{ maxWidth: 400 }}>
      {forced && <div className="banner caution">Your password was issued by an administrator and must be changed before you continue.</div>}
      <Field label="Current password"><input type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} required /></Field>
      <Field label="New password" hint="≥ 12 characters, with at least three of: lower case, upper case, digit, symbol."><input type="password" autoComplete="new-password" value={np} onChange={(e) => setNp(e.target.value)} required /></Field>
      <Field label="Repeat new password"><input type="password" autoComplete="new-password" value={np2} onChange={(e) => setNp2(e.target.value)} required /></Field>
      <ErrorBox error={err} />
      {ok && <div className="banner">Password changed. Other sessions were signed out.</div>}
      <div className="row"><button className="btn primary" type="submit">Change password</button>{forced && <Btn onClick={logout}>Sign out</Btn>}</div>
    </form>
  );
  if (!forced) return form;
  return <div className="startup"><div className="box" style={{ width: 460, padding: 16 }}><h2 style={{ marginBottom: 10 }}>Change password</h2>{form}</div></div>;
}
