// Release 1.1 (TR-26): measure per-stage latency of a terrain run under a defined synthetic load against a running server.
// Usage (from frontend/): PRISM_E2E_CREDS=<demo users json> node scripts/measure_terrain_latency.mjs  -> ../reports/latency_release11.json
// Load: one SCN-TERRAIN-01 run at 10 Hz with recording; one browser with the cockpit plus three detached pilot windows
// (navigation, terrain, traffic), each streaming and posting client timing reports; 30 s steady state after 5 s warm-up.
// The 40 ms figure is a laboratory budget, not a performance claim; results apply only to the host recorded below.
import { chromium } from "playwright";
import fs from "node:fs";
import os from "node:os";

const BASE = process.env.PRISM_E2E_BASE ?? "http://localhost:8000";
const SECONDS = Number(process.env.PRISM_LOAD_SECONDS ?? 30);
const creds = Object.fromEntries(JSON.parse(fs.readFileSync(process.env.PRISM_E2E_CREDS, "utf8")).map((r) => [r.username, r.password]));
const login = async (u) => (await (await fetch(`${BASE}/api/auth/login`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ username: u, password: creds[u] }) })).json()).token;
const ctl = await login("demo.controller");
const pil = await login("demo.pilot");
const H = (t) => ({ authorization: `Bearer ${t}`, "content-type": "application/json" });
const call = async (t, m, p, b) => { const t0 = performance.now(); const r = await fetch(BASE + p, { method: m, headers: H(t), body: b && JSON.stringify(b) }); const j = await r.json(); if (!r.ok) throw new Error(`${p}: ${JSON.stringify(j)}`); return [performance.now() - t0, j]; };
const stats = (a) => { const s = [...a].sort((x, y) => x - y); const q = (p) => s[Math.min(s.length - 1, Math.floor(p * s.length))]; return { n: s.length, p50_ms: +q(0.5).toFixed(3), p95_ms: +q(0.95).toFixed(3), max_ms: +s[s.length - 1].toFixed(3) }; };

const [, e] = await call(ctl, "POST", "/api/experiments", { scenario_version_id: "SCN-TERRAIN-01-R1", title: "release 1.1 latency measurement" });
for (const c of ["validate", "initialise"]) await call(ctl, "POST", `/api/experiments/${e.id}/commands/${c}`, {});
await call(ctl, "POST", `/api/experiments/${e.id}/commands/record`, { enabled: true });
await call(ctl, "POST", `/api/experiments/${e.id}/commands/start`, {});

const b = await chromium.launch();
const ctx = await b.newContext({ viewport: { width: 1600, height: 1000 } });
await ctx.addInitScript(([tk, eid]) => { sessionStorage.setItem("prism.session", tk); sessionStorage.setItem("prism.booted", "1"); localStorage.setItem("prism.attached", eid); }, [pil, e.id]);
const pages = [];
for (const path of ["/cockpit", "/window/navigation", "/window/terrain", "/window/traffic"]) { const p = await ctx.newPage(); await p.goto(BASE + path); pages.push(p); }
await new Promise((r) => setTimeout(r, 5000));
const snap = [];
const t0 = Date.now();
while (Date.now() - t0 < SECONDS * 1000) { snap.push((await call(pil, "GET", `/api/experiments/${e.id}/snapshot`))[0]); await new Promise((r) => setTimeout(r, 250)); }
const [, lat] = await call(ctl, "GET", `/api/experiments/${e.id}/latency`);
await b.close();
await call(ctl, "POST", `/api/experiments/${e.id}/commands/stop`, {});

const out = {
  measured_at: new Date().toISOString(), data_type: "MEASURED", experiment_id: e.id,
  hardware: { cpus: os.cpus().length, cpu_model: os.cpus()[0]?.model, memory_mb: Math.round(os.totalmem() / 1e6), platform: `${os.platform()} ${os.release()}` },
  workload: `one SCN-TERRAIN-01 run at 10 Hz with recording; one browser (cockpit + 3 detached pilot windows) on the same host; ${SECONDS} s after 5 s warm-up; pilot snapshot polled every 250 ms`,
  budget_ms: lat.budget_ms, budget_label: lat.budget_label, verdict: lat.verdict, verdict_basis: lat.verdict_basis,
  stages: lat.stages, dropped_frames: lat.dropped_frames, out_of_order: lat.out_of_order, client_reports: Object.keys(lat.clients ?? {}).length,
  api_snapshot_latency: stats(snap),
  limitations: ["server and browser share one host, so transport excludes a real network", "client offsets are estimated from round trips", "one run only; not a capacity test"],
};
fs.mkdirSync("../reports", { recursive: true });
fs.writeFileSync("../reports/latency_release11.json", JSON.stringify(out, null, 2));
console.log(JSON.stringify({ verdict: out.verdict, basis: out.verdict_basis, stages: Object.fromEntries(Object.entries(out.stages).map(([k, v]) => [k, v.p95 ?? v.status])), clients: out.client_reports, snapshot: out.api_snapshot_latency }, null, 1));
