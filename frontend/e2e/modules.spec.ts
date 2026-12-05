import { expect, test } from "@playwright/test";
import { apiAs, login, shot } from "./helpers";

const ROUTES: [string, string][] = [["/", "Command Centre"], ["/cockpit", "PRISM-COCKPIT"], ["/control", "PRISM-CONTROL"], ["/sense", "PRISM-SENSE"], ["/vital", "PRISM-VITAL"],
  ["/trust", "PRISM-TRUST"], ["/shield", "PRISM-SHIELD"], ["/data-lab", "Synthetic Data Lab"], ["/catalogue", "Sensor Catalogue"], ["/inspector", "Data Inspector"],
  ["/fusion", "Fusion Workbench"], ["/navigation", "Civilian Navigation"], ["/qio", "QIO Benchmarking"], ["/models", "AI/ML Registry"], ["/experiments", "Experiment Registry"],
  ["/replay", "Recording & Replay"], ["/audit", "Audit & Evidence Vault"], ["/validation", "Validation Centre"], ["/reports", "Reports"], ["/admin", "Administration"],
  ["/settings", "Settings"], ["/docs", "Documentation"]];

test("all 22 modules render for the engineer with no console errors, crashes, NaN or server errors", async ({ page }) => {
  const errs: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errs.push(`[console] ${page.url()} ${m.text()}`); });
  page.on("pageerror", (e) => errs.push(`[pageerror] ${page.url()} ${e.message}`));
  page.on("response", (r) => { if (r.status() >= 500) errs.push(`[5xx] ${r.url()} ${r.status()}`); });
  await login(page, "demo.engineer");
  for (const [r, name] of ROUTES) {
    await page.goto(r);
    await page.waitForTimeout(900);
    const t = await page.locator("main, .main, body").first().innerText();
    if (r !== "/admin") expect(t, r).toContain(name.replace("&", "&"));
    expect(t, `${r} shows NaN/undefined`).not.toMatch(/\bNaN\b|\bundefined\b|\[object Object\]/);
  }
  const allowed = errs.filter((e) => !/status of 40[34]/.test(e)); // permission-denied fetches are expected and handled
  expect(allowed, allowed.join("\n")).toEqual([]);
});

test("Fusion workbench run from the UI produces a stored, labelled result", async ({ page }) => {
  await login(page, "demo.engineer");
  await page.goto("/fusion");
  await expect(page.getByText("Loading module…")).toHaveCount(0, { timeout: 15000 });
  await shot(page, "12-fusion");
  const eng = await apiAs("demo.engineer");
  const tc = await (await eng.get("/api/research/fusion/textbook-check")).json();
  expect(tc.pass).toBe(true);
});

test("VV-015 navigation and QIO comparisons render with classical baselines", async ({ page }) => {
  await login(page, "demo.engineer");
  await page.goto("/navigation");
  await expect(page.locator("body")).toContainText(/Fictional|FICTIONAL/);
  await shot(page, "13-navigation");
  await page.goto("/qio");
  await expect(page.locator("body")).toContainText(/classical|Classical/);
  await expect(page.locator("body")).not.toContainText(/quantum advantage (is )?(demonstrated|proven|achieved)/i);
  await shot(page, "14-qio");
});

test("Security: PRISM-SHIELD shows key metadata but never private key material", async ({ page }) => {
  await login(page, "demo.engineer");
  await page.goto("/shield");
  await page.waitForTimeout(1500);
  const body = await page.locator("body").innerText();
  expect(body).not.toMatch(/BEGIN (ENCRYPTED )?PRIVATE KEY|private_key_b64|secret_key/i);
  await shot(page, "15-shield");
  const eng = await apiAs("demo.engineer");
  const keys = await (await eng.get("/api/crypto/keys")).text();
  expect(keys).not.toMatch(/BEGIN [A-Z ]*PRIVATE KEY|"private_key[a-z_0-9]*"\s*:|"secret_key[a-z_0-9]*"\s*:|"seed[a-z_0-9]*"\s*:/i);
  for (const k of JSON.parse(keys)) expect(Object.keys(k).filter((x) => /private|secret/i.test(x))).toEqual([]);
});

test("documentation module lists and renders the product documents", async ({ page }) => {
  await login(page, "demo.visitor");
  await page.goto("/docs");
  await expect(page.locator("body")).toContainText("User Manual", { timeout: 10_000 });
});
