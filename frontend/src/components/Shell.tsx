import { useEffect, useState, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { api, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { useLive } from "../hooks/LiveContext";
import { useApi } from "../hooks/useApi";
import { Logo } from "./Logo";
import { Btn, Field, Modal, Tag } from "./ui";

export type NavItem = { to: string; label: string; ico: string; perm: string | string[]; grp: string; console?: string };
export const NAV: NavItem[] = [
  { to: "/", label: "Command Centre", ico: "CC", perm: "system.view", grp: "Operate" },
  { to: "/cockpit", label: "PRISM-COCKPIT", ico: "CK", perm: "cockpit.view", grp: "Operate", console: "pilot" },
  { to: "/control", label: "PRISM-CONTROL", ico: "CT", perm: "experiment.control", grp: "Operate", console: "controller" },
  { to: "/safety-controller", label: "Scenario Safety Controller", ico: "SA", perm: "truth.view", grp: "Operate", console: "controller" },
  { to: "/sense", label: "PRISM-SENSE", ico: "SE", perm: "data.view", grp: "Operate" },
  { to: "/vital", label: "PRISM-VITAL", ico: "VI", perm: "experiment.view", grp: "Operate" },
  { to: "/trust", label: "PRISM-TRUST", ico: "TR", perm: "experiment.view", grp: "Operate" },
  { to: "/shield", label: "PRISM-SHIELD", ico: "SH", perm: "crypto.view", grp: "Operate" },
  { to: "/data-lab", label: "Synthetic Data Lab", ico: "DL", perm: "data.view", grp: "Data" },
  { to: "/catalogue", label: "Sensor Catalogue", ico: "SC", perm: "data.view", grp: "Data" },
  { to: "/inspector", label: "Data Inspector", ico: "DI", perm: "data.view", grp: "Data" },
  { to: "/fusion", label: "Fusion Workbench", ico: "FU", perm: "research.run", grp: "Research" },
  { to: "/navigation", label: "Civilian Navigation", ico: "NV", perm: "research.run", grp: "Research" },
  { to: "/qio", label: "QIO Benchmarking", ico: "QO", perm: "research.run", grp: "Research" },
  { to: "/models", label: "AI/ML Registry", ico: "ML", perm: "model.view", grp: "Research" },
  { to: "/experiments", label: "Experiment Registry", ico: "EX", perm: "experiment.view", grp: "Evidence" },
  { to: "/replay", label: "Recording & Replay", ico: "RP", perm: "experiment.view", grp: "Evidence" },
  { to: "/audit", label: "Audit & Evidence Vault", ico: "AU", perm: ["audit.view", "audit.view.own"], grp: "Evidence" },
  { to: "/validation", label: "Validation Centre", ico: "VC", perm: "validation.view", grp: "Evidence" },
  { to: "/reports", label: "Reports", ico: "RE", perm: "report.view", grp: "Evidence" },
  { to: "/admin", label: "Administration", ico: "AD", perm: "user.manage", grp: "System" },
  { to: "/settings", label: "Settings", ico: "ST", perm: [], grp: "System" },
  { to: "/docs", label: "Documentation", ico: "DO", perm: [], grp: "System" },
];
export const allowed = (n: NavItem, can: (p: string) => boolean) => {
  const ps = Array.isArray(n.perm) ? n.perm : [n.perm];
  return ps.length === 0 || ps.some(can);
};

function Clock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => { const iv = setInterval(() => setNow(new Date()), 1000); return () => clearInterval(iv); }, []);
  return <span className="tb-item opt" title="Wall clock (UTC)">WALL <b>{now.toISOString().slice(11, 19)}Z</b></span>;
}

function Connection() {
  const { state, lastAt, eid } = useLive();
  const [, tick] = useState(0);
  useEffect(() => { const iv = setInterval(() => tick((x) => x + 1), 1000); return () => clearInterval(iv); }, []);
  const age = lastAt ? (Date.now() - lastAt) / 1000 : null;
  const st = !eid ? "idle" : state === "live" && age != null && age > 3 ? "STALE" : state;
  return <span className="tb-item" title={age != null ? `Last frame ${age.toFixed(1)} s ago` : "No experiment attached"}>LINK <Tag s={st} label={st === "idle" ? "NO RUN" : st.toUpperCase()} /></span>;
}

function Notifications() {
  const { frame, eid } = useLive();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const adv: any[] = frame?.advisories ?? [];
  const crit = adv.filter((a) => a.severity === "critical").length;
  return (
    <>
      <button className="btn sm" onClick={() => setOpen(true)} aria-label={`Notifications: ${adv.length} active advisories`} title="Active advisories">
        {crit ? <Tag s="critical" label={`${adv.length}`} /> : adv.length ? <Tag s="caution" label={`${adv.length}`} /> : <Tag s="NOMINAL" label="0" />}
      </button>
      {open && (
        <Modal title="Active advisories" onClose={() => setOpen(false)}>
          {!eid && <p className="muted">No experiment attached.</p>}
          {eid && !adv.length && <p className="muted">No active advisories for {eid}.</p>}
          {adv.map((a) => (
            <div key={a.receipt_id} className="row" style={{ borderBottom: "1px solid var(--border)", padding: "6px 0" }}>
              <Tag s={a.severity} /> <span className="grow">{a.title}</span><span className="mono small">{a.receipt_id}</span>
              <Btn sm onClick={() => { setOpen(false); nav(`/trust?rid=${a.receipt_id}`); }}>Receipt</Btn>
            </div>
          ))}
        </Modal>
      )}
    </>
  );
}

function SystemHealth() {
  const { can } = useAuth();
  const { data, error } = useApi<any>(can("system.view") ? "/api/system/status" : null, 15000);
  const nav = useNavigate();
  if (!can("system.view")) return null;
  const st = error ? "UNAVAILABLE" : data?.preflight?.status ?? "…";
  return <button className="btn sm" onClick={() => nav("/")} title="System health (preflight status)">SYS <Tag s={st} /></button>;
}

function WorkspaceSel() {
  const { user, setWorkspace } = useAuth();
  if (!user) return null;
  return (
    <select aria-label="Workspace" value={user.session.workspace_id ?? ""} onChange={(e) => setWorkspace(e.target.value)} style={{ minHeight: 30 }}>
      {user.workspaces.map((w) => <option key={w} value={w}>{w}</option>)}
    </select>
  );
}

function ConsoleSel() {
  const { can } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const opts = NAV.filter((n) => n.grp === "Operate" && allowed(n, can));
  const cur = opts.find((o) => o.to === loc.pathname)?.to ?? "";
  return (
    <select aria-label="Console" value={cur} onChange={(e) => e.target.value && nav(e.target.value)} style={{ minHeight: 30 }}>
      <option value="">Console…</option>
      {opts.map((o) => <option key={o.to} value={o.to}>{o.label}</option>)}
    </select>
  );
}

function Help() {
  const [open, setOpen] = useState(false);
  const nav = useNavigate();
  return (
    <>
      <button className="btn sm" onClick={() => setOpen(true)} aria-label="Help">?</button>
      {open && <Modal title="Help" onClose={() => setOpen(false)}>
        <p>PRISM-LAB is a synthetic, non-operational research laboratory. All aircraft data comes from the fictional GRAM-1 model.</p>
        <ul className="small">
          <li>Status is always shown as colour + glyph + text. Missing data reads UNAVAILABLE, never zero.</li>
          <li>Attach to an experiment from the Experiment Registry or Command Centre; the live stream then feeds every console.</li>
          <li>Consoles can be detached into separate windows from their page header (multi-window operation).</li>
          <li>Keyboard: Esc closes dialogs; Tab moves through controls in reading order.</li>
        </ul>
        <div className="row"><Btn onClick={() => { setOpen(false); nav("/docs"); }}>Open documentation</Btn><Btn onClick={() => { setOpen(false); nav("/settings"); }}>Settings</Btn></div>
      </Modal>}
    </>
  );
}

export function TopBar() {
  const { user, lock, logout } = useAuth();
  const { frame, eid } = useLive();
  const nav = useNavigate();
  const [fs, setFs] = useState(!!document.fullscreenElement);
  useEffect(() => { const h = () => setFs(!!document.fullscreenElement); document.addEventListener("fullscreenchange", h); return () => document.removeEventListener("fullscreenchange", h); }, []);
  const rec = frame?.recording;
  return (
    <header className="topbar">
      <button className="logo" onClick={() => nav("/")} aria-label="Return to workspace home">
        <Logo size={30} />
        <span className="title"><b>PRISM-LAB</b><span>Electronic Co-Pilot | Simulation, Engineering &amp; Assurance Platform</span></span>
      </button>
      <span className="tag neutral dashed" title="All data in this laboratory is synthetic and non-operational">LAB-SYNTHETIC</span>
      <WorkspaceSel />
      <ConsoleSel />
      <span className="spacer" />
      <Connection />
      <span className="tb-item" title="Simulation time of the attached run">SIM <b>{frame ? fmt.simt(frame.sim_time_s) : "—"}</b></span>
      <Clock />
      <span className="tb-item">RUN <b><button className="btn sm" style={{ minHeight: 24 }} onClick={() => nav("/experiments")}>{eid ?? "none"}</button></b></span>
      <span className="tb-item" title={rec ? `Frames ${rec.frames_written}/${rec.frames_expected}` : "No recording"}>
        REC {rec ? (rec.failing ? <Tag s="FAIL" label="WRITE FAILING" /> : rec.enabled ? <Tag s="active" label={`ON · ${rec.frame_completeness_pct?.toFixed(0)}% frames`} title="Recording enabled; frame completeness" /> : <Tag s="NOT_RUN" label="OFF" />) : <Tag s="idle" label="—" />}
      </span>
      <Notifications />
      <SystemHealth />
      <button className="btn sm" onClick={() => (fs ? document.exitFullscreen() : document.documentElement.requestFullscreen())} aria-label="Toggle fullscreen">{fs ? "⤡" : "⤢"}</button>
      <Help />
      <span className="tb-item" title={user?.role_display}><b>{user?.username}</b></span>
      <Btn sm onClick={lock} title="Lock session">Lock</Btn>
      <Btn sm onClick={async () => { await logout(); nav("/"); }}>Sign out</Btn>
    </header>
  );
}

export function NavRail({ collapsed }: { collapsed: boolean }) {
  const { can } = useAuth();
  const items = NAV.filter((n) => allowed(n, can));
  const grps = [...new Set(items.map((i) => i.grp))];
  return (
    <nav className="nav" aria-label="Modules">
      {grps.map((g) => (
        <div key={g}>
          {!collapsed && <div className="grp">{g}</div>}
          {items.filter((i) => i.grp === g).map((i) => (
            <NavLink key={i.to} to={i.to} end={i.to === "/"} title={i.label}><span className="ico">{i.ico}</span>{!collapsed && i.label}</NavLink>
          ))}
        </div>
      ))}
    </nav>
  );
}

export function LockScreen() {
  const { user, unlock, logout } = useAuth();
  const [pw, setPw] = useState(""); const [err, setErr] = useState<string | null>(null);
  return (
    <div className="lockscreen">
      <form className="panel" style={{ width: 380 }} onSubmit={async (e) => { e.preventDefault(); try { await unlock(pw); } catch (x: any) { setErr(x.message); } setPw(""); }}>
        <div className="ph"><h3>Session locked</h3></div>
        <div className="pb col">
          <div className="row"><Logo size={36} /><div><b>{user?.display_name}</b><div className="small muted">{user?.username} · {user?.role_display}</div></div></div>
          <Field label="Password"><input type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} autoFocus /></Field>
          {err && <div className="err"><b>✕</b> {err}</div>}
          <div className="row"><button className="btn primary" type="submit">Unlock</button><Btn onClick={logout}>Sign out</Btn></div>
        </div>
      </form>
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useState(localStorage.getItem("prism.nav") === "collapsed");
  useEffect(() => { localStorage.setItem("prism.nav", collapsed ? "collapsed" : "open"); }, [collapsed]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.altKey && e.key === "n") setCollapsed((c) => !c); };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k);
  }, []);
  return (
    <div className={`shell ${collapsed ? "collapsed" : ""}`}>
      <TopBar />
      <div style={{ display: "flex", flexDirection: "column", minHeight: 0 }}>
        <NavRail collapsed={collapsed} />
        <button className="btn sm" style={{ margin: 6 }} onClick={() => setCollapsed(!collapsed)} aria-label="Collapse navigation">{collapsed ? "»" : "« Collapse"}</button>
      </div>
      <main className="main" id="main">{children}</main>
    </div>
  );
}

/** Opens a module in a separate browser window (multi-window operation). */
export function DetachBtn({ view }: { view: string }) {
  const { eid } = useLive();
  return <Btn sm onClick={() => { window.open(`/window/${view}${eid ? `?exp=${eid}` : ""}`, `prism-${view}`, "width=1280,height=860"); }} title="Open this view in its own window">Detach ⧉</Btn>;
}

export async function ackAdvisory(eid: string, rid: string) { return api(`/api/experiments/${eid}/advisories/${rid}/acknowledge`, { method: "POST" }); }
