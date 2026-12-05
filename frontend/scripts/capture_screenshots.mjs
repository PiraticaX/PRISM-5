// Capture documentation screenshots of the LIVE application (no mock data).
// Usage (from frontend/): PRISM_E2E_CREDS=<demo users json> node scripts/capture_screenshots.mjs [outDir]
import { chromium } from "playwright";
import fs from "node:fs";

const BASE = process.env.PRISM_E2E_BASE ?? "http://localhost:8000";
const OUT = process.argv[2] ?? "../documentation/screenshots";
const creds = Object.fromEntries(JSON.parse(fs.readFileSync(process.env.PRISM_E2E_CREDS, "utf8")).map((r) => [r.username, r.password]));
const tokens = {};
async function tok(u) {
  if (tokens[u]) return tokens[u];
  const r = await fetch(`${BASE}/api/auth/login`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ username: u, password: creds[u] }) });
  if (!r.ok) throw new Error(`login ${u}: ${r.status}`);
  return (tokens[u] = (await r.json()).token);
}
async function api(u, path, body) {
  const r = await fetch(`${BASE}${path}`, { method: body === undefined ? "GET" : "POST", headers: { "content-type": "application/json", authorization: `Bearer ${await tok(u)}` }, body: body === undefined ? undefined : JSON.stringify(body) });
  if (!r.ok) throw new Error(`${path}: ${r.status} ${await r.text()}`);
  return r.json();
}
fs.mkdirSync(OUT, { recursive: true });
const browser = await chromium.launch();
async function page(u, eid) {
  const ctx = await browser.newContext({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 2 });
  const t = await tok(u);
  await ctx.addInitScript(([tk, e]) => { sessionStorage.setItem("prism.session", tk); sessionStorage.setItem("prism.booted", "1"); if (e) localStorage.setItem("prism.attached", e); }, [t, eid]);
  return ctx.newPage();
}
async function snap(p, path, name, wait = 2500, before) {
  await p.goto(BASE + path); await p.waitForTimeout(wait);
  if (before) { await before(p); await p.waitForTimeout(1200); }
  await p.screenshot({ path: `${OUT}/${name}.png` });
  console.log("captured", name);
}

// live run with recording, an availability fault and a subsystem condition
const ctl = "demo.controller";
const e = await api(ctl, "/api/experiments", { scenario_version_id: "SCN-DEMO-01-R1", title: "documentation screenshots" });
for (const c of ["validate", "initialise"]) await api(ctl, `/api/experiments/${e.id}/commands/${c}`, {});
await api(ctl, `/api/experiments/${e.id}/commands/record`, { enabled: true });
await api(ctl, `/api/experiments/${e.id}/commands/start`, {});
await new Promise((r) => setTimeout(r, 6000));
await api(ctl, `/api/experiments/${e.id}/faults`, { case_id: "FT-AVAIL-01", target: "ADC-2.IAS", intensity_pct: 100, duration_s: 45 });
await api(ctl, `/api/experiments/${e.id}/faults`, { case_id: "FT-CONS-01", target: "HYD-A.P2", intensity_pct: 100, duration_s: 45 });
await new Promise((r) => setTimeout(r, 4000));

const pil = await page("demo.pilot", e.id);
await snap(pil, "/cockpit", "20-pilot-cockpit-fault");
const tabs = ["ENVIRONMENT", "FUEL", "SENSE", "HEALTH", "CONFIDENCE"];
for (const t of tabs) await snap(pil, "/cockpit", `21-mfd-${t.toLowerCase()}`, 2000, async (p) => { await p.getByRole("tab", { name: t, exact: true }).click(); });
await snap(pil, "/window/pfd?exp=" + e.id, "22-detached-pfd-window", 2500);
const c = await page(ctl, e.id);
await snap(c, "/control", "23-control-truth-faults");
await snap(c, "/sense", "24-sense-quality");
await snap(c, "/vital", "25-vital");
await snap(c, "/trust", "26-trust-advisories");
await snap(c, "/", "27-command-centre-live");
const eng = await page("demo.engineer", e.id);
for (const [path, name] of [["/shield", "28-shield"], ["/data-lab", "29-data-lab"], ["/catalogue", "30-catalogue"], ["/inspector", "31-inspector"],
  ["/fusion", "32-fusion"], ["/navigation", "33-navigation"], ["/qio", "34-qio"], ["/models", "35-models"], ["/experiments", "36-experiments"],
  ["/validation", "37-validation"], ["/reports", "38-reports"], ["/settings", "39-settings"], ["/docs", "40-docs"]]) await snap(eng, path, name);
const rev = await page("demo.reviewer", e.id);
await snap(rev, "/audit", "41-audit");
await api(ctl, `/api/experiments/${e.id}/commands/stop`, {});
await browser.close();
console.log("experiment", e.id);
