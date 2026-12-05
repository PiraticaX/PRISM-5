import { useEffect, useRef, useState } from "react";
import { LineChart } from "../components/charts";
import { NoRun } from "../components/exp";
import { AdvisoryList, SubsystemGrid } from "../components/live";
import { DetachBtn } from "../components/Shell";
import { KV, PageHead, Panel, Tabs, Tag, Val } from "../components/ui";
import { useLive } from "../hooks/LiveContext";

const GROUPS: Record<string, [string, string[]][]> = {
  Engines: [["N1 %", ["ENG-1.N1", "ENG-2.N1"]], ["EGT °C", ["ENG-1.EGT", "ENG-2.EGT"]], ["Oil pressure kPa", ["ENG-1.OILP", "ENG-2.OILP"]], ["Vibration mm/s", ["ENG-1.VIB", "ENG-2.VIB"]]],
  Hydraulics: [["System A pressure MPa", ["HYD-A.P1", "HYD-A.P2"]], ["System B pressure MPa", ["HYD-B.P1", "HYD-B.P2"]], ["Quantity %", ["HYD-A.QTY", "HYD-B.QTY"]]],
  Electrical: [["Bus voltage V", ["ELEC.DCV"]], ["Generator load A", ["ELEC.GEN1A", "ELEC.GEN2A"]], ["Battery %", ["ELEC.BATT"]]],
  Fuel: [["Tank quantity kg", ["FUEL-L.QTY", "FUEL-C.QTY", "FUEL-R.QTY"]], ["Fuel flow kg/h", ["FUEL-1.FF", "FUEL-2.FF"]]],
  Structure: [["Load factor g", ["STRUCT.NZ"]], ["Wing-root strain µε", ["STRUCT.STRAIN"]]],
};

/** Subsystem health: trends of validated observations from the live stream (client-side buffer of the attached run). */
export function Vital() {
  const { eid, frame } = useLive();
  const [g, setG] = useState("Engines");
  const buf = useRef<{ t: number; v: Record<string, number | null> }[]>([]);
  const [, force] = useState(0);
  useEffect(() => { buf.current = []; }, [eid]);
  useEffect(() => {
    if (!frame) return;
    const b = buf.current;
    if (b.length && frame.sim_time_s < b[b.length - 1].t) b.length = 0;
    if (b.length && frame.sim_time_s === b[b.length - 1].t) return;
    const v: Record<string, number | null> = {};
    for (const [k, m] of Object.entries<any>(frame.subsystems)) v[k] = m && (m.validity === "VALID" || m.validity === "DEGRADED") ? m.value : null;
    b.push({ t: frame.sim_time_s, v }); if (b.length > 1500) b.shift();
    if (b.length % 5 === 0) force((x) => x + 1);
  }, [frame]);
  if (!eid) return <div><PageHead title="PRISM-VITAL" /><NoRun what="PRISM-VITAL" /></div>;
  const b = buf.current;
  const healthAdv = (frame?.advisories ?? []).filter((a: any) => a.advisory_category !== "data-quality");
  return (
    <div>
      <PageHead title="PRISM-VITAL" sub="Subsystem health of the fictional GRAM-1 aircraft model from validated synthetic observations. Trends are buffered from the live stream since this page was opened; full history is in Recording & Replay."><DetachBtn view="vital" /></PageHead>
      <Tabs tabs={Object.keys(GROUPS)} value={g} onChange={setG} />
      <div className="grid g2" style={{ marginTop: 10 }}>
        {GROUPS[g].map(([label, keys]) => (
          <Panel key={label} title={label} actions={<span className="chip-row">{keys.map((k) => <Tag key={k} s={frame?.subsystems?.[k]?.validity} label={`${k} ${frame?.subsystems?.[k]?.validity ?? "—"}`} />)}</span>}>
            {b.length > 2 ? <LineChart height={150} xLabel="sim s" series={keys.map((k) => ({ name: k, points: b.map((p) => [p.t, p.v[k] ?? null] as [number, number | null]) }))} /> : <div className="empty">Collecting samples…</div>}
            <KV rows={keys.map((k) => [k, <Val m={frame?.subsystems?.[k]} d={2} />])} />
          </Panel>
        ))}
        <Panel title="Health advisories"><AdvisoryList eid={eid} advisories={healthAdv} /></Panel>
        <Panel title="Research health model">
          <KV rows={[["Status", <Tag s={frame?.health_model?.status} />], ["Detail", frame?.health_model?.reason ?? JSON.stringify(frame?.health_model)]]} />
          <div className="small muted" style={{ marginTop: 6 }}>Advisories from a research model are labelled HEALTH_MODEL_INDICATION and are only produced when an approved model version is active in the AI/ML Registry.</div>
          <div className="hr" /><SubsystemGrid frame={frame} keys={["ENV.OAT", "ENV.PS", "CMP.CPU", "CMP.MEM", "CMP.TICK"]} />
        </Panel>
      </div>
    </div>
  );
}
