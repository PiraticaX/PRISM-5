import { useState } from "react";
import { api, ApiError, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Btn, Empty, ErrorBox, Field, KV, Modal, PageHead, Panel, Table, Tabs, Tag } from "../components/ui";
import { useApi } from "../hooks/useApi";

export function Admin() {
  const [tab, setTab] = useState("users");
  return (
    <div>
      <PageHead title="Administration" sub="User provisioning, sessions, password resets, roles and platform status. There are no default or shared passwords: temporary passwords and reset codes are shown once, stored only as hashes, and must be delivered through a separate channel." />
      <Tabs tabs={[["users", "Users"], ["sessions", "Sessions"], ["resets", "Reset requests"], ["security", "Security events"], ["roles", "Roles & permissions"], ["platform", "Platform"]]} value={tab} onChange={setTab} />
      <div style={{ marginTop: 10 }}>{{ users: <Users />, sessions: <Sessions />, resets: <Resets />, security: <Security />, roles: <Roles />, platform: <Platform /> }[tab]}</div>
    </div>
  );
}

function Users() {
  const list = useApi<any[]>("/api/admin/users");
  const roles = useApi<any>("/api/admin/roles");
  const wss = useApi<any[]>("/api/admin/workspaces");
  const [sel, setSel] = useState<any>(null); const [create, setCreate] = useState(false);
  const [secret, setSecret] = useState<{ label: string; value: string } | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const act = async (fn: () => Promise<any>) => { setErr(null); try { const r = await fn(); await list.reload(); return r; } catch (e) { setErr(e as ApiError); } };
  return (
    <div className="grid" style={{ gridTemplateColumns: "minmax(0,1.4fr) minmax(0,1fr)" }}>
      <Panel title={`Users (${list.data?.length ?? "…"})`} actions={<Btn sm variant="primary" onClick={() => setCreate(true)}>Provision user</Btn>} flush>
        <ErrorBox error={list.error} />
        <Table rows={list.data} onRow={setSel} sel={sel?.id} max={620} cols={[{ k: "username", h: "Username" }, { k: "display_name", h: "Name" }, { k: "role_name", h: "Role" },
          { k: "status", h: "Status", r: (r) => <Tag s={r.status === "active" ? "ACTIVE" : "REJECTED"} label={r.status} /> }, { k: "locked_until", h: "Locked", r: (r) => r.locked_until && new Date(r.locked_until) > new Date() ? <Tag s="critical" label="LOCKED" /> : "—" },
          { k: "is_demo_account", h: "Demo", r: (r) => r.is_demo_account ? `until ${fmt.time(r.account_expires_at)}` : "—" }, { k: "active_sessions", h: "Sessions", num: true }, { k: "last_login_at", h: "Last login", r: (r) => fmt.time(r.last_login_at) }]} />
      </Panel>
      <Panel title={sel ? sel.username : "User"}>
        {!sel ? <Empty>Select a user.</Empty> : <UserEdit u={sel} roles={roles.data?.roles ?? []} wss={wss.data ?? []} onSave={async (b) => { const r = await act(() => api(`/api/admin/users/${sel.id}`, { method: "PATCH", body: b })); if (r) setSel(r); }}
          onUnlock={async () => { const r = await act(() => api(`/api/admin/users/${sel.id}/unlock`, { method: "POST" })); if (r) setSel(r); }}
          onReset={async () => { const r = await act(() => api(`/api/admin/users/${sel.id}/reset-code`, { method: "POST" })); if (r) setSecret({ label: `One-time reset code for ${sel.username} (expires in ${r.expires_minutes} min)`, value: r.code }); }} />}
        <ErrorBox error={err} />
      </Panel>
      {create && <CreateUser roles={roles.data?.roles ?? []} wss={wss.data ?? []} onClose={() => setCreate(false)} onDone={(r) => { setCreate(false); list.reload(); setSecret({ label: `Temporary password for ${r.user.username} (must be changed at first sign-in)`, value: r.temporary_password }); }} />}
      {secret && <Modal title="Shown once" onClose={() => setSecret(null)}>
        <div className="col"><div className="banner caution">{secret.label}. This value is not stored in readable form and will not be shown again. Deliver it through a separate channel.</div>
          <code style={{ fontSize: 16, padding: 8, border: "1px solid var(--border)", userSelect: "all" }} data-testid="one-time-secret">{secret.value}</code>
          <Btn onClick={() => { navigator.clipboard?.writeText(secret.value); }}>Copy</Btn></div>
      </Modal>}
    </div>
  );
}

function UserEdit({ u, roles, wss, onSave, onUnlock, onReset }: { u: any; roles: any[]; wss: any[]; onSave: (b: any) => void; onUnlock: () => void; onReset: () => void }) {
  const [role, setRole] = useState(u.role_name); const [status, setStatus] = useState(u.status); const [ws, setWs] = useState<string[]>(u.workspaces);
  return <div className="col">
    <KV rows={[["ID", u.id], ["Created", fmt.time(u.created_at)], ["Failed attempts", u.failed_attempts], ["Must change password", String(u.must_change_password)], ["Account expires", fmt.time(u.account_expires_at)]]} />
    <Field label="Role"><select value={role} onChange={(e) => setRole(e.target.value)}>{roles.map((r) => <option key={r.name} value={r.name}>{r.display_name}</option>)}</select></Field>
    <Field label="Status"><select value={status} onChange={(e) => setStatus(e.target.value)}><option value="active">active</option><option value="disabled">disabled</option></select></Field>
    <Field label="Workspaces"><div className="chip-row">{wss.map((w) => <label key={w.id} className="row small"><input type="checkbox" checked={ws.includes(w.id)} onChange={(e) => setWs(e.target.checked ? [...ws, w.id] : ws.filter((x) => x !== w.id))} />{w.id}</label>)}</div></Field>
    <div className="row">
      <Btn variant="primary" onClick={() => onSave({ role, status, workspaces: ws })} confirm={status === "disabled" && u.status !== "disabled" ? "Disable this account? Its sessions will be revoked." : undefined}>Save</Btn>
      <Btn onClick={onUnlock} reason={u.locked_until || u.failed_attempts ? null : "Account is not locked"}>Unlock</Btn>
      <Btn onClick={onReset} confirm="Issue a one-time password reset code for this user?">Issue reset code</Btn>
    </div>
  </div>;
}

function CreateUser({ roles, wss, onClose, onDone }: { roles: any[]; wss: any[]; onClose: () => void; onDone: (r: any) => void }) {
  const [u, setU] = useState(""); const [n, setN] = useState(""); const [role, setRole] = useState("visitor"); const [ws, setWs] = useState<string[]>(["WS-DEMO"]); const [days, setDays] = useState<number | "">("");
  const [err, setErr] = useState<ApiError | null>(null);
  return <Modal title="Provision user" onClose={onClose}><div className="col">
    <Field label="Username (letters, digits, . _ -)"><input value={u} onChange={(e) => setU(e.target.value)} minLength={3} maxLength={64} /></Field>
    <Field label="Display name"><input value={n} onChange={(e) => setN(e.target.value)} maxLength={128} /></Field>
    <Field label="Role"><select value={role} onChange={(e) => setRole(e.target.value)}>{roles.map((r) => <option key={r.name} value={r.name}>{r.display_name}</option>)}</select></Field>
    <Field label="Workspaces"><div className="chip-row">{wss.map((w) => <label key={w.id} className="row small"><input type="checkbox" checked={ws.includes(w.id)} onChange={(e) => setWs(e.target.checked ? [...ws, w.id] : ws.filter((x) => x !== w.id))} />{w.id}</label>)}</div></Field>
    <Field label="Expires after days (blank = no expiry; use for demo accounts)"><input type="number" min={1} max={3650} value={days} onChange={(e) => setDays(e.target.value ? +e.target.value : "")} /></Field>
    <ErrorBox error={err} />
    <Btn variant="primary" reason={u.length >= 3 && n ? null : "Username (3+) and display name are required"} onClick={async () => { try { onDone(await api("/api/admin/users", { body: { username: u, display_name: n, role, workspaces: ws, expires_days: days || null } })); } catch (e) { setErr(e as ApiError); } }}>Create with temporary password</Btn>
  </div></Modal>;
}

function Sessions() {
  const { user } = useAuth();
  const s = useApi<any[]>("/api/admin/sessions", 10000);
  const [err, setErr] = useState<ApiError | null>(null);
  return <Panel title="Active sessions" flush><ErrorBox error={err ?? s.error} />
    <Table rows={s.data} cols={[{ k: "id", h: "Session" }, { k: "username", h: "User" }, { k: "created_at", h: "Created", r: (r) => fmt.time(r.created_at) }, { k: "last_seen_at", h: "Last seen", r: (r) => fmt.time(r.last_seen_at) },
      { k: "expires_at", h: "Expires", r: (r) => fmt.time(r.expires_at) }, { k: "locked", h: "Locked", r: (r) => r.locked ? <Tag s="caution" label="LOCKED" /> : "—" }, { k: "client_ip", h: "Client" },
      { k: "x", h: "", r: (r) => <Btn sm variant="danger" reason={r.id === user?.session.id ? "This is your own session (use Sign out)" : null} confirm={`Revoke session ${r.id} of ${r.username}?`} onClick={async () => { try { await api(`/api/admin/sessions/${r.id}/revoke`, { method: "POST" }); s.reload(); } catch (e) { setErr(e as ApiError); } }}>Revoke</Btn> }]} />
  </Panel>;
}

function Resets() {
  const r = useApi<any[]>("/api/admin/reset-requests", 10000);
  return <Panel title="Password reset requests" flush><div className="small muted" style={{ padding: 8 }}>Requests are recorded identically whether or not the account exists. Issue a code from the Users tab after verifying the requester through a separate channel.</div>
    <Table rows={r.data} empty="No requests." cols={[{ k: "id", h: "ID" }, { k: "username", h: "Username" }, { k: "user_id", h: "Matched user", r: (x) => x.user_id ?? <span className="muted">no such account</span> }, { k: "status", h: "Status" }, { k: "requested_at", h: "Requested", r: (x) => fmt.time(x.requested_at) }, { k: "code_expires_at", h: "Code expires", r: (x) => fmt.time(x.code_expires_at) }]} /></Panel>;
}

function Security() {
  const r = useApi<any[]>("/api/admin/security-events", 10000);
  return <Panel title="Security events" flush><Table rows={r.data} max={640} keyf={(x) => String(x.id)} cols={[{ k: "id", h: "#" }, { k: "created_at", h: "At", r: (x) => fmt.time(x.event_time) }, { k: "kind", h: "Kind" }, { k: "severity", h: "Severity", r: (x) => <Tag s={x.severity === "high" || x.severity === "critical" ? "critical" : x.severity === "medium" ? "caution" : "info"} label={x.severity} /> }, { k: "actor_id", h: "Actor" }, { k: "source_ip", h: "Source" }, { k: "detail", h: "Detail" }]} /></Panel>;
}

function Roles() {
  const r = useApi<any>("/api/admin/roles");
  const all = [...new Set<string>((r.data?.roles ?? []).flatMap((x: any) => x.permissions))].sort();
  if (!r.data) return <Empty>Loading…</Empty>;
  return <Panel title="Role-permission matrix (enforced server-side)" flush>
    <div style={{ overflow: "auto", maxHeight: 680 }}><table className="t"><thead><tr><th>Permission</th>{r.data.roles.map((x: any) => <th key={x.name} title={x.description}>{x.display_name}</th>)}</tr></thead>
      <tbody>{all.map((p) => <tr key={p}><td className="mono small">{p}<div className="muted" style={{ fontFamily: "var(--font-sans)" }}>{r.data.permissions?.find((x: any) => x.name === p)?.description ?? ""}</div></td>{r.data.roles.map((x: any) => <td key={x.name}>{x.permissions.includes(p) ? <Tag s="VALID" label="✓" /> : <span className="muted">—</span>}</td>)}</tr>)}</tbody></table></div>
  </Panel>;
}

function Platform() {
  const { can } = useAuth();
  const dep = useApi<any[]>("/api/system/deployments");
  const st = useApi<any>("/api/system/status", 10000);
  const usage = useApi<any>("/api/system/storage-usage");
  const [pf, setPf] = useState<any>(null); const [err, setErr] = useState<ApiError | null>(null);
  return <div className="grid g2">
    <Panel title="Preflight" actions={<Btn sm reason={can("admin.config") ? null : "Requires admin.config"} onClick={async () => { setErr(null); try { setPf(await api("/api/system/startup/rerun", { method: "POST" })); st.reload(); } catch (e) { setErr(e as ApiError); } }}>Re-run preflight</Btn>}>
      <ErrorBox error={err} />
      <Table rows={(pf ?? st.data?.preflight)?.checks} cols={[{ k: "id", h: "Check" }, { k: "name", h: "Name" }, { k: "status", h: "Status", r: (r) => <Tag s={r.status} /> }, { k: "detail", h: "Detail" }]} />
    </Panel>
    <Panel title="Deployments" flush><Table rows={dep.data} keyf={(r) => String(r.id)} cols={[{ k: "application_version", h: "Version" }, { k: "build_id", h: "Build" }, { k: "environment", h: "Env" }, { k: "profile", h: "Profile" }, { k: "schema_revision", h: "Schema" }, { k: "first_seen_at", h: "First seen", r: (r) => fmt.time(r.first_seen_at) }]} /></Panel>
    <Panel title="Storage usage (MEASURED)">{usage.data && <KV rows={Object.entries(usage.data).map(([k, v]: any) => [k, fmt.bytes(v.bytes)])} />}</Panel>
    <Panel title="Observability">{st.data && <KV rows={[["API requests", st.data.api.requests], ["5xx errors", st.data.api.errors_5xx], ["Exceptions", st.data.api.exceptions], ["API p50 / p95", `${fmt.num(st.data.api.p50, 1)} / ${fmt.num(st.data.api.p95, 1)} ms`], ["DB latency", `${fmt.num(st.data.database.latency_ms, 2)} ms`], ["Hub dropped frames", st.data.hub.dropped_frames], ["Prometheus", <code>/api/system/metrics</code>]]} />}
      <div className="small muted" style={{ marginTop: 6 }}>Backup and restore are performed with scripts/backup.sh and scripts/restore.sh (pg_dump custom format + storage archive). See ADMINISTRATOR_MANUAL.md §Backup and restore.</div></Panel>
  </div>;
}
