import { expect, type APIRequestContext, type Page, request } from "@playwright/test";
import fs from "node:fs";

const credPath = process.env.PRISM_E2E_CREDS;
if (!credPath) throw new Error("Set PRISM_E2E_CREDS to the JSON file produced by `app.cli provision-demo-users --output`.");
const CREDS: Record<string, string> = Object.fromEntries(JSON.parse(fs.readFileSync(credPath, "utf8")).map((r: any) => [r.username, r.password]));
export const BASE = process.env.PRISM_E2E_BASE ?? "http://localhost:8000";
export const SHOTS = process.env.PRISM_E2E_SHOTS;

export function pw(user: string): string {
  const p = CREDS[user];
  if (!p) throw new Error(`No provisioned credentials for ${user}`);
  return p;
}

const TOKENS: Record<string, string> = {};

/** One API sign-in per user per test run (the server rate-limits sign-ins per IP to 20/min). */
export async function token(user: string): Promise<string> {
  if (TOKENS[user]) return TOKENS[user];
  const anon = await request.newContext({ baseURL: BASE });
  const r = await anon.post("/api/auth/login", { data: { username: user, password: pw(user) } });
  expect(r.status(), await r.text()).toBe(200);
  TOKENS[user] = (await r.json()).token;
  await anon.dispose();
  return TOKENS[user];
}

/** Sign in by placing a server-issued session token in the tab (as the sign-in form does), then open the shell. */
export async function login(page: Page, user: string) {
  const t = await token(user);
  await page.addInitScript(([tok]) => { sessionStorage.setItem("prism.session", tok); sessionStorage.setItem("prism.booted", "1"); }, [t]);
  await page.goto("/");
  await expect(page.locator(".topbar")).toBeVisible({ timeout: 15_000 });
}

/** Full UI sign-in through the startup preflight screen and the sign-in form. */
export async function uiLogin(page: Page, user: string) {
  await page.goto("/");
  await page.getByTestId("startup-continue").click({ timeout: 30_000 });
  await page.fill("input[name=username]", user);
  await page.fill("input[name=password]", pw(user));
  await page.click("button[type=submit]");
  await expect(page.locator(".topbar")).toBeVisible({ timeout: 15_000 });
}

/** Authenticated API context for test setup (same public API the UI uses). */
export async function apiAs(user: string): Promise<APIRequestContext> {
  return request.newContext({ baseURL: BASE, extraHTTPHeaders: { Authorization: `Bearer ${await token(user)}` } });
}

export async function cmd(api: APIRequestContext, eid: string, c: string, body?: any) {
  const r = await api.post(`/api/experiments/${eid}/commands/${c}`, body ? { data: body } : {});
  expect(r.status(), `${c}: ${await r.text()}`).toBe(200);
}

/** Create and start a DEMO-scenario experiment; returns its id. */
export async function startExperiment(api: APIRequestContext, title: string, opts: { record?: boolean; pause?: boolean } = {}) {
  const r = await api.post("/api/experiments", { data: { scenario_version_id: "SCN-DEMO-01-R1", title } });
  expect(r.status(), await r.text()).toBe(200);
  const eid = (await r.json()).id as string;
  for (const c of ["validate", "initialise"]) await cmd(api, eid, c);
  if (opts.record) await cmd(api, eid, "record", { enabled: true });
  await cmd(api, eid, "start");
  if (opts.pause) await cmd(api, eid, "pause");
  return eid;
}

export async function waitState(api: APIRequestContext, eid: string, states: string[], ms = 30_000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    const s = (await (await api.get(`/api/experiments/${eid}`)).json()).status;
    if (states.includes(s)) return s;
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`experiment ${eid} did not reach ${states}`);
}

export async function attach(page: Page, eid: string) {
  await page.evaluate((e) => localStorage.setItem("prism.attached", e), eid);
}

export async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}
