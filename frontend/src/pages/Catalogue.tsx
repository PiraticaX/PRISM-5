import { useState } from "react";
import { Empty, ErrorBox, KV, PageHead, Panel, Table, Tabs, Tag } from "../components/ui";
import { useApi } from "../hooks/useApi";

const VALIDITY_MEANING: Record<string, string> = {
  VALID: "Passed schema, authentication, range and freshness checks.", DEGRADED: "Usable but with reduced quality (e.g. one of a redundant pair unavailable, elevated uncertainty).",
  STALE: "Last record older than the source's freshness criterion.", MISSING: "No record received within the expected interval; displayed UNAVAILABLE, never zero.",
  INVALID: "Failed validation (schema, CRC/MAC, range); quarantined and not displayed.", CONFLICTING: "Redundant sources disagree beyond tolerance; neither is preferred silently.",
  UNCALIBRATED: "Calibration metadata missing or invalid.", UNKNOWN: "Validity cannot be determined from available metadata.",
  ESTIMATED: "Computed estimate (e.g. fuel endurance); not a measurement.", PREDICTED: "Projection into the future under stated assumptions.",
};

export function Catalogue() {
  const [tab, setTab] = useState("categories");
  const cats = useApi<any>("/api/data/catalogue?kind=categories");
  const srcs = useApi<any>("/api/data/catalogue?kind=sources");
  const vs = useApi<string[]>("/api/data/validity-states");
  const fam = useApi<any[]>("/api/data/fixture-families");
  const [sel, setSel] = useState<any>(null);
  const [q, setQ] = useState("");
  const data = tab === "categories" ? cats.data : srcs.data;
  const rows = (data?.items ?? []).filter((r: any) => !q || JSON.stringify(r).toLowerCase().includes(q.toLowerCase()));
  return (
    <div>
      <PageHead title="Sensor Catalogue" sub={<>Inventory of {cats.data?.items.length ?? "…"} provisional MSDF categories and the runtime synthetic sources. {cats.data?.note}</>} />
      <Tabs tabs={[["categories", "MSDF categories (35)"], ["sources", "Runtime sources"], ["validity", "Validity states"], ["fixtures", "Fixture families"]]} value={tab} onChange={(t) => { setTab(t); setSel(null); }} />
      <div style={{ marginTop: 10 }}>
        {(tab === "categories" || tab === "sources") && <div className="grid" style={{ gridTemplateColumns: "minmax(0,1.5fr) minmax(0,1fr)" }}>
          <Panel title={`${rows.length} entries`} actions={<>{tab === "categories" && cats.data && <span className="chip-row">{Object.entries(cats.data.category_status_counts).map(([k, v]: any) => <Tag key={k} s="neutral" label={`${k} ${v}`} />)}</span>}<input placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search catalogue" /></>} flush>
            <ErrorBox error={cats.error ?? srcs.error} />
            <Table rows={data ? rows : null} onRow={setSel} sel={sel?.id} max={640} cols={[{ k: "id", h: "ID", r: (r) => <span className="mono">{r.id}</span> }, { k: "display_name", h: "Name" }, { k: tab === "categories" ? "category_group" : "family", h: tab === "categories" ? "Group" : "Family" },
              { k: "implementation_status", h: "Implementation", r: (r) => <Tag s={/implemented|runtime/i.test(r.implementation_status) ? "VALID" : /fixture|partial/i.test(r.implementation_status) ? "DEGRADED" : "NOT_RUN"} label={r.implementation_status} /> }, { k: "sample_rate_hz", h: "Hz", num: true }]} />
          </Panel>
          <Panel title={sel?.display_name ?? "Entry"}>{sel ? <KV rows={Object.entries(sel).map(([k, v]) => [k, v == null ? "—" : typeof v === "object" ? <code className="small">{JSON.stringify(v)}</code> : String(v)])} /> : <Empty>Select an entry to see its full metadata.</Empty>}</Panel>
        </div>}
        {tab === "validity" && <Panel title="The ten validity states" flush><Table rows={(vs.data ?? []).map((s) => ({ id: s, s }))} cols={[{ k: "s", h: "State", r: (r) => <Tag s={r.s} /> }, { k: "m", h: "Meaning", r: (r) => VALIDITY_MEANING[r.s] ?? "—" }]} /></Panel>}
        {tab === "fixtures" && <Panel title="Laboratory fixture families (generic; not aircraft data)" flush><Table rows={fam.data} keyf={(r) => r.family} cols={[{ k: "family", h: "Family" }, { k: "name", h: "Name" }, { k: "category", h: "Category" }, { k: "format", h: "Format" }, { k: "record_bytes", h: "Bytes", num: true }, { k: "rate_hz", h: "Hz", num: true }, { k: "unit", h: "Unit" }, { k: "noise", h: "Noise model" }]} /></Panel>}
      </div>
    </div>
  );
}
