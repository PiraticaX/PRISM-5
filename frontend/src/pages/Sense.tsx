import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { LineChart } from "../components/charts";
import { NoRun } from "../components/exp";
import { QualitySummary, SourcesTable } from "../components/live";
import { DetachBtn } from "../components/Shell";
import { Btn, Empty, ErrorBox, KV, PageHead, Panel, Tag } from "../components/ui";
import { useLive } from "../hooks/LiveContext";
import { useApi } from "../hooks/useApi";

export function Sense() {
  const { eid, frame } = useLive();
  const meta = useApi<any>("/api/scenarios/meta");
  const [q, setQ] = useState(""); const [sel, setSel] = useState<string | null>(null);
  const nav = useNavigate();
  const hist = useApi<any>(eid && sel ? `/api/experiments/${eid}/sources/${sel}/history` : null, 2000);
  if (!eid) return <div><PageHead title="PRISM-SENSE" /><NoRun what="PRISM-SENSE" /></div>;
  const src = frame?.sources?.find((s: any) => s.id === sel);
  const def = meta.data?.sources?.find((s: any) => s.id === sel);
  const groups = meta.data?.redundancy_groups ?? {};
  const st = (id: string) => frame?.sources?.find((s: any) => s.id === id);
  return (
    <div>
      <PageHead title="PRISM-SENSE" sub="Live synthetic sensor network: every source with its validity state, age and last valid value. Values are SIMULATED OBSERVATIONS of the fictional GRAM-1 model, ingested through the same validator as recorded data."><DetachBtn view="sense" /></PageHead>
      <div className="grid" style={{ gridTemplateColumns: "minmax(0,1.4fr) minmax(0,1fr)" }}>
        <Panel title={`Sources (${frame?.sources?.length ?? "…"})`} actions={<input placeholder="Filter id / family / status / node" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Filter sources" />} flush>
          <SourcesTable frame={frame} filter={q} onPick={(s) => setSel(s.id)} max={600} />
        </Panel>
        <div className="col">
          <Panel title={sel ? `Source ${sel}` : "Source detail"} actions={sel && <Btn sm onClick={() => nav(`/inspector?exp=${eid}&source=${sel}`)}>Inspect records</Btn>}>
            {!sel ? <Empty>Select a source.</Empty> : <>
              <KV rows={[["Name", def?.display_name], ["Status", <Tag s={src?.status} />], ["Family / subsystem", `${def?.family} / ${def?.subsystem}`], ["Node", def?.node], ["Rate", `${def?.rate_hz} Hz`],
                ["Unit", def?.unit], ["Plausible range", def?.plausible ? def.plausible.join(" – ") : "—"], ["Redundancy group", def?.redundancy_group ?? "none"], ["Critical", def?.critical ? "yes" : "no"], ["Source type", def?.source_type]]} />
              <ErrorBox error={hist.error} />
              {hist.data && <LineChart height={170} xLabel="sim s" yLabel={def?.unit} series={[{ name: sel, points: hist.data.points.map((p: any[]) => [p[0], p[2] === "VALID" || p[2] === "DEGRADED" ? p[1] : null]) }]} />}
              {hist.data && <div className="small muted">Last {hist.data.points.length} records. Gaps mark records that were missing or not valid; they are never drawn as zero.</div>}
            </>}
          </Panel>
          <Panel title="Data quality (this run)"><QualitySummary q={frame?.quality} /></Panel>
          <Panel title="Redundancy groups">
            <KV rows={Object.entries(groups).map(([g, ids]: any) => [g, <span className="chip-row">{ids.map((id: string) => <Tag key={id} s={st(id)?.status} label={`${id} ${st(id)?.status ?? "—"}`} />)}{frame?.quality?.conflicts?.includes(g) && <Tag s="CONFLICTING" label="GROUP CONFLICT" />}</span>])} />
          </Panel>
        </div>
      </div>
    </div>
  );
}
