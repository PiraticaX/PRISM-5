// Measure real application performance and layout at target resolutions against a running server.
// Usage (from frontend/): PRISM_E2E_CREDS=<demo users json> node scripts/measure_performance.mjs  -> ../reports/performance.json
import { chromium } from "playwright";
import fs from "node:fs";
import os from "node:os";

const BASE = process.env.PRISM_E2E_BASE ?? "http://localhost:8000";
const creds = Object.fromEntries(JSON.parse(fs.readFileSync(process.env.PRISM_E2E_CREDS, "utf8")).map((r) => [r.username, r.password]));
const login = async (u) => (await (await fetch(`${BASE}/api/auth/login`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ username: u, password: creds[u] }) })).json()).token;
const t = await login("demo.controller");
const H = { authorization: `Bearer ${t}`, "content-type": "application/json" };
const call = async (m, p, b) => { const t0 = performance.now(); const r = await fetch(BASE + p, { method: m, headers: H, body: b && JSON.stringify(b) }); const j = await r.json(); return [performance.now() - t0, j]; };
const stats = (a) => { const s = [...a].sort((x, y) => x - y); const q = (p) => s[Math.min(s.length - 1, Math.floor(p * s.length))]; return { n: s.length, mean_ms: s.reduce((x, y) => x + y, 0) / s.length, p50_ms: q(0.5), p95_ms: q(0.95), max_ms: s[s.length - 1] }; };

const out = { measured_at: new Date().toISOString(), data_type: "MEASURED", hardware: { cpus: os.cpus().length, cpu_model: os.cpus()[0]?.model, memory_mb: Math.round(os.totalmem() / 1e6), platform: `${os.platform()} ${os.release()}` },
  workload: "one running SCN-DEMO-01 experiment at 10 Hz with recording; single browser client; server and browser on the same host", results: {} };

// running experiment
const [, e] = await call("POST", "/api/experiments", { scenario_version_id: "SCN-DEMO-01-R1", title: "performance measurement" });
for (const c of ["validate", "initialise"]) await call("POST", `/api/experiments/${e.id}/commands/${c}`, {});
await call("POST", `/api/experiments/${e.id}/commands/record`, { enabled: true });
await call("POST", `/api/experiments/${e.id}/commands/start`, {});
await new Promise((r) => setTimeout(r, 4000));

const lat = { snapshot: [], status: [], observations: [] };
for (let i = 0; i < 40; i++) {
  lat.snapshot.push((await call("GET", `/api/experiments/${e.id}/snapshot`))[0]);
  lat.status.push((await call("GET", "/api/system/status"))[0]);
  lat.observations.push((await call("GET", `/api/experiments/${e.id}/observations?limit=200`))[0]);
}
out.results.api_latency = Object.fromEntries(Object.entries(lat).map(([k, v]) => [k, stats(v)]));

const b = await chromium.launch();
out.results.layout = [];
for (const [w, h] of [[1920, 1080], [2560, 1440], [3840, 2160], [3440, 1440], [1600, 1000]]) {
  const ctx = await b.newContext({ viewport: { width: w, height: h } });
  await ctx.addInitScript(([tk, eid]) => { sessionStorage.setItem("prism.session", tk); sessionStorage.setItem("prism.booted", "1"); localStorage.setItem("prism.attached", eid); }, [t, e.id]);
  const p = await ctx.newPage();
  for (const path of ["/", "/cockpit", "/control", "/sense", "/validation"]) {
    const t0 = Date.now(); await p.goto(BASE + path); await p.waitForSelector(".topbar"); const ready = Date.now() - t0;
    await p.waitForTimeout(1500);
    const m = await p.evaluate(() => {
      const nav = performance.getEntriesByType("navigation")[0];
      return { overflow_x: document.documentElement.scrollWidth > document.documentElement.clientWidth, dom_content_loaded_ms: nav ? nav.domContentLoadedEventEnd : null, transfer_kb: nav ? Math.round(nav.transferSize / 1024) : null };
    });
    out.results.layout.push({ viewport: `${w}x${h}`, path, shell_ready_ms: ready, ...m });
  }
  if (w === 1920) {
    await p.goto(BASE + "/cockpit"); await p.waitForTimeout(1000);
    const r = await p.evaluate(() => new Promise((res) => { let n = 0; const t0 = performance.now(); const f = () => { n++; if (performance.now() - t0 < 5000) requestAnimationFrame(f); else res(n / ((performance.now() - t0) / 1000)); }; requestAnimationFrame(f); }));
    const hz = await p.locator(".statusbar").innerText();
    out.results.cockpit_render = { animation_frames_per_s: r, status_strip: hz.replace(/\s+/g, " ").match(/DISPLAY [^A-Z]*Hz/)?.[0] ?? null, note: "headless Chromium, software rendering" };
  }
  await ctx.close();
}
await b.close();
const [, snap] = await call("GET", `/api/experiments/${e.id}/snapshot`);
out.results.runtime = { tick_hz: snap.perf?.tick_hz, perf: snap.perf, recording: snap.recording };
await call("POST", `/api/experiments/${e.id}/commands/stop`, {});
out.experiment_id = e.id;
fs.writeFileSync("../reports/performance.json", JSON.stringify(out, null, 2));
console.log(JSON.stringify({ api: out.results.api_latency, overflow: out.results.layout.filter((l) => l.overflow_x), cockpit: out.results.cockpit_render, runtime: out.results.runtime.perf }, null, 1));
