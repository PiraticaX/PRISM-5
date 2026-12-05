import { useState } from "react";
import { api, ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { useLive } from "../hooks/LiveContext";
import { useApi } from "../hooks/useApi";
import { Btn, ErrorBox, Field, Modal, Tag } from "./ui";

const FROM: Record<string, string[]> = {
  validate: ["CREATED"], initialise: ["VALIDATED"], start: ["INITIALISED"], pause: ["RUNNING"], resume: ["PAUSED"],
  step: ["PAUSED"], stop: ["INITIALISED", "RUNNING", "PAUSED"], archive: ["COMPLETED", "FAILED"], reset: ["COMPLETED", "FAILED", "ARCHIVED", "PAUSED", "RUNNING", "INITIALISED", "VALIDATED", "CREATED"],
};
const LABEL: Record<string, string> = { validate: "Validate", initialise: "Initialise", start: "Start", pause: "Pause", resume: "Resume",
  step: "Step", stop: "Stop", archive: "Archive", reset: "Reset (new run)" };

/** Lifecycle commands. Each button explains why it is disabled (state machine or permission); the server re-checks both. */
export function Lifecycle({ exp, onChange, compact }: { exp: { id: string; status: string }; onChange?: (r?: any) => void; compact?: boolean }) {
  const { can } = useAuth();
  const { setEid } = useLive();
  const [err, setErr] = useState<ApiError | null>(null);
  const [ticks, setTicks] = useState(10);
  const run = async (cmd: string) => {
    setErr(null);
    try {
      const r = await api(`/api/experiments/${exp.id}/commands/${cmd}`, { body: cmd === "step" ? { ticks } : {}, idempotencyKey: crypto.randomUUID() });
      if (cmd === "reset" && r?.experiment?.id) setEid(r.experiment.id);
      onChange?.(r);
    } catch (e) { setErr(e as ApiError); }
  };
  const why = (cmd: string) => {
    const perm = cmd === "archive" ? "experiment.archive" : "experiment.control";
    if (!can(perm)) return `Requires permission ${perm}`;
    if (!FROM[cmd].includes(exp.status)) return `${LABEL[cmd]} is only permitted from ${FROM[cmd].join(" / ")} (current state ${exp.status}).`;
    return null;
  };
  const cmds = compact ? ["start", "pause", "resume", "step", "stop"] : ["validate", "initialise", "start", "pause", "resume", "step", "stop", "archive", "reset"];
  return (
    <div className="col">
      <div className="row">
        {cmds.map((c) => (
          <Btn key={c} sm reason={why(c)} onClick={() => run(c)} variant={c === "stop" ? "danger" : c === "start" ? "primary" : undefined}
            confirm={c === "stop" ? "Stop this experiment? The run finalises (COMPLETED) and cannot be restarted; use Reset to create a new run from the same configuration."
              : c === "archive" ? "Archive this experiment? Archived experiments are read-only." : c === "reset" ? "Create a new run from the same scenario revision? The current run keeps its records." : undefined}
            testid={`cmd-${c}`}>{LABEL[c]}</Btn>
        ))}
        {cmds.includes("step") && <input type="number" min={1} max={600} value={ticks} onChange={(e) => setTicks(+e.target.value)} style={{ width: 64, minHeight: 28 }} aria-label="Ticks per step" title="Ticks per step (0.1 s each)" />}
      </div>
      <ErrorBox error={err} />
    </div>
  );
}

export function NewExperiment({ onCreated }: { onCreated: (e: any) => void }) {
  const { can } = useAuth();
  const [open, setOpen] = useState(false);
  const { data: scen } = useApi<any[]>(open ? "/api/scenarios" : null);
  const [sv, setSv] = useState(""); const [title, setTitle] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  const opts = (scen ?? []).flatMap((s) => s.versions.filter((v: any) => v.status !== "rejected").map((v: any) => ({ id: v.id, label: `${s.name} · R${v.revision} · ${v.status} · ${s.workspace_id}` })));
  return (
    <>
      <Btn variant="primary" onClick={() => setOpen(true)} reason={can("experiment.create") ? null : "Requires permission experiment.create"} testid="new-exp">New experiment</Btn>
      {open && <Modal title="New experiment" onClose={() => setOpen(false)}>
        <div className="col">
          <Field label="Scenario revision" hint="Demonstration workspace runs require an approved revision; drafts run only in the test workspace.">
            <select value={sv} onChange={(e) => setSv(e.target.value)}><option value="">Select…</option>{opts.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}</select>
          </Field>
          <Field label="Title"><input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={160} placeholder="Optional run title" /></Field>
          <ErrorBox error={err} />
          <div className="row"><Btn variant="primary" reason={sv ? null : "Select a scenario revision"} onClick={async () => {
            try { const e = await api("/api/experiments", { body: { scenario_version_id: sv, title: title || null }, idempotencyKey: crypto.randomUUID() }); setOpen(false); onCreated(e); }
            catch (x) { setErr(x as ApiError); }
          }}>Create</Btn></div>
        </div>
      </Modal>}
    </>
  );
}

export function ExpState({ s }: { s?: string }) { return <Tag s={s ?? "UNAVAILABLE"} />; }

export function NoRun({ what = "this console" }: { what?: string }) {
  return <div className="empty">No experiment attached. Attach to a run from the <a href="/experiments">Experiment Registry</a> or the <a href="/">Command Centre</a> to drive {what}.</div>;
}
