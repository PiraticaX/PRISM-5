import { useState } from "react";
import { api, ApiError, fmt } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Btn, Empty, ErrorBox, Field, Json, KV, Modal, PageHead, Panel, Table, Tabs, Tag } from "../components/ui";
import { useApi } from "../hooks/useApi";

export function Shield() {
  const [tab, setTab] = useState("overview");
  return (
    <div>
      <PageHead title="PRISM-SHIELD" sub="Laboratory post-quantum cryptography: ML-KEM (FIPS 203) and ML-DSA (FIPS 204) through pyca/cryptography. Private keys never leave the sealed keystore and are never displayed, logged or exported. Results demonstrate laboratory behaviour only; they do not establish accreditation, certification or FIPS 140 validation." />
      <Tabs tabs={[["overview", "Overview"], ["keys", "Keys"], ["sign", "Sign / verify"], ["kem", "KEM & hybrid"], ["suite", "Validation suite"], ["sigs", "Signature records"]]} value={tab} onChange={setTab} />
      <div style={{ marginTop: 10 }}>
        {tab === "overview" && <Overview />}{tab === "keys" && <Keys />}{tab === "sign" && <SignVerify />}{tab === "kem" && <Kem />}{tab === "suite" && <Suite />}{tab === "sigs" && <Sigs />}
      </div>
    </div>
  );
}

function Overview() {
  const i = useApi<any>("/api/crypto/info");
  if (i.error) return <ErrorBox error={i.error} />;
  if (!i.data) return <Empty>Loading…</Empty>;
  return <div className="grid g2">
    <Panel title="Implementation"><KV rows={[["Library", i.data.implementation], ["Keystore", <Tag s={i.data.keystore_mode === "PERSISTENT" ? "VALID" : "WARN"} label={i.data.keystore_mode} />], ["KMS", i.data.kms], ["Platform", i.data.platform], ["Statement", i.data.statement]]} />
      {i.data.keystore_mode === "EPHEMERAL" && <div className="banner caution" style={{ marginTop: 6 }}>! Keystore is EPHEMERAL: no PRISM_KEYSTORE_KEY is configured, so sealed keys do not survive a restart. Configure a keystore key for persistent laboratory keys (see SECURITY_ARCHITECTURE.md).</div>}</Panel>
    <Panel title="Algorithms" flush><Table rows={i.data.algorithms} keyf={(r) => r.algorithm + r.parameter_set} cols={[{ k: "algorithm", h: "Algorithm" }, { k: "parameter_set", h: "Set" }, { k: "standard", h: "Standard" }, { k: "function", h: "Function" },
      { k: "nist_security_category", h: "NIST cat.", num: true }, { k: "supported", h: "Supported", r: (r) => r.supported ? <Tag s="VALID" label="SUPPORTED" /> : <Tag s="NOT_RUN" label="NOT SUPPORTED" title={r.note} /> }]} /></Panel>
  </div>;
}

function Keys() {
  const { can } = useAuth();
  const k = useApi<any[]>("/api/crypto/keys");
  const [gen, setGen] = useState(false); const [alg, setAlg] = useState("ML-DSA:65"); const [usage, setUsage] = useState("lab-testing"); const [days, setDays] = useState(30);
  const [rev, setRev] = useState<any>(null); const [reason, setReason] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  const [sel, setSel] = useState<any>(null);
  return <div className="grid" style={{ gridTemplateColumns: "minmax(0,1.5fr) minmax(0,1fr)" }}>
    <Panel title="Laboratory keys (public metadata only)" actions={<Btn sm variant="primary" reason={can("crypto.manage") ? null : "Requires crypto.manage"} onClick={() => setGen(true)}>Generate key</Btn>} flush>
      <ErrorBox error={k.error} />
      <Table rows={k.data} onRow={setSel} sel={sel?.id} max={600} cols={[{ k: "id", h: "Key" }, { k: "a", h: "Algorithm", r: (r) => `${r.algorithm}-${r.parameter_set}` }, { k: "usage", h: "Usage" },
        { k: "lifecycle_status", h: "Status", r: (r) => <Tag s={r.lifecycle_status === "active" ? "ACTIVE" : r.lifecycle_status === "revoked" ? "REJECTED" : "NOT_RUN"} label={r.lifecycle_status} /> },
        { k: "expires_at", h: "Expires", r: (r) => fmt.time(r.expires_at) }, { k: "public_key_size", h: "PK bytes", num: true }]} />
    </Panel>
    <Panel title={sel ? sel.id : "Key detail"} actions={sel && <Btn sm variant="danger" reason={!can("crypto.manage") ? "Requires crypto.manage" : sel.lifecycle_status !== "active" ? "Key is not active" : null} onClick={() => setRev(sel)}>Revoke</Btn>}>
      {sel ? <><KV rows={[["Algorithm", `${sel.algorithm}-${sel.parameter_set} (${sel.standard_reference})`], ["Usage", sel.usage], ["Owner", sel.owner_id], ["Created", fmt.time(sel.created_at)], ["Expires", fmt.time(sel.expires_at)],
        ["Storage reference", sel.storage_reference], ["Public key fingerprint", <code className="small">{sel.public_key_fingerprint}</code>], ["Policy", sel.policy_reference], ["Implementation", sel.implementation]]} />
        <h4 style={{ marginTop: 8 }}>Lifecycle history</h4><Table rows={sel.history} keyf={(r) => r.at + r.event} cols={[{ k: "at", h: "At", r: (r) => fmt.time(r.at) }, { k: "event", h: "Event" }, { k: "by", h: "By" }, { k: "reason", h: "Reason" }]} />
        <div className="small muted">Private key material is sealed in the keystore and is never returned by any API.</div></> : <Empty>Select a key.</Empty>}
    </Panel>
    {gen && <Modal title="Generate laboratory key" onClose={() => setGen(false)}><div className="col">
      <Field label="Algorithm"><select value={alg} onChange={(e) => setAlg(e.target.value)}>{["ML-DSA:44", "ML-DSA:65", "ML-DSA:87", "ML-KEM:768", "ML-KEM:1024", "ML-KEM:512"].map((a) => <option key={a} value={a}>{a.replace(":", "-")}</option>)}</select></Field>
      <Field label="Usage"><input value={usage} onChange={(e) => setUsage(e.target.value)} minLength={3} maxLength={64} /></Field>
      <Field label="Validity (days)"><input type="number" min={1} max={3650} value={days} onChange={(e) => setDays(+e.target.value)} /></Field>
      <ErrorBox error={err} />
      <Btn variant="primary" onClick={async () => { setErr(null); const [a, p] = alg.split(":"); try { await api("/api/crypto/keys", { body: { algorithm: a, parameter_set: p, usage, valid_days: days } }); setGen(false); k.reload(); } catch (e) { setErr(e as ApiError); } }}>Generate</Btn>
    </div></Modal>}
    {rev && <Modal title={`Revoke ${rev.id}`} onClose={() => setRev(null)}><div className="col">
      <Field label="Reason (required)"><input value={reason} onChange={(e) => setReason(e.target.value)} minLength={3} maxLength={500} /></Field>
      <ErrorBox error={err} />
      <Btn variant="danger" reason={reason.length >= 3 ? null : "Enter a reason (3+ characters)"} onClick={async () => { try { const r = await api(`/api/crypto/keys/${rev.id}/revoke`, { body: { reason } }); setRev(null); setSel(r); k.reload(); } catch (e) { setErr(e as ApiError); } }}>Revoke key</Btn>
    </div></Modal>}
  </div>;
}

function SignVerify() {
  const { can } = useAuth();
  const keys = useApi<any[]>("/api/crypto/keys");
  const dsa = (keys.data ?? []).filter((k) => k.algorithm === "ML-DSA");
  const [kid, setKid] = useState(""); const [msg, setMsg] = useState("PRISM-LAB laboratory message"); const [sig, setSig] = useState("");
  const [out, setOut] = useState<any>(null); const [vout, setVout] = useState<any>(null); const [err, setErr] = useState<ApiError | null>(null);
  return <div className="grid g2">
    <Panel title="Sign (ML-DSA)">
      <div className="col">
        <Field label="Key"><select value={kid} onChange={(e) => setKid(e.target.value)}><option value="">Laboratory default signing key</option>{dsa.map((k) => <option key={k.id} value={k.id}>{k.id} · ML-DSA-{k.parameter_set} · {k.lifecycle_status}</option>)}</select></Field>
        <Field label="Message"><textarea value={msg} onChange={(e) => setMsg(e.target.value)} maxLength={100000} /></Field>
        <Btn variant="primary" reason={can("crypto.manage") ? null : "Requires crypto.manage"} onClick={async () => { setErr(null); try { const r = await api("/api/crypto/sign", { body: { key_id: kid || null, message: msg } }); setOut(r); setSig(r.signature_b64); setKid(r.key_id); } catch (e) { setErr(e as ApiError); } }}>Sign</Btn>
        {out && <KV rows={[["Signature record", out.id], ["Key", out.key_id], ["Algorithm", `${out.algorithm}-${out.parameter_set}`], ["Message SHA-384", <code className="small">{out.message_sha384}</code>], ["Signature bytes", out.signature_size], ["Sign time", `${out.sign_time_ms?.toFixed?.(2) ?? "—"} ms`]]} />}
      </div>
    </Panel>
    <Panel title="Verify">
      <div className="col">
        <div className="small muted">Edit the message or signature to observe rejection of a tampered artifact.</div>
        <Field label="Signature (base64)"><textarea value={sig} onChange={(e) => setSig(e.target.value)} style={{ minHeight: 100 }} /></Field>
        <Btn reason={!sig ? "Sign a message first or paste a signature" : !kid ? "Select the key used to sign" : null} onClick={async () => { setErr(null); try { setVout(await api("/api/crypto/verify", { body: { key_id: kid, message: msg, signature_b64: sig } })); } catch (e) { setErr(e as ApiError); } }}>Verify</Btn>
        {vout && <div className="row"><Tag s={vout.outcome === "VALID" ? "VALID" : "INVALID"} label={vout.outcome} /> <span className="small">{vout.reason ?? vout.detail ?? ""}</span></div>}
        <ErrorBox error={err} />
      </div>
    </Panel>
  </div>;
}

function Kem() {
  const { can } = useAuth();
  const keys = useApi<any[]>("/api/crypto/keys");
  const kem = (keys.data ?? []).filter((k) => k.algorithm === "ML-KEM" && k.lifecycle_status === "active");
  const [kid, setKid] = useState(""); const [pt, setPt] = useState("Synthetic laboratory payload"); const [tamper, setTamper] = useState("");
  const [r1, setR1] = useState<any>(null); const [r2, setR2] = useState<any>(null); const [err, setErr] = useState<ApiError | null>(null);
  const perm = can("crypto.test") || can("crypto.manage") ? null : "Requires crypto.test or crypto.manage";
  return <div className="grid g2">
    <Panel title="ML-KEM encapsulation round trip">
      <div className="col">
        {!kem.length && <div className="banner caution">No active ML-KEM key. Generate one under Keys.</div>}
        <Field label="ML-KEM key"><select value={kid} onChange={(e) => setKid(e.target.value)}><option value="">Select…</option>{kem.map((k) => <option key={k.id} value={k.id}>{k.id} · ML-KEM-{k.parameter_set}</option>)}</select></Field>
        <Btn reason={perm ?? (kid ? null : "Select a key")} onClick={async () => { setErr(null); try { setR1(await api("/api/crypto/kem/roundtrip", { body: { key_id: kid } })); } catch (e) { setErr(e as ApiError); } }}>Encapsulate / decapsulate</Btn>
        {r1 && <Json v={r1} max={240} />}
        <div className="small muted">Shared secrets are compared inside the server; only their equality and sizes are reported.</div>
      </div>
    </Panel>
    <Panel title="Hybrid encryption (ML-KEM + HKDF-SHA384 + AES-256-GCM)">
      <div className="col">
        <Field label="Plaintext"><input value={pt} onChange={(e) => setPt(e.target.value)} maxLength={10000} /></Field>
        <Field label="Tamper before decryption"><select value={tamper} onChange={(e) => setTamper(e.target.value)}><option value="">No tampering</option><option value="ciphertext">Flip a ciphertext bit</option><option value="nonce">Flip a nonce bit</option><option value="aad">Alter associated data</option><option value="kem_ciphertext">Alter KEM ciphertext</option></select></Field>
        <Btn variant="primary" reason={perm ?? (kid ? null : "Select an ML-KEM key on the left")} onClick={async () => { setErr(null); try { setR2(await api("/api/crypto/hybrid/roundtrip", { body: { key_id: kid, plaintext: pt, tamper: tamper || null } })); } catch (e) { setErr(e as ApiError); } }}>Encrypt → decrypt</Btn>
        {r2 && <><div className="row"><Tag s={r2.outcome === "DECRYPTED" ? "VALID" : "REJECTED"} label={r2.outcome} /> {r2.reason && <span className="small">{r2.reason}: {r2.detail}</span>}{r2.matches_input != null && <span className="small">matches input: {String(r2.matches_input)}</span>}</div><Json v={r2.envelope} max={200} /></>}
        <ErrorBox error={err} />
      </div>
    </Panel>
  </div>;
}

function Suite() {
  const { can } = useAuth();
  const runs = useApi<any[]>("/api/crypto/test-runs");
  const [cur, setCur] = useState<any>(null); const [err, setErr] = useState<ApiError | null>(null); const [busy, setBusy] = useState(false);
  const show = cur ?? (runs.data?.[0] ? { ...runs.data[0], run_id: runs.data[0].id } : null);
  return <div className="col">
    <div className="row"><Btn variant="primary" reason={!can("crypto.test") ? "Requires crypto.test" : busy ? "Running…" : null} onClick={async () => { setBusy(true); setErr(null); try { setCur(await api("/api/crypto/test-suite", { method: "POST" })); runs.reload(); } catch (e) { setErr(e as ApiError); } setBusy(false); }}>Run validation suite</Btn>
      {show && <span>Run <b className="mono">{show.run_id}</b> · <Tag s="PASS" label={`${show.passed} passed`} /> {show.failed > 0 ? <Tag s="FAIL" label={`${show.failed} failed`} /> : <Tag s="NOMINAL" label="0 failed" />}</span>}</div>
    <ErrorBox error={err} />
    {show && <Panel title="Results" flush><Table rows={show.results} keyf={(r) => r.test_id} cols={[{ k: "test_id", h: "Test" }, { k: "name", h: "Name" }, { k: "expected", h: "Expected" }, { k: "observed", h: "Observed" }, { k: "result", h: "Result", r: (r) => <Tag s={r.result} /> }, { k: "duration_ms", h: "ms", num: true }]} /></Panel>}
    <Panel title="Previous runs" flush><Table rows={runs.data} onRow={(r) => setCur({ ...r, run_id: r.id })} cols={[{ k: "id", h: "Run" }, { k: "executed_at", h: "At", r: (r) => fmt.time(r.executed_at) }, { k: "executed_by", h: "By" }, { k: "passed", h: "Passed", num: true }, { k: "failed", h: "Failed", num: true }, { k: "implementation", h: "Implementation" }]} /></Panel>
    <div className="small muted">{show?.statement ?? "Results demonstrate laboratory behaviour only; they do not constitute accreditation."}</div>
  </div>;
}

function Sigs() {
  const s = useApi<any[]>("/api/crypto/signatures");
  return <Panel title="Signature records" flush><Table rows={s.data} max={640} cols={[{ k: "id", h: "ID" }, { k: "key_id", h: "Key" }, { k: "a", h: "Alg", r: (r) => `${r.algorithm}-${r.parameter_set}` }, { k: "subject_description", h: "Subject" }, { k: "message_sha384", h: "Message SHA-384", r: (r) => <code className="small">{r.message_sha384?.slice(0, 32)}…</code> }, { k: "created_at", h: "At", r: (r) => fmt.time(r.created_at) }]} /></Panel>;
}
