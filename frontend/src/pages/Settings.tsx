import { useEffect, useState } from "react";
import { fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Btn, KV, PageHead, Panel, Tag } from "../components/ui";
import { useApi } from "../hooks/useApi";
import { ChangePassword } from "./Access";
import { applyPrefs } from "../prefs";

/** Client preferences are stored in this browser only (localStorage) and never contain credentials. */
const PREFS = { "prism.nav": ["open", "collapsed"], "prism.density": ["comfortable", "compact"], "prism.contrast": ["standard", "high"] } as const;


export function Settings() {
  const { user, setWorkspace } = useAuth();
  const ver = useApi<any>("/api/system/version");
  const [, force] = useState(0);
  useEffect(() => { applyPrefs(); });
  const set = (k: string, v: string) => { localStorage.setItem(k, v); applyPrefs(); force((x) => x + 1); };
  return (
    <div>
      <PageHead title="Settings" sub="Account, session and display preferences. Display preferences are stored only in this browser." />
      <div className="grid g2">
        <Panel title="Account">
          <KV rows={[["Username", user?.username], ["Display name", user?.display_name], ["Role", `${user?.role_display} (${user?.role})`], ["Demo account", user?.is_demo_account ? `yes, expires ${fmt.time(user.account_expires_at)}` : "no"],
            ["Session", user?.session.id], ["Session expires", fmt.time(user?.session.expires_at)], ["Idle lock after", `${user?.session.idle_timeout_minutes} min`], ["Permissions", <span className="small">{user?.permissions.join(", ")}</span>]]} />
        </Panel>
        <Panel title="Change password"><ChangePassword /></Panel>
        <Panel title="Workspace">
          <div className="row">{user?.workspaces.map((w) => <Btn key={w} on={w === user.session.workspace_id} onClick={() => setWorkspace(w)}>{w}</Btn>)}</div>
          <div className="small muted" style={{ marginTop: 6 }}>WS-DEMO: approved scenarios only, no engineer fault injection. WS-TEST: laboratory fault tests permitted for engineers. WS-RESEARCH: research runs.</div>
        </Panel>
        <Panel title="Display">
          {Object.entries(PREFS).map(([k, opts]) => <div key={k} className="row" style={{ marginBottom: 6 }}><span className="grow">{k.replace("prism.", "")}</span>{opts.map((o) => <Btn sm key={o} on={(localStorage.getItem(k) ?? opts[0]) === o} onClick={() => set(k, o)}>{o}</Btn>)}</div>)}
          <div className="small muted">Navigation can also be collapsed with Alt+N. The interface uses no decorative animation; status is always shown with colour, glyph and text.</div>
        </Panel>
        <Panel title="About">
          {ver.data && <KV rows={[["Product", `${ver.data.name} — ${ver.data.subtitle}`], ["Version", ver.data.version], ["Build", ver.data.build_id], ["Environment / profile", `${ver.data.environment} / ${ver.data.profile}`], ["Classification", <Tag s="ESTIMATED" label={ver.data.classification} />],
            ["Notice", "Research and assurance laboratory using synthetic data from a fictional aircraft model. Not certified, not approved for operational use, and makes no claim of quantum advantage."]]} />}
        </Panel>
      </div>
    </div>
  );
}
