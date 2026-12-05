import { marked } from "marked";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Empty, ErrorBox, PageHead, Panel } from "../components/ui";
import { useApi } from "../hooks/useApi";

// Raw HTML in markdown is shown as text, never injected.
marked.use({ renderer: { html({ text }: { text: string }) { return text.replace(/&/g, "&amp;").replace(/</g, "&lt;"); } } });

export function Docs() {
  const list = useApi<any>("/api/library");
  const [sp, setSp] = useSearchParams();
  const name = sp.get("doc") ?? "README.md";
  const doc = useApi<string>(`/api/library/${name}`);
  const [q, setQ] = useState("");
  const html = useMemo(() => (doc.data ? (marked.parse(doc.data, { async: false }) as string) : ""), [doc.data]);
  const docs = (list.data?.documents ?? []).filter((d: any) => !q || `${d.name} ${d.title}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <div>
      <PageHead title="Documentation" sub="Product, operating, security, test and limitation documentation shipped with this build." />
      <div className="grid" style={{ gridTemplateColumns: "260px minmax(0,1fr)" }}>
        <Panel title={`Documents (${list.data?.documents?.length ?? "…"})`} flush>
          <div style={{ padding: 8 }}><input placeholder="Filter" value={q} onChange={(e) => setQ(e.target.value)} style={{ width: "100%" }} aria-label="Filter documents" /></div>
          <nav className="nav" style={{ border: 0 }}>{docs.map((d: any) => <a key={d.name} href={`?doc=${d.name}`} className={d.name === name ? "active" : ""} onClick={(e) => { e.preventDefault(); setSp({ doc: d.name }); }}>{d.title}</a>)}</nav>
          {list.data?.note && <Empty>{list.data.note}</Empty>}
        </Panel>
        <Panel title={name}>{doc.error ? <ErrorBox error={doc.error} /> : <article className="md" dangerouslySetInnerHTML={{ __html: html }} />}</Panel>
      </div>
    </div>
  );
}
