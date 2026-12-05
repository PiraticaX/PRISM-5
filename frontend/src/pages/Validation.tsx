import { useState } from "react";
import { api, ApiError, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Btn, Empty, ErrorBox, KV, PageHead, Panel, Stat, Table, Tabs, Tag } from "../components/ui";
import { useApi } from "../hooks/useApi";

export function Validation() {
  const { can } = useAuth();
  const s = useApi<any>("/api/validation/summary");
  const [tab, setTab] = useState("matrix");
  const [live, setLive] = useState<any>(null); const [err, setErr] = useState<ApiError | null>(null);
  const S = s.data;
  const vv = S?.vv_matrix?.cases ?? {};
  const ids = Array.from({ length: 25 }, (_, i) => `VV-${String(i + 1).padStart(3, "0")}`);
  const e2eFor = (id: string) => (S?.e2e?.cases ?? []).filter((c: any) => (c.name ?? "").includes(id));
  const status = (id: string) => {
    const b = vv[id]?.status; const e = e2eFor(id);
    if (b === "FAIL" || e.some((c: any) => c.status === "FAIL" || c.status === "ERROR")) return "FAIL";
    if (b === "PASS" || (e.length && e.every((c: any) => c.status === "PASS"))) return "PASS";
    return "NOT_RUN";
  };
  return (
    <div>
      <PageHead title="Validation Centre" sub="Verification & validation evidence from the automated suites (pytest backend, Playwright end-to-end) as recorded in this deployment, plus in-application live checks. Absent results are shown as NOT RUN, never as passed.">
        <Btn variant="primary" reason={can("validation.run") ? null : "Requires validation.run"} onClick={async () => { setErr(null); try { setLive(await api("/api/validation/live-checks", { method: "POST" })); s.reload(); } catch (e) { setErr(e as ApiError); } }}>Run live checks</Btn>
      </PageHead>
      <ErrorBox error={err ?? s.error} />
      <div className="grid g6" style={{ marginBottom: 10 }}>
        <Panel><Stat l="VV cases PASS" v={ids.filter((i) => status(i) === "PASS").length} unit="/ 25" /></Panel>
        <Panel><Stat l="VV cases FAIL" v={ids.filter((i) => status(i) === "FAIL").length} /></Panel>
        <Panel><Stat l="VV NOT RUN" v={ids.filter((i) => status(i) === "NOT_RUN").length} /></Panel>
        <Panel><Stat l="Backend tests" v={S?.backend ? `${S.backend.passed}/${S.backend.total}` : "NOT RUN"} /></Panel>
        <Panel><Stat l="E2E tests" v={S?.e2e ? `${S.e2e.passed}/${S.e2e.total}` : "NOT RUN"} /></Panel>
        <Panel><Stat l="Preflight" v={<Tag s={S?.preflight?.status} />} /></Panel>
      </div>
      <Tabs tabs={[["matrix", "VV matrix"], ["backend", "Backend suite"], ["e2e", "E2E suite"], ["live", "Live checks"], ["preflight", "Preflight"]]} value={tab} onChange={setTab} />
      <div style={{ marginTop: 10 }}>
        {tab === "matrix" && <Panel title={`VV-001 … VV-025 ${S?.vv_matrix ? `· backend results generated ${fmt.time(S.vv_matrix.generated_at)}` : ""}`} flush>
          <Table rows={ids.map((id) => ({ id, st: status(id), b: vv[id], e: e2eFor(id) }))} max={700} cols={[{ k: "id", h: "Case" }, { k: "st", h: "Status", r: (r) => <Tag s={r.st} label={r.st === "NOT_RUN" ? "NOT RUN" : r.st} /> },
            { k: "b", h: "Backend evidence", r: (r) => r.b ? <span className="small">{r.b.tests.length} test(s): {r.b.tests.map((t: any) => t.test.split("::")[1]).join(", ")}</span> : <span className="muted small">—</span> },
            { k: "e", h: "E2E evidence", r: (r) => r.e.length ? <span className="small">{r.e.map((c: any) => `${c.name} (${c.status})`).join("; ")}</span> : <span className="muted small">—</span> }]} />
        </Panel>}
        {tab === "backend" && <Suite s={S?.backend} name="backend-junit.xml" />}
        {tab === "e2e" && <Suite s={S?.e2e} name="e2e-junit.xml" />}
        {tab === "live" && <Panel title="In-application live checks" flush>
          <Table rows={live?.checks ?? S?.recent_live_checks} keyf={(r) => `${r.check_id}-${r.id ?? ""}`} empty="Not run yet." cols={[{ k: "check_id", h: "Check" }, { k: "outcome", h: "Outcome", r: (r) => <Tag s={r.outcome} /> }, { k: "detail", h: "Detail" }, { k: "executed_at", h: "At", r: (r) => r.executed_at ? fmt.time(r.executed_at) : "now" }]} />
        </Panel>}
        {tab === "preflight" && <Panel title="Startup preflight (PF-01..PF-11)" flush><Table rows={S?.preflight?.checks} cols={[{ k: "id", h: "Check" }, { k: "name", h: "Name" }, { k: "status", h: "Status", r: (r) => <Tag s={r.status} /> }, { k: "detail", h: "Detail" }]} /></Panel>}
      </div>
      <div className="small muted" style={{ marginTop: 8 }}>{S?.note}</div>
    </div>
  );
}

function Suite({ s, name }: { s: any; name: string }) {
  if (!s) return <Empty>{name} not found: this suite has NOT RUN in this deployment. See TEST_REPORT.md §How to run.</Empty>;
  return <Panel title={`${s.file}: ${s.passed} passed · ${s.failed} failed · ${s.not_run} not run · ${s.total} total`} flush>
    <KV rows={[]} />
    <Table rows={s.cases} keyf={(r) => r.classname + r.name} max={680} cols={[{ k: "classname", h: "Class", r: (r) => <span className="small">{r.classname}</span> }, { k: "name", h: "Test" }, { k: "status", h: "Status", r: (r) => <Tag s={r.status === "NOT RUN" ? "NOT_RUN" : r.status} label={r.status} /> }, { k: "time_s", h: "s", num: true }, { k: "message", h: "Message", r: (r) => <span className="small">{r.message}</span> }]} />
  </Panel>;
}
